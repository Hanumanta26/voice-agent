"""One call, start to end: load the agent's config, run the conversation, report the timeline.

Phone calls arrive from Asterisk once answered (the call controller rang the number and records ringing, answered and
the end of the call). Browser calls arrive from the console's test-call panel; for those the runtime itself reports
"answered" and "ended".
"""

import asyncio
import contextlib
import logging
from typing import Any

from modes.flow_mode import FlowAgent
from modes.prompt_mode import PromptAgent
from providers import build_llm_with_backups, build_stt, build_tts
from providers.resilient import ResilientTts
from runtime.api_client import CallReporter, PlatformApi
from runtime.config import AgentRuntimeConfig, get_settings
from runtime.latency import LatencyTracker
from runtime.transport import Transport
from tools import build_tools
from voice.conversation import Conversation
from voice.denoise import Denoiser
from voice.loader import Models
from voice.realtime import RealtimeConversation
from voice.recorder import CallRecorder
from voice.smart_turn import TurnDetector
from voice.vad import Vad
from voice.voicemail import VoicemailWatch

logger = logging.getLogger("vap.agent")

FINAL = {"COMPLETED", "CALL_ENDED", "FAILED"}
STATUS_POLL_S = 5.0
MAX_WARNINGS = 10  # per call, so a provider that keeps failing cannot flood the call's timeline
TRANSFER_RING_S = 45.0
GOODBYE = "Our time is up. Thank you for calling. Goodbye!"


def build_conversation(
    cfg: AgentRuntimeConfig, transport: Transport, models: Models, report: Any, latency: LatencyTracker
) -> Conversation | RealtimeConversation:
    """Standard calls chain STT, LLM and TTS; speech-to-speech calls use one realtime model."""
    if cfg.engine == "realtime":
        return RealtimeConversation(
            transport=transport,
            model=cfg.realtime.get("model", "gpt-realtime"),
            voice=cfg.realtime.get("voice", "marin"),
            report=report,
            latency=latency,
        )
    settings = models.settings or get_settings()
    warned = 0

    def problem(part: str, message: str) -> None:
        """Failures the caller may notice show up on the call's page, not only in this server's log."""
        nonlocal warned
        warned += 1
        if warned <= MAX_WARNINGS:
            report("warning", {"part": part, "message": message})

    rate = transport.sample_rate
    turn = None
    if models.turn is not None:
        turn = TurnDetector(models.turn, rate, threshold=settings.smart_turn_threshold)
    return Conversation(
        transport=transport,
        # With the turn model a short pause is enough to ask it; without, the silence itself must end the turn.
        vad=Vad(models.vad, rate, min_silence_ms=300 if turn is not None else 450),
        denoiser=Denoiser(models.denoise, rate) if models.denoise is not None else None,
        denoise_stt=settings.noise_suppression_stt,
        turn=turn,
        turn_max_wait_s=settings.smart_turn_max_wait_s,
        llm=build_llm_with_backups(cfg, problem),
        tts=ResilientTts(build_tts(cfg, transport.sample_rate), problem),
        make_stt=lambda conv: build_stt(
            cfg, transport.sample_rate, conv.on_transcript, conv.on_utterance_end, problem, conv.on_stt_down
        ),
        language=cfg.language,
        watch_silence=not cfg.announce_only,
        report=report,
        latency=latency,
    )


async def run_call(call_id: str, transport: Transport, models: Models, api: PlatformApi | None = None) -> None:
    api = api or PlatformApi(get_settings())
    transport.start()
    try:
        try:
            cfg = await api.get_config(call_id)
        except Exception as exc:
            logger.warning("call %s: could not load agent config: %s", call_id, exc)
            await CallReporter.send_once(api, call_id, "error", {"message": f"could not load agent config: {exc}"})
            return
        await _talk(cfg, transport, models, api)
    finally:
        await transport.close(transport.close_reason or "ended")
        await api.aclose()


