/**
 * A browser test call with our voice runtime, over one WebSocket.
 *
 * The page sends the call token first, then the microphone as 16 kHz 16-bit mono PCM in 20 ms chunks. The runtime
 * sends the agent's voice back the same way, paced in real time, plus JSON text messages:
 *   {type: "state", state: "listening" | "thinking" | "speaking"}
 *   {type: "transcript", role: "agent" | "user", id, text, final}  (the same id again as the line grows)
 *   {type: "ended", reason}
 * Audio runs in two AudioWorklets: one captures and resamples the microphone, one plays the agent's voice.
 */

export type CallState = "connecting" | "listening" | "thinking" | "speaking" | "ended";
/** One line of the live transcript. `key` stays the same while the line grows; `final` once it is complete. */
export type CallLine = { key: string; who: "agent" | "person"; text: string; at: number; final: boolean };

export type VoiceCallEvents = {
  onState?: (state: CallState) => void;
  onLine?: (line: CallLine) => void;
  onLevels?: (mic: number, agent: number) => void;
  onEnded?: (reason: string) => void;
  onError?: (message: string) => void;
};

const RATE = 16000;

// Runs in the audio thread. `sampleRate` is the AudioContext's rate (often 48 kHz); we resample to and from 16 kHz.
const WORKLET = `
const RATE = ${RATE};
class Capture extends AudioWorkletProcessor {
  constructor() { super(); this.pos = 0; this.out = new Int16Array(320); this.n = 0; this.sum = 0; this.frames = 0; this.muted = false;
    this.port.onmessage = (e) => { if (e.data && e.data.muted !== undefined) this.muted = e.data.muted; }; }
  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (!input) return true;
    const step = sampleRate / RATE;
    for (; this.pos < input.length; this.pos += step) {
      const i = Math.floor(this.pos), f = this.pos - i;
      const a = input[i], b = i + 1 < input.length ? input[i + 1] : a;
      let s = this.muted ? 0 : a + (b - a) * f;
      s = Math.max(-1, Math.min(1, s));
      this.sum += s * s;
      this.out[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === this.out.length) {
        this.port.postMessage({ pcm: this.out.buffer, level: Math.sqrt(this.sum / this.n) }, [this.out.buffer]);
        this.out = new Int16Array(320); this.n = 0; this.sum = 0;
      }
    }
    this.pos -= input.length;
    return true;
  }
}
// After running dry, wait for this much audio before playing again: a late packet then costs one short pause
// instead of a stutter on every frame.
const PREBUFFER = RATE * 0.06;
class Playback extends AudioWorkletProcessor {
  constructor() { super(); this.queue = []; this.queued = 0; this.head = null; this.at = 0; this.level = 0; this.ticks = 0; this.waiting = true;
    this.port.onmessage = (e) => {
      if (e.data === "clear") { this.queue = []; this.queued = 0; this.head = null; this.waiting = true; return; }
      const chunk = new Int16Array(e.data); this.queue.push(chunk); this.queued += chunk.length;
      if (this.waiting && this.queued >= PREBUFFER) this.waiting = false;
    }; }
  process(_, outputs) {
    const out = outputs[0][0];
    const step = RATE / sampleRate;
    let sum = 0;
    for (let k = 0; k < out.length; k++) {
      if (!this.head || this.at >= this.head.length) {
        this.head = this.waiting ? null : this.queue.shift() || null; this.at = 0;
        if (this.head) this.queued -= this.head.length; else this.waiting = true;
      }
      if (!this.head) { out[k] = 0; continue; }
      const s = this.head[Math.floor(this.at)] / 0x8000;
      out[k] = s; sum += s * s; this.at += step;
    }
    for (let c = 1; c < outputs[0].length; c++) outputs[0][c].set(out);
    this.level = 0.8 * this.level + 0.2 * Math.sqrt(sum / out.length);
    if (++this.ticks % 8 === 0) this.port.postMessage({ level: this.level });
    return true;
  }
}
registerProcessor("vap-capture", Capture);
registerProcessor("vap-playback", Playback);
`;

