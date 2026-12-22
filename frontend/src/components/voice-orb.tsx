"use client";

import { useEffect, useRef } from "react";

// Draw a family of closed curves. The phase offset between layers creates the folds.
function paint(ctx: CanvasRenderingContext2D, phase: number) {
  const tau = Math.PI * 2;
  ctx.clearRect(-420, -420, 840, 840);
  const ink = ctx.createLinearGradient(-170, 215, 130, -230);
  ink.addColorStop(0, "#8ccec6");
  ink.addColorStop(.27, "#1ba99b");
  ink.addColorStop(.48, "#006653");
  ink.addColorStop(.68, "#04af8c");
  ink.addColorStop(.9, "#52da87");
  ink.addColorStop(1, "#c9ffc4");
  ctx.strokeStyle = ink;
  ctx.lineWidth = 1.35;
  for (let layer = 0; layer <= 182; layer++) {
    const t = layer / 182;
    const a = t * tau;
    ctx.beginPath();
    ctx.globalAlpha = .48 + .29 * Math.cos(a + 1);
    for (let i = 0; i <= 240; i++) {
      const u = tau * i / 240;
      const fold = Math.sin(2 * u - a + .4 * Math.sin(phase));
      const r = 165 + 41 * Math.sin(a + u) + 38 * fold + 14 * Math.sin(3 * u + phase);
      const x = r * Math.cos(u) + 39 * Math.sin(a);
      const y = r * Math.sin(u) + 68 * Math.cos(a + .7) + 16 * Math.sin(3 * u - a);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.stroke();
  }
}

export function VoiceOrb({ active = false }: { active?: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(1.38, 0, 0, 1.28, 505, 456);
    paint(ctx, 0);
    if (!active || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let id = 0;
    let last = 0;
    function tick(time: number) {
      if (ctx && time - last > 50) {
        paint(ctx, time * .0016);
        last = time;
      }
      id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [active]);

  return <canvas aria-hidden="true" width="960" height="960" className="pointer-events-none block aspect-square w-full" ref={canvas} />;
}
