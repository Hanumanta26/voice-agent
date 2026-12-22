"use client";

import { Check, Pause, Play, Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

const samples = [
  ["Aarav", "English", "aarav-en-IN"],
  ["Siya", "Hindi", "siya-hi"],
  ["Kabir", "Hinglish", "kabir-multi"],
  ["Skylar", "English (US)", "skylar-en-US"],
];

function timeLabel(seconds: number) {
  return "0:" + String(Math.floor(seconds)).padStart(2, "0");
}

// Use the bundled speech clip to draw the preview. Never fetch a customer's recording here.
function usePeaks(src: string) {
  const [peaks, setPeaks] = useState<number[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    async function render() {
      const response = await fetch(src, { signal: controller.signal });
      const buffer = await response.arrayBuffer();
      if (controller.signal.aborted || !response.ok) return;
      const context = new OfflineAudioContext(1, 1, 16000);
      const decoded = await context.decodeAudioData(buffer);
      const channel = decoded.getChannelData(0);
      const values = Array.from({ length: 82 }, (_, i) => {
        let peak = 0;
        for (const sample of channel.subarray(i * channel.length / 82, (i + 1) * channel.length / 82)) {
          peak = Math.max(peak, Math.abs(sample));
        }
        return Math.sqrt(peak);
      });
      const max = Math.max(.01, ...values);
      if (!controller.signal.aborted) setPeaks(values.map(v => v / max));
    }
    void render().catch(() => { /* The audio element can still play without a waveform. */ });
    return () => controller.abort();
  }, [src]);
  return peaks;
}

function SamplePlayer({ name, src }: { name: string; src: string }) {
  const [playing, setPlaying] = useState(false);
  const [duration, setDuration] = useState(0);
  const [time, setTime] = useState(0);
  const [error, setError] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const peaks = usePeaks(src);
  useEffect(() => {
    const media = audio.current;
    if (!media || !Number.isFinite(media.duration)) return;
    const frame = requestAnimationFrame(() => setDuration(media.duration));
    return () => cancelAnimationFrame(frame);
  }, []);
  const progress = duration ? time / duration : 0;

  return (
    <div className="flex items-center gap-3 sm:gap-5">
      <audio ref={audio} src={src} preload="metadata"
        onLoadedMetadata={e => setDuration(e.currentTarget.duration)}
        onTimeUpdate={e => setTime(e.currentTarget.currentTime)}
        onPlay={e => { setPlaying(true); setDuration(e.currentTarget.duration); }}
        onPause={() => setPlaying(false)} onEnded={() => setTime(0)} onError={() => setError(true)} />
      <button type="button" aria-label={playing ? "Pause sample" : "Play " + name + " sample"}
        className="grid size-12 shrink-0 place-items-center rounded-full bg-[#92f3c6] text-[#082e23] transition hover:scale-105 hover:bg-white focus-visible:outline-white sm:size-14"
        onClick={() => {
          const el = audio.current;
          if (!el) return;
          if (playing) el.pause();
          else { setError(false); void el.play().catch(() => setError(true)); }
        }}>
        {playing ? <Pause size={20} fill="currentColor" /> : <Play className="ml-0.5" size={20} fill="currentColor" />}
      </button>
      <div className="shrink-0 text-left">
        <p className="font-semibold">{name}</p>
        <span className="text-xs text-[#c0d7d0]" role="status">{error ? "Try again" : playing ? "Playing" : time ? "Paused" : "Preview"}</span>
      </div>
      <div className="relative flex h-14 min-w-0 flex-1 items-center justify-between overflow-hidden rounded-md focus-within:ring-2 focus-within:ring-white">
        {peaks.length ? peaks.map((v,i) => (
          <span key={i} style={{ height: 3 + v * 40 }}
            className={cn("w-[.75%] rounded-full", i / peaks.length < progress ? "bg-[#92f3c6]" : "bg-[#86afa2]")} />
        )) : <span className="h-px w-full bg-white/40" />}
        <input type="range" aria-label="Sample position" min="0" max="1000" value={Math.round(progress * 1000)}
          className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
          onChange={e => {
            const el = audio.current;
            if (el && Number.isFinite(el.duration)) {
              el.currentTime = el.duration * e.currentTarget.valueAsNumber / 1000;
              setTime(el.currentTime);
            }
          }} />
      </div>
      <span className="hidden w-10 text-xs text-[#c0d7d0] tabular-nums sm:block">
        {playing || time ? timeLabel(time) : duration ? timeLabel(Math.ceil(duration)) : <Volume2 size={18} />}
      </span>
    </div>
  );
}

export function VoicePreview() {
  const [index, setIndex] = useState(0);
  const [name,, file] = samples[index];
  return (
    <section id="voices" className="voice-sample relative mx-auto w-full max-w-[610px] scroll-mt-20 rounded-[24px] border border-white/15 bg-[#102e27] px-4 pt-5 pb-3 text-white sm:px-6 sm:pt-6 sm:pb-4" aria-label="Voice samples">
      <SamplePlayer key={file} name={name} src={`/voices/${file}.wav`} />
      <div className="mt-4 flex items-center justify-between gap-1 border-t border-white/15 pt-3">
        <div className="hidden items-center gap-1.5 text-xs text-[#b8d0c8] sm:flex"><Volume2 size={15} /> Voice samples</div>
        <div className="flex max-sm:hidden">
          {samples.map(([voice, lang], i) => (
            <button key={voice} type="button" onClick={() => setIndex(i)} aria-pressed={index === i}
              className="inline-flex h-8 items-center gap-1 rounded-full px-3 text-xs font-medium text-white/85 hover:text-white focus-visible:outline-white aria-pressed:bg-white/12 aria-pressed:text-[#adffd9]">
              {index === i && <Check size={13} />} {lang}
            </button>
          ))}
        </div>
        <label className="flex w-full items-center justify-between gap-2 text-sm sm:hidden">
          Voice sample
          <select className="h-10 rounded-lg border border-white/30 bg-[#102e27] px-2 text-white" aria-label="Sample voice" value={index} onChange={e => setIndex(Number(e.target.value))}>
            {samples.map(([voice, lang], i) => <option key={voice} value={i}>{voice} · {lang}</option>)}
          </select>
        </label>
      </div>
    </section>
  );
}
