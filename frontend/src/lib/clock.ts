"use client";

import { useSyncExternalStore } from "react";

/**
 * One clock for the whole app. Every "3 min ago" label reads it, so they all move together without each
 * component running its own timer. It ticks every TICK_MS while anything is watching, and at once when the tab
 * becomes visible again (browsers slow timers down in background tabs).
 *
 * Before the first tick the value is 0: reading the time during render would make prerendered output depend on
 * when it was rendered. Components show nothing time-relative until it is set (one frame after mount).
 */
const TICK_MS = 15_000;

let now = 0;
let timer: ReturnType<typeof setInterval> | null = null;
const listeners = new Set<() => void>();

function tick() {
  now = Date.now();
  listeners.forEach((l) => l());
}

function onVisible() {
  if (document.visibilityState === "visible") tick();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  if (listeners.size === 1) {
    queueMicrotask(tick);
    timer = setInterval(tick, TICK_MS);
    document.addEventListener("visibilitychange", onVisible);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      if (timer) clearInterval(timer);
      timer = null;
      document.removeEventListener("visibilitychange", onVisible);
    }
  };
}

/** The shared current time in ms (0 until the clock has started). Re-renders every 15 s. */
export function useNow(): number {
  return useSyncExternalStore(
    subscribe,
    () => now,
    () => 0,
  );
}