async def _talk(cfg: AgentRuntimeConfig, transport: Transport, models: Models, api: PlatformApi) -> None:
    call_id = str(cfg.call_id)
    reporter = CallReporter(api, call_id)
    latency = LatencyTracker()
    web = cfg.direction == "WEB"
    if cfg.record and not cfg.announce_only:
        transport.recorder = CallRecorder(transport.sample_rate, max_seconds=cfg.max_call_s + 60)
    try:
        conv = build_conversation(cfg, transport, models, reporter.send, latency)
    except Exception as exc:  # usually a missing provider API key
        logger.exception("call %s: could not set up the voice providers", call_id)
        reporter.send("error", {"message": f"could not set up voice providers: {exc}"})
        await reporter.aclose()
        return

    async def speech_done() -> None:
        await asyncio.sleep(0.5)
        if conv.current is not None:
            await conv.current.wait_for_playout()
        await transport.wait_idle()

    def tool_report(kind: str, payload: dict[str, Any]) -> None:
        if kind == "transfer" and payload.get("requested") and isinstance(conv, Conversation):
            conv.hold(TRANSFER_RING_S)
        reporter.send(kind, payload)

    tools = build_tools(cfg, api, report=tool_report, hangup=conv.hangup, speech_done=speech_done)
    voicemail = None
    if isinstance(conv, Conversation) and VoicemailWatch.wanted(cfg):
        voicemail = VoicemailWatch(cfg, conv, reporter.send, transport.sample_rate)
        voicemail.attach()
        tools.append(voicemail.tool())
    mode: Any
    if cfg.mode == "FLOW" and cfg.flow_graph:
        mode = FlowAgent(cfg, report=reporter.send, hangup=conv.hangup, tools=tools)
    else:
        mode = PromptAgent(cfg, tools=tools)

    if web:
        reporter.send("answered", {"agent_version_id": str(cfg.agent_version_id)})

    async def record_end(reason: str) -> None:
        # Sent directly (not queued) so it reaches the platform before the phone switch notices the audio stopped.
        await CallReporter.send_once(api, call_id, "ended", {"reason": reason or "completed"})

    transport.before_close = record_end
    background = [
        asyncio.create_task(_end_on_time(cfg, conv)),
        asyncio.create_task(_follow_platform(api, call_id, transport)),
    ]
    if cfg.announce_only:
        background.append(asyncio.create_task(_announce(conv)))
    logger.info("call %s: agent live (%s, version %s, %s)", call_id, cfg.direction, cfg.agent_version_id, cfg.language)
    try:
        await conv.run(mode)
    except Exception as exc:
        logger.exception("call %s: the conversation failed", call_id)
        reporter.send("error", {"message": f"the voice session failed: {exc}"})
    finally:
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        if voicemail is not None:
            await voicemail.aclose()
        with contextlib.suppress(Exception):
            await conv.aclose()
        reporter.send("metrics", latency.summary())
        await reporter.aclose()
        await _upload_recording(api, call_id, transport)
        logger.info("call %s: ended (%s)", call_id, transport.close_reason)


async def _upload_recording(api: PlatformApi, call_id: str, transport: Transport) -> None:
    """Send the call's recording to the platform. Best effort, a few tries: the call itself is already over."""
    recorder, transport.recorder = transport.recorder, None
    if recorder is None or recorder.seconds < 0.5:
        return
    wav = await asyncio.to_thread(recorder.wav)
    for attempt in range(3):
        try:
            await api.upload_recording(call_id, wav)
            logger.info("call %s: recording uploaded (%.0f s)", call_id, recorder.seconds)
            return
        except Exception as exc:  # noqa: BLE001 - a lost recording must not break the runtime
            logger.warning("call %s: uploading the recording failed (try %d): %s", call_id, attempt + 1, exc)
            await asyncio.sleep(2 * (attempt + 1))


async def _announce(conv: Conversation | RealtimeConversation) -> None:
    """Verification calls: read the first message (queued by the mode), then hang up without listening."""
    await conv.entered.wait()
    marker = conv.say("", allow_interruptions=False)
    await marker.wait_for_playout()
    await asyncio.sleep(0.5)
    await conv.hangup("announced")


async def _end_on_time(cfg: AgentRuntimeConfig, conv: Conversation | RealtimeConversation) -> None:
    await asyncio.sleep(max(0, cfg.max_call_s - 10))
    goodbye = conv.say(GOODBYE, allow_interruptions=False)
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(goodbye.wait_for_playout(), timeout=min(10, cfg.max_call_s))
    await conv.hangup("time_limit")


async def _follow_platform(api: PlatformApi, call_id: str, transport: Transport) -> None:
    """Stop talking once the platform has ended the call (console hang-up, time limit, trial paused)."""
    while not transport.closed:
        await asyncio.sleep(STATUS_POLL_S)
        try:
            status = await api.status(call_id)
        except Exception:
            continue
        if status in FINAL:
            await transport.close("ended_by_platform")
            return
