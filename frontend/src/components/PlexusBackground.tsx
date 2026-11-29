import { useEffect, useRef } from "react";

interface NodePoint {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  phase: number;
}

interface BokehOrb {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  alpha: number;
  phase: number;
  hue: "amber" | "gold" | "champagne" | "blue";
}

interface PlexusBackgroundProps {
  subtle?: boolean;
}

const BOKEH_COLORS: Record<BokehOrb["hue"], [number, number, number]> = {
  amber: [245, 158, 11],
  gold: [251, 191, 36],
  champagne: [253, 230, 138],
  blue: [59, 130, 246],
};

export function PlexusBackground({ subtle = false }: PlexusBackgroundProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let animationId = 0;
    let width = 0;
    let height = 0;
    const mouse = { x: -9999, y: -9999, active: false };

    const nodes: NodePoint[] = [];
    const bokeh: BokehOrb[] = [];

    const initParticles = () => {
      nodes.length = 0;
      bokeh.length = 0;

      const nodeCount = subtle
        ? 24
        : Math.min(68, Math.max(34, Math.floor((width * height) / 23000)));
      const bokehCount = subtle
        ? 18
        : Math.min(54, Math.max(26, Math.floor((width * height) / 28000)));

      for (let i = 0; i < nodeCount; i++) {
        nodes.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.38,
          vy: (Math.random() - 0.5) * 0.38,
          radius: 1.3 + Math.random() * 1.5,
          phase: Math.random() * Math.PI * 2,
        });
      }

      const hues: BokehOrb["hue"][] = ["amber", "amber", "gold", "champagne", "blue"];
      for (let i = 0; i < bokehCount; i++) {
        bokeh.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.22,
          vy: -0.08 - Math.random() * 0.24,
          radius: 6 + Math.random() * 26,
          alpha: (subtle ? 0.04 : 0.07) + Math.random() * (subtle ? 0.06 : 0.14),
          phase: Math.random() * Math.PI * 2,
          hue: hues[i % hues.length],
        });
      }
    };

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      initParticles();
    };

    const onMouseMove = (e: MouseEvent) => {
      mouse.x = e.clientX;
      mouse.y = e.clientY;
      mouse.active = true;
    };

    const onMouseLeave = () => {
      mouse.x = -9999;
      mouse.y = -9999;
      mouse.active = false;
    };

    const drawFrame = (time: number) => {
      ctx.clearRect(0, 0, width, height);

      // Base #060504 obsidian fill
      ctx.fillStyle = "#060504";
      ctx.fillRect(0, 0, width, height);

      const opacityScale = subtle ? 0.45 : 1;

      // Ambient warm amber radial glows
      const glow1 = ctx.createRadialGradient(
        width * 0.26,
        height * 0.72,
        20,
        width * 0.26,
        height * 0.72,
        Math.max(width, height) * 0.62
      );
      glow1.addColorStop(0, `rgba(217, 119, 6, ${(0.2 * opacityScale).toFixed(3)})`);
      glow1.addColorStop(0.45, `rgba(146, 64, 14, ${(0.08 * opacityScale).toFixed(3)})`);
      glow1.addColorStop(1, "rgba(6, 5, 4, 0)");
      ctx.fillStyle = glow1;
      ctx.fillRect(0, 0, width, height);

      const glow2 = ctx.createRadialGradient(
        width * 0.82,
        height * 0.22,
        10,
        width * 0.82,
        height * 0.22,
        Math.max(width, height) * 0.48
      );
      glow2.addColorStop(0, `rgba(245, 158, 11, ${(0.12 * opacityScale).toFixed(3)})`);
      glow2.addColorStop(0.55, `rgba(30, 64, 175, ${(0.05 * opacityScale).toFixed(3)})`);
      glow2.addColorStop(1, "rgba(6, 5, 4, 0)");
      ctx.fillStyle = glow2;
      ctx.fillRect(0, 0, width, height);

      // Interactive cursor spotlight
      if (!reducedMotion && mouse.active) {
        const cursorGlow = ctx.createRadialGradient(
          mouse.x,
          mouse.y,
          0,
          mouse.x,
          mouse.y,
          220
        );
        cursorGlow.addColorStop(0, `rgba(251, 191, 36, ${(0.12 * opacityScale).toFixed(3)})`);
        cursorGlow.addColorStop(0.5, `rgba(245, 158, 11, ${(0.04 * opacityScale).toFixed(3)})`);
        cursorGlow.addColorStop(1, "rgba(6, 5, 4, 0)");
        ctx.fillStyle = cursorGlow;
        ctx.fillRect(0, 0, width, height);
      }

      if (!reducedMotion) {
        for (const n of nodes) {
          n.x += n.vx;
          n.y += n.vy;

          const dx = mouse.x - n.x;
          const dy = mouse.y - n.y;
          const dist = Math.hypot(dx, dy);
          if (dist < 170 && dist > 1) {
            n.x -= (dx / dist) * 0.35;
            n.y -= (dy / dist) * 0.35;
          }

          if (n.x < -30) n.x = width + 30;
          if (n.x > width + 30) n.x = -30;
          if (n.y < -30) n.y = height + 30;
          if (n.y > height + 30) n.y = -30;
        }

        for (const orb of bokeh) {
          orb.x += orb.vx + Math.sin(time * 0.0007 + orb.phase) * 0.12;
          orb.y += orb.vy;

          const dx = mouse.x - orb.x;
          const dy = mouse.y - orb.y;
          const dist = Math.hypot(dx, dy);
          if (dist < 190 && dist > 1) {
            orb.x -= (dx / dist) * 0.25;
            orb.y -= (dy / dist) * 0.25;
          }

          if (orb.y < -orb.radius - 10) {
            orb.y = height + orb.radius + 10;
            orb.x = Math.random() * width;
          }
          if (orb.x < -orb.radius - 10) orb.x = width + orb.radius + 10;
          if (orb.x > width + orb.radius + 10) orb.x = -orb.radius - 10;
        }
      }

      // Light floating bokeh particles (soft radial gradients)
      for (const orb of bokeh) {
        const pulse = 0.78 + 0.22 * Math.sin(time * 0.0014 + orb.phase);
        const [r, g, b] = BOKEH_COLORS[orb.hue];
        const peakAlpha = orb.alpha * pulse * (orb.hue === "blue" ? 0.65 : 1);
        const grad = ctx.createRadialGradient(
          orb.x,
          orb.y,
          0,
          orb.x,
          orb.y,
          orb.radius
        );
        grad.addColorStop(0, `rgba(${r}, ${g}, ${b}, ${peakAlpha.toFixed(4)})`);
        grad.addColorStop(0.45, `rgba(${r}, ${g}, ${b}, ${(peakAlpha * 0.42).toFixed(4)})`);
        grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, 0)`);

        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(orb.x, orb.y, orb.radius, 0, Math.PI * 2);
        ctx.fill();
      }

      const maxDist = subtle ? 145 : 175;

      // Low-poly triangular facets
      if (!subtle) {
        for (let i = 0; i < nodes.length; i++) {
          const a = nodes[i];
          for (let j = i + 1; j < nodes.length; j++) {
            const b = nodes[j];
            const dab = Math.hypot(a.x - b.x, a.y - b.y);
            if (dab > maxDist) continue;

            for (let k = j + 1; k < nodes.length; k++) {
              const c = nodes[k];
              const dac = Math.hypot(a.x - c.x, a.y - c.y);
              const dbc = Math.hypot(b.x - c.x, b.y - c.y);
              if (dac < maxDist && dbc < maxDist) {
                const alpha = (1 - Math.max(dab, dac, dbc) / maxDist) * 0.07;
                ctx.fillStyle = `rgba(217, 119, 6, ${alpha.toFixed(4)})`;
                ctx.beginPath();
                ctx.moveTo(a.x, a.y);
                ctx.lineTo(b.x, b.y);
                ctx.lineTo(c.x, c.y);
                ctx.closePath();
                ctx.fill();
              }
            }
          }
        }
      }

      // Wireframe edges
      ctx.lineWidth = subtle ? 0.6 : 0.85;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const dist = Math.hypot(a.x - b.x, a.y - b.y);
          if (dist < maxDist) {
            const alpha = (1 - dist / maxDist) * 0.4 * opacityScale;
            ctx.strokeStyle = `rgba(245, 158, 11, ${alpha.toFixed(4)})`;
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
          }
        }
      }

      // Bright vertex nodes
      for (const n of nodes) {
        const pulse = 0.65 + 0.35 * Math.sin(time * 0.002 + n.phase);
        ctx.fillStyle = `rgba(251, 191, 36, ${(0.52 * pulse * opacityScale).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
        ctx.fill();
      }

      if (!reducedMotion) {
        animationId = window.requestAnimationFrame(drawFrame);
      }
    };

    resize();
    animationId = window.requestAnimationFrame(drawFrame);
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseleave", onMouseLeave);

    return () => {
      window.cancelAnimationFrame(animationId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseleave", onMouseLeave);
    };
  }, [subtle]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0"
    />
  );
}
