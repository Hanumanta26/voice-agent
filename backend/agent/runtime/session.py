import asyncio
import json
import logging

from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    CloseEvent,
    ConversationItemAddedEvent,
    ErrorEvent,
    JobContext,
    MetricsCollectedEvent,
    TurnHandlingOptions,
    UserStateChangedEvent,
    inference,
)
from livekit.agents.voice import room_io

from modes.flow_mode import FlowAgent
from modes.prompt_mode import PromptAgent
from providers import build_llm, build_realtime, build_stt, build_tts
from runtime.api_client import CallReporter, PlatformApi
from runtime.config import AgentRuntimeConfig, get_settings
from runtime.dialing import PHONE_IDENTITY, dial
from runtime.latency import LatencyTracker
from tools import build_tools

logger = logging.getLogger("vap.agent")

ROLES = {"assistant": "agent", "user": "user"}


async def announce_and_hang_up(session: AgentSession, ctx: JobContext, wait_for_start_s: float = 3.0) -> None:
    """Let the opening line (started in on_enter) play to the end, then hang up. Used to read out a code."""
    waited = 0.0
    while session.current_speech is None and waited < wait_for_start_s:
        await asyncio.sleep(0.1)
        waited += 0.1
    if session.current_speech is not None:
        await session.current_speech.wait_for_playout()
    await asyncio.sleep(0.5)  # let the last word leave the phone line
    try:
        await ctx.delete_room()
    finally:
        ctx.shutdown("announced")


def turn_handling() -> TurnHandlingOptions:
    """How the agent decides the caller has finished, set here so an SDK upgrade cannot change it unnoticed.

    The turn detector model (bundled, runs on CPU) listens to how the caller speaks, not only for silence, so the
    agent neither cuts people off mid-sentence nor waits out a long pause. It supports Hindi; Deepgram labels
    Hinglish "multi", which falls back to the English threshold (0.250 against Hindi's 0.246, close enough).
    The LLM starts on each final transcript before the turn is confirmed (preemptive generation) and is discarded
    if the caller keeps talking; TTS waits for the confirmation, so a discarded guess is never spoken.
    """
    return {
        "turn_detection": inference.TurnDetector(),
        "preemptive_generation": {
            "enabled": True,
            "preemptive_tts": False,
            "max_speech_duration": 10.0,
            "max_retries": 3,
        },
    }


def build_session(cfg: AgentRuntimeConfig, vad: object) -> AgentSession:
    """Standard calls chain STT, LLM and TTS; speech-to-speech calls use one realtime model, which also decides
    when the caller has finished speaking."""
    if cfg.engine == "realtime":
        return AgentSession(llm=build_realtime(cfg), turn_handling={"turn_detection": "realtime_llm"})
    return AgentSession(
        stt=build_stt(cfg),
        llm=build_llm(cfg),
        tts=build_tts(cfg),
        vad=vad,  # type: ignore[arg-type]
        turn_handling=turn_handling(),
    )


