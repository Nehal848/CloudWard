import { useEffect, useRef } from 'react';

/**
 * Reusable 2D Canvas deep dark blue orbital wave, 2,000 comet-tail particle vortex,
 * and interactive cursor-hover cloud mist trail.
 * Pauses automatically when scrolled off-screen (via IntersectionObserver) or unmounted.
 */
export default function OrbitalVortexCanvas({ pulseCount = 0 }) {
  const canvasRef = useRef(null);
  const pulseBoostRef = useRef(0);

  useEffect(() => {
    if (pulseCount > 0) {
      pulseBoostRef.current = 1.65;
    }
  }, [pulseCount]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const RING_COUNT = 44;
    const PARTICLE_COUNT = 2000;
    const MAX_CLOUDS = 48;
    const PALETTE = ['#051336', '#0A1E4D', '#0E2A6B', '#163C96', '#1D4ED8'];

    let width = 0;
    let height = 0;
    let mouseX = 0;
    let mouseY = 0;
    let targetMouseX = 0;
    let targetMouseY = 0;
    let cursorX = -999;
    let cursorY = -999;
    let cursorActive = false;
    let lastCloudSpawn = 0;
    let t = 0;
    let rafId = null;
    let isVisible = true;

    const clouds = [];

    const particles = Array.from({ length: PARTICLE_COUNT }, (_, i) => {
      const rNorm = 0.08 + Math.pow(Math.random(), 0.78) * 0.92;
      return {
        rNorm,
        angle: Math.random() * Math.PI * 2,
        speed: (0.0022 + (1 - rNorm) * 0.0045) * (0.75 + Math.random() * 0.5),
        tailLen: 0.045 + Math.random() * 0.075,
        size: 0.7 + Math.random() * 1.1,
        color: PALETTE[i % PALETTE.length],
        alpha: 0.14 + Math.random() * 0.34,
      };
    });

    function resize() {
      const parent = canvas.parentElement;
      if (!parent) return;
      const rect = parent.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = rect.width;
      height = rect.height;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function spawnCloudPuff(x, y) {
      if (prefersReducedMotion) return;
      const lobeCount = 3;
      for (let k = 0; k < lobeCount; k += 1) {
        if (clouds.length >= MAX_CLOUDS) clouds.shift();
        clouds.push({
          x: x + (Math.random() - 0.5) * 44,
          y: y + (Math.random() - 0.5) * 26,
          vx: (Math.random() - 0.5) * 0.55,
          vy: -0.22 - Math.random() * 0.35,
          r: 26 + Math.random() * 38,
          grow: 0.35 + Math.random() * 0.35,
          life: 1.0,
          decay: 0.011 + Math.random() * 0.008,
          tint: k % 2 === 0 ? '255, 255, 255' : '219, 234, 254',
        });
      }
    }

    function computeWave(theta, rNorm, time, waveStrength) {
      const h1 = Math.sin(theta * 5 - time * 1.15 + rNorm * 9.0) * 14.0;
      const h2 = Math.cos(theta * 3 + time * 0.75 - rNorm * 6.0) * 8.0;
      const h3 = Math.sin(theta * 8 - time * 1.6 + rNorm * 12.0) * 4.5;
      return (h1 + h2 + h3) * waveStrength * rNorm;
    }

    function drawCloudHoverEffect() {
      if (cursorActive) {
        const aura = ctx.createRadialGradient(cursorX, cursorY, 4, cursorX, cursorY, 130);
        aura.addColorStop(0, 'rgba(255, 255, 255, 0.65)');
        aura.addColorStop(0.45, 'rgba(219, 234, 254, 0.38)');
        aura.addColorStop(0.8, 'rgba(147, 197, 253, 0.14)');
        aura.addColorStop(1, 'rgba(244, 248, 253, 0)');
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(cursorX, cursorY, 130, 0, Math.PI * 2);
        ctx.fill();
      }

      for (let i = clouds.length - 1; i >= 0; i -= 1) {
        const c = clouds[i];
        c.x += c.vx;
        c.y += c.vy;
        c.r += c.grow;
        c.life -= c.decay;
        if (c.life <= 0) {
          clouds.splice(i, 1);
          continue;
        }
        const grad = ctx.createRadialGradient(c.x, c.y, c.r * 0.12, c.x, c.y, c.r);
        grad.addColorStop(0, `rgba(${c.tint}, ${(0.48 * c.life).toFixed(3)})`);
        grad.addColorStop(0.55, `rgba(219, 234, 254, ${(0.24 * c.life).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(244, 248, 253, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.ellipse(c.x, c.y, c.r * 1.25, c.r * 0.78, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    function drawFrame() {
      if (width === 0 || height === 0) resize();
      if (width === 0 || height === 0) return;

      ctx.clearRect(0, 0, width, height);
      mouseX += (targetMouseX - mouseX) * 0.05;
      mouseY += (targetMouseY - mouseY) * 0.05;
      if (pulseBoostRef.current > 0.01) pulseBoostRef.current *= 0.965;
      else pulseBoostRef.current = 0;

      const cycle = (t % 10.0) / 10.0;
      let waveStrength = 0.08;
      if (cycle > 0.4) {
        const local = (cycle - 0.4) / 0.6;
        waveStrength = 0.08 + 0.92 * Math.sin(local * Math.PI);
      }
      waveStrength = Math.min(1.8, waveStrength + pulseBoostRef.current);
      if (prefersReducedMotion) waveStrength = 0.25;

      const cx = width * 0.5 + mouseX;
      const cy = height * 0.36 + mouseY;
      const maxRx = Math.max(width * 0.68, 520);
      const tilt = 0.25;

      for (let i = 1; i <= RING_COUNT; i++) {
        const rNorm = 0.06 + (i / RING_COUNT) * 0.94;
        const rx = maxRx * Math.pow(rNorm, 1.08);
        const ry = rx * tilt;

        ctx.beginPath();
        const segs = 120;
        for (let s = 0; s <= segs; s++) {
          const theta = (s / segs) * Math.PI * 2;
          const w = computeWave(theta, rNorm, t, waveStrength);
          const x = cx + Math.cos(theta) * (rx + w * 0.9);
          const y = cy + Math.sin(theta) * ry + w;
          if (s === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();

        const isBand = i % 4 === 0;
        const alpha = isBand ? 0.075 : 0.14;
        ctx.strokeStyle =
          i % 3 === 0
            ? `rgba(5, 19, 54, ${alpha})`
            : i % 2 === 0
            ? `rgba(11, 34, 89, ${alpha})`
            : `rgba(29, 78, 216, ${alpha * 0.85})`;
        ctx.lineWidth = isBand ? 4.2 : 0.95;
        ctx.stroke();
      }

      for (let i = 0; i < PARTICLE_COUNT; i++) {
        const p = particles[i];
        if (!prefersReducedMotion) p.angle += p.speed;

        const rx = maxRx * Math.pow(p.rNorm, 1.08);
        const ry = rx * tilt;

        const wHead = computeWave(p.angle, p.rNorm, t, waveStrength);
        const hx = cx + Math.cos(p.angle) * (rx + wHead * 0.9);
        const hy = cy + Math.sin(p.angle) * ry + wHead;

        const tailAngle = p.angle - p.tailLen;
        const wTail = computeWave(tailAngle, p.rNorm, t, waveStrength);
        const tx = cx + Math.cos(tailAngle) * (rx + wTail * 0.9);
        const ty = cy + Math.sin(tailAngle) * ry + wTail;

        const depth = 0.55 + 0.45 * ((Math.sin(p.angle) + 1) * 0.5);
        ctx.beginPath();
        ctx.moveTo(tx, ty);
        ctx.lineTo(hx, hy);
        ctx.strokeStyle = p.color;
        ctx.globalAlpha = p.alpha * depth;
        ctx.lineWidth = p.size * depth;
        ctx.lineCap = 'round';
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      drawCloudHoverEffect();

      ctx.save();
      ctx.globalCompositeOperation = 'destination-out';
      const maskGrad = ctx.createLinearGradient(0, height * 0.72, 0, height);
      maskGrad.addColorStop(0, 'rgba(0,0,0,0)');
      maskGrad.addColorStop(1, 'rgba(0,0,0,1)');
      ctx.fillStyle = maskGrad;
      ctx.fillRect(0, height * 0.72, width, height * 0.28);
      ctx.restore();
    }

    function loop() {
      if (!isVisible) {
        rafId = null;
        return;
      }
      drawFrame();
      if (!prefersReducedMotion) {
        t += 0.016;
        rafId = requestAnimationFrame(loop);
      }
    }

    function onMouseMove(e) {
      targetMouseX = (e.clientX / (window.innerWidth || 1) - 0.5) * 24;
      targetMouseY = (e.clientY / (window.innerHeight || 1) - 0.5) * 14;

      const rect = canvas.getBoundingClientRect();
      if (
        e.clientX >= rect.left &&
        e.clientX <= rect.right &&
        e.clientY >= rect.top &&
        e.clientY <= rect.bottom
      ) {
        cursorX = e.clientX - rect.left;
        cursorY = e.clientY - rect.top;
        cursorActive = true;
        const now = performance.now();
        if (now - lastCloudSpawn > 42) {
          lastCloudSpawn = now;
          spawnCloudPuff(cursorX, cursorY);
        }
      } else {
        cursorActive = false;
      }
    }

    const observer = new IntersectionObserver(
      (entries) => {
        isVisible = entries[0]?.isIntersecting ?? true;
        if (isVisible && rafId === null) loop();
        if (!isVisible && rafId !== null) {
          cancelAnimationFrame(rafId);
          rafId = null;
        }
      },
      { threshold: 0.01 }
    );
    observer.observe(canvas);

    resize();
    window.addEventListener('resize', resize);
    window.addEventListener('mousemove', onMouseMove, { passive: true });
    loop();

    return () => {
      observer.disconnect();
      window.removeEventListener('resize', resize);
      window.removeEventListener('mousemove', onMouseMove);
      if (rafId !== null) cancelAnimationFrame(rafId);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      className="absolute inset-0 w-full h-full pointer-events-none"
      aria-hidden="true"
    />
  );
}