export class VoiceCall {
  private ws: WebSocket | null = null;
  private ctx: AudioContext | null = null;
  private mic: MediaStream | null = null;
  private capture: AudioWorkletNode | null = null;
  private playback: AudioWorkletNode | null = null;
  private micLevel = 0;
  private lineId = 0;
  private done = false;

  constructor(private readonly events: VoiceCallEvents) {}

  async start(url: string, token: string): Promise<void> {
    this.events.onState?.("connecting");
    try {
      this.mic = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch {
      this.fail("Microphone unavailable. Allow microphone access in your browser and try again.");
      return;
    }
    if (this.done) return this.release(); // disposed while the browser asked for the microphone
    this.ctx = new AudioContext();
    const worklet = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
    try {
      await this.ctx.audioWorklet.addModule(worklet);
    } finally {
      URL.revokeObjectURL(worklet);
    }
    if (this.done) return this.release();
    // No outputs: a sink node, which the browser keeps processing without connecting it to the speakers.
    this.capture = new AudioWorkletNode(this.ctx, "vap-capture", { numberOfOutputs: 0 });
    this.playback = new AudioWorkletNode(this.ctx, "vap-playback", { outputChannelCount: [2] });
    this.ctx.createMediaStreamSource(this.mic).connect(this.capture);
    this.playback.connect(this.ctx.destination);
    this.playback.port.onmessage = (e) => this.events.onLevels?.(this.micLevel, e.data.level ?? 0);
    this.capture.port.onmessage = (e) => {
      this.micLevel = e.data.level ?? 0;
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(e.data.pcm);
    };

    const ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => {
      ws.send(JSON.stringify({ token }));
      void this.ctx?.resume();
    };
    ws.onmessage = (e) => {
      if (typeof e.data !== "string") {
        this.playback?.port.postMessage(e.data, [e.data]);
        return;
      }
      const msg = JSON.parse(e.data) as {
        type: string; state?: CallState; role?: string; id?: string; text?: string; final?: boolean; reason?: string;
      };
      if (msg.type === "state" && msg.state) this.events.onState?.(msg.state);
      else if (msg.type === "transcript" && msg.text) {
        this.lineId += 1;
        this.events.onLine?.({
          key: msg.id ?? `line-${this.lineId}`,
          who: msg.role === "user" ? "person" : "agent",
          text: msg.text,
          at: Date.now(),
          final: msg.final ?? true,
        });
      } else if (msg.type === "ended") this.finish(msg.reason ?? "ended");
    };
    ws.onclose = (e) => {
      if (e.code === 4401) this.fail("This call could not start (its link expired). Start a new call.");
      else if (e.code === 1013) this.fail("All voice lines are busy. Try again in a minute.");
      else this.finish("disconnected");
    };
    ws.onerror = () => {
      if (!this.done) this.fail("Could not reach the voice service. Check that the voice runtime is running.");
    };
  }

  setMuted(muted: boolean): void {
    this.capture?.port.postMessage({ muted });
  }

  hangup(): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "hangup" }));
    this.finish("user_hangup");
  }

  private fail(message: string): void {
    if (this.done) return;
    this.events.onError?.(message);
    this.finish("error");
  }

  /** Stop without reporting anything (the component went away; React may mount it again). */
  dispose(): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "hangup" }));
    this.done = true;
    this.release();
  }

  private finish(reason: string): void {
    if (this.done) return;
    this.done = true;
    this.release();
    this.events.onState?.("ended");
    this.events.onEnded?.(reason);
  }

  private release(): void {
    this.mic?.getTracks().forEach((t) => t.stop());
    this.capture?.disconnect();
    this.playback?.disconnect();
    if (this.ctx && this.ctx.state !== "closed") void this.ctx.close();
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) this.ws.close();
  }
}
