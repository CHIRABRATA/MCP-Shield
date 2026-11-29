import { useEffect, useRef } from "react";

interface NodePoint {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  phase: number;
}

interface DustParticle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  size: number;
  alpha: number;
}

export function PlexusBackground() {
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
    const mouse = { x: -9999, y: -9999 };

    const nodes: NodePoint[] = [];
    const dust: DustParticle[] = [];

    const initParticles = () => {
      nodes.length = 0;
      dust.length = 0;
      const nodeCount = Math.min(72, Math.max(36, Math.floor((width * height) / 22000)));
      const dustCount = Math.min(90, Math.max(40, Math.floor((width * height) / 18000)));

      for (let i = 0; i < nodeCount; i++) {
        nodes.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.45,
          vy: (Math.random() - 0.5) * 0.45,
          radius: 1.4 + Math.random() * 1.6,
          phase: Math.random() * Math.PI * 2,
        });
      }

      for (let i = 0; i < dustCount; i++) {
        dust.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.25,
          vy: -0.1 - Math.random() * 0.25,
          size: 0.7 + Math.random() * 1.8,
          alpha: 0.15 + Math.random() * 0.45,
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
    };

    const onMouseLeave = () => {
      mouse.x = -9999;
      mouse.y = -9999;
    };

    const drawFrame = (time: number) => {
      ctx.clearRect(0, 0, width, height);

      // Ambient deep obsidian + warm amber nebula glow
      const glow1 = ctx.createRadialGradient(
        width * 0.28,
        height * 0.72,
        20,
        width * 0.28,
        height * 0.72,
        Math.max(width, height) * 0.65
      );
      glow1.addColorStop(0, "rgba(217, 119, 6, 0.22)");
      glow1.addColorStop(0.42, "rgba(146, 64, 14, 0.09)");
      glow1.addColorStop(1, "rgba(6, 5, 4, 0)");
      ctx.fillStyle = glow1;
      ctx.fillRect(0, 0, width, height);

      const glow2 = ctx.createRadialGradient(
        width * 0.82,
        height * 0.24,
        10,
        width * 0.82,
        height * 0.24,
        Math.max(width, height) * 0.5
      );
      glow2.addColorStop(0, "rgba(245, 158, 11, 0.14)");
      glow2.addColorStop(0.5, "rgba(120, 53, 15, 0.05)");
      glow2.addColorStop(1, "rgba(6, 5, 4, 0)");
      ctx.fillStyle = glow2;
      ctx.fillRect(0, 0, width, height);

      if (!reducedMotion) {
        for (const n of nodes) {
          n.x += n.vx;
          n.y += n.vy;

          // Subtle mouse repulsion/attraction
          const dx = mouse.x - n.x;
          const dy = mouse.y - n.y;
          const dist = Math.hypot(dx, dy);
          if (dist < 160 && dist > 1) {
            n.x -= (dx / dist) * 0.35;
            n.y -= (dy / dist) * 0.35;
          }

          if (n.x < -30) n.x = width + 30;
          if (n.x > width + 30) n.x = -30;
          if (n.y < -30) n.y = height + 30;
          if (n.y > height + 30) n.y = -30;
        }

        for (const d of dust) {
          d.x += d.vx;
          d.y += d.vy;
          if (d.y < -10) {
            d.y = height + 10;
            d.x = Math.random() * width;
          }
          if (d.x < -10) d.x = width + 10;
          if (d.x > width + 10) d.x = -10;
        }
      }

      const maxDist = 175;

      // Draw translucent triangular facets for low-poly plexus look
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
              const alpha =
                (1 - Math.max(dab, dac, dbc) / maxDist) * 0.085;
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

      // Draw glowing wireframe edges
      ctx.lineWidth = 0.85;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const dist = Math.hypot(a.x - b.x, a.y - b.y);
          if (dist < maxDist) {
            const alpha = (1 - dist / maxDist) * 0.45;
            ctx.strokeStyle = `rgba(245, 158, 11, ${alpha.toFixed(4)})`;
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
          }
        }
      }

      // Draw bright vertex nodes
      for (const n of nodes) {
        const pulse = 0.65 + 0.35 * Math.sin(time * 0.002 + n.phase);
        ctx.fillStyle = `rgba(251, 191, 36, ${(0.55 * pulse).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.radius, 0, Math.PI * 2);
        ctx.fill();
      }

      // Draw floating bokeh dust
      for (const d of dust) {
        ctx.fillStyle = `rgba(251, 146, 60, ${d.alpha})`;
        ctx.beginPath();
        ctx.arc(d.x, d.y, d.size, 0, Math.PI * 2);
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
  }, []);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0"
    />
  );
}