async def run_call(ctx: JobContext) -> None:
    """One job = one call.

    Browser and outbound calls: the API dispatched the room with metadata {"call_id": ...}.
    Inbound calls: LiveKit's SIP dispatch rule sent us with {"direction": "INBOUND"}; the API creates the call
    once we tell it which DID was dialled.
    """
    meta = json.loads(ctx.job.metadata or "{}")
    api = PlatformApi(get_settings())
    room_options = room_io.RoomOptions()

    if meta.get("direction") == "INBOUND":
        await ctx.connect()
        caller = await ctx.wait_for_participant(kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP)
        attrs = caller.attributes
        to_number, from_number = attrs.get("sip.trunkPhoneNumber", ""), attrs.get("sip.phoneNumber", "")
        try:
            cfg = await api.start_inbound(ctx.room.name, to_number, from_number)
        except Exception as exc:
            # Unknown number, no agent picked, org at its limit...: hang up instead of leaving the caller in silence.
            logger.warning("inbound call to %s from %s rejected: %s", to_number, from_number, exc)
            await api.aclose()
            await ctx.delete_room()
            ctx.shutdown("inbound_rejected")
            return
        room_options = room_io.RoomOptions(participant_identity=caller.identity)
    else:
        call_id = str(meta.get("call_id") or "")
        if not call_id:
            logger.error("job %s has no call_id in its metadata; leaving", ctx.job.id)
            await api.aclose()
            return
        try:
            await ctx.connect()
            cfg = await api.get_config(call_id)
        except Exception as exc:
            logger.exception("call %s: could not load agent config", call_id)
            await CallReporter.send_once(api, call_id, "error", {"message": f"could not load agent config: {exc}"})
            await api.aclose()
            # An ended call's token can still recreate its room; close it so nobody sits in an empty room.
            try:
                await ctx.delete_room()
            except Exception:
                logger.warning("call %s: could not close the room after a config error", call_id, exc_info=True)
            ctx.shutdown("config_error")
            return

    call_id = str(cfg.call_id)
    reporter = CallReporter(api, call_id)
    latency = LatencyTracker()

    async def cleanup() -> None:
        await reporter.aclose()
        await api.aclose()

    ctx.add_shutdown_callback(cleanup)

    try:
        session = build_session(cfg, ctx.proc.userdata["vad"])
    except Exception as exc:  # usually a missing provider API key
        logger.exception("call %s: could not set up STT/LLM/TTS", call_id)
        reporter.send("error", {"message": f"could not set up voice providers: {exc}"})
        ctx.shutdown("provider_error")
        return

    @session.on("conversation_item_added")
    def _on_item(ev: ConversationItemAddedEvent) -> None:
        role = ROLES.get(getattr(ev.item, "role", ""))
        text = getattr(ev.item, "text_content", None)
        if role == "agent":
            # The SDK's own measure of this reply: caller went quiet -> agent started speaking.
            latency.add_reply((getattr(ev.item, "metrics", None) or {}).get("e2e_latency"))
        if role and text:
            payload: dict[str, object] = {"role": role, "text": text}
            if getattr(ev.item, "interrupted", False):
                payload["interrupted"] = True
            reporter.send("transcript", payload)

    @session.on("user_state_changed")
    def _on_user_state(ev: UserStateChangedEvent) -> None:
        # No transcript text here (personal data); just enough to tell "caller silent" from "audio not arriving".
        if ev.new_state == "speaking":
            logger.info("call %s: caller is speaking", call_id)

    @session.on("metrics_collected")
    def _on_metrics(ev: MetricsCollectedEvent) -> None:
        latency.add(ev.metrics)

    @session.on("error")
    def _on_error(ev: ErrorEvent) -> None:
        recoverable = bool(getattr(ev.error, "recoverable", True))
        logger.warning("call %s: %s error (recoverable=%s): %s", call_id, ev.source, recoverable, ev.error)
        if not recoverable:
            reporter.send("error", {"message": str(ev.error)})

    @session.on("close")
    def _on_close(ev: CloseEvent) -> None:
        reporter.send("metrics", latency.summary())
        reporter.send("ended", {"reason": str(getattr(ev.reason, "value", ev.reason))})

    if cfg.direction == "INBOUND":
        reporter.send("ringing", {"from": cfg.from_number})
    elif cfg.direction == "OUTBOUND":
        reporter.send("ringing", {"to": cfg.to_number})
        failure = await dial(ctx, cfg)
        if failure:
            payload = {"reason": failure.reason, "sip_status_code": failure.sip_status_code, "detail": failure.detail}
            reporter.send("ended", payload)
            ctx.shutdown(failure.reason)
            return
        # Listen to the phone, not to anyone else who joins the room.
        room_options = room_io.RoomOptions(participant_identity=PHONE_IDENTITY)

    async def speech_done() -> None:
        await asyncio.sleep(0.5)
        handle = session.current_speech
        if handle is not None:
            await handle.wait_for_playout()

    phone_identity = PHONE_IDENTITY if cfg.direction == "OUTBOUND" else (room_options.participant_identity or "")
    tools = build_tools(
        cfg,
        api,
        ctx.api,
        room_name=ctx.room.name,
        phone_identity=str(phone_identity),
        report=reporter.send,
        hangup=ctx.delete_room,
        speech_done=speech_done,
    )
    agent: Agent
    if cfg.mode == "FLOW" and cfg.flow_graph:
        agent = FlowAgent(cfg, report=reporter.send, hangup=ctx.delete_room, tools=tools)
    else:
        agent = PromptAgent(cfg, tools=tools)
    await session.start(agent=agent, room=ctx.room, room_options=room_options)
    reporter.send("answered", {"agent_version_id": str(cfg.agent_version_id)})

    if cfg.announce_only:
        await announce_and_hang_up(session, ctx)
        return

    async def end_on_time() -> None:
        await asyncio.sleep(max(0, cfg.max_call_s - 10))
        try:
            goodbye = "Our time is up. Thank you for calling. Goodbye!"
            if cfg.engine == "realtime":
                session.generate_reply(instructions=f'Say exactly: "{goodbye}"', allow_interruptions=False)
            else:
                session.say(goodbye, allow_interruptions=False)
        finally:
            await asyncio.sleep(min(10, cfg.max_call_s))
            try:
                await ctx.delete_room()
            finally:
                ctx.shutdown("time_limit")

    timer = asyncio.create_task(end_on_time())

    async def cancel_timer() -> None:
        timer.cancel()
        await asyncio.gather(timer, return_exceptions=True)

    ctx.add_shutdown_callback(cancel_timer)
    logger.info("call %s: agent live (version %s, language %s)", call_id, cfg.agent_version_id, cfg.language)
