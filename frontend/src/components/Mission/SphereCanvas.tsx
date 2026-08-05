import { useEffect, useRef } from 'react';

/**
 * The particle sphere, extracted so it can be rendered anywhere.
 *
 * It was previously welded inside VaultSphere's panel, which meant the Hub's
 * ring could not use it without a second renderer. One renderer, two homes:
 * a stats panel, and the centre of the mission ring.
 *
 * `energy` (0..1) drives how fast and how brightly it turns. Idle work should
 * look idle — a still sphere is information, not a missing animation — so the
 * caller raises energy when agents are working and lets it decay when they
 * stop. `prefers-reduced-motion` freezes rotation entirely.
 */

const IDLE_PARTICLE_COUNT = 180;
const MAX_PARTICLE_COUNT = 2000;
const MIN_PARTICLE_COUNT = 60;

interface Particle {
  theta: number;
  phi: number;
  radiusJitter: number;
}

export function particleCountFor(nodeCount: number): number {
  if (nodeCount <= 0) return IDLE_PARTICLE_COUNT;
  return Math.min(MAX_PARTICLE_COUNT, Math.max(MIN_PARTICLE_COUNT, nodeCount * 4));
}

function makeParticles(count: number): Particle[] {
  const particles: Particle[] = [];
  for (let i = 0; i < count; i += 1) {
    particles.push({
      theta: Math.random() * Math.PI * 2,
      phi: Math.acos(2 * Math.random() - 1),
      radiusJitter: 0.85 + Math.random() * 0.15,
    });
  }
  return particles;
}

export interface SphereCanvasProps {
  /** Rendered width and height in CSS pixels. */
  size?: number;
  /** Particle count, usually derived from how much is in the knowledge base. */
  count?: number;
  /** 0 = idle, 1 = working hard. Drives rotation speed and brightness. */
  energy?: number;
  className?: string;
}

export function SphereCanvas({
  size = 220,
  count = IDLE_PARTICLE_COUNT,
  energy = 0,
  className,
}: SphereCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const particlesRef = useRef<Particle[]>(makeParticles(count));
  const rotationRef = useRef(0);
  const energyRef = useRef(energy);
  const reducedMotionRef = useRef(false);

  // Read through a ref so a changing energy does not tear down the animation.
  energyRef.current = energy;

  useEffect(() => {
    particlesRef.current = makeParticles(count);
  }, [count]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    reducedMotionRef.current = mediaQuery.matches;
    const onMotionPreferenceChange = (e: MediaQueryListEvent) => {
      reducedMotionRef.current = e.matches;
    };
    mediaQuery.addEventListener('change', onMotionPreferenceChange);

    // Reference 2's sphere runs blue → magenta → cyan; depth picks the stop,
    // so the far side reads cool and the near side lights up. Deliberately
    // independent of --color-accent: tying it to the accent turned the whole
    // thing one flat colour, which is the one thing that image is not.
    const styles = getComputedStyle(canvas);
    const stops = [
      styles.getPropertyValue('--color-sphere-core').trim() || '#2f6bff',
      styles.getPropertyValue('--color-sphere-mid').trim() || '#b445ff',
      styles.getPropertyValue('--color-sphere-edge').trim() || '#22d3ee',
    ];

    const dpr = window.devicePixelRatio || 1;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    canvas.style.width = `${size}px`;
    canvas.style.height = `${size}px`;
    ctx.scale(dpr, dpr);

    let frameId = 0;
    const render = () => {
      const boost = Math.max(0, Math.min(1, energyRef.current));
      ctx.clearRect(0, 0, size, size);
      const cx = size / 2;
      const cy = size / 2;
      const radius = size * 0.38;

      for (const p of particlesRef.current) {
        const theta = p.theta + rotationRef.current;
        const x = Math.sin(p.phi) * Math.cos(theta);
        const y = Math.cos(p.phi);
        const z = Math.sin(p.phi) * Math.sin(theta);

        const px = cx + x * radius * p.radiusJitter;
        const py = cy + y * radius * p.radiusJitter;
        const depth = (z + 1) / 2;

        ctx.beginPath();
        ctx.arc(px, py, 0.6 + depth * (1.1 + boost * 0.8), 0, Math.PI * 2);
        // Depth selects the stop: back half blue, equator magenta, front cyan.
        ctx.fillStyle = stops[Math.min(stops.length - 1, Math.floor(depth * stops.length))];
        ctx.globalAlpha = Math.min(1, 0.15 + depth * (0.55 + boost * 0.35));
        ctx.fill();
      }
      ctx.globalAlpha = 1;

      if (!reducedMotionRef.current) {
        rotationRef.current += 0.0015 + boost * 0.006;
      }
      frameId = requestAnimationFrame(render);
    };

    frameId = requestAnimationFrame(render);
    return () => {
      cancelAnimationFrame(frameId);
      mediaQuery.removeEventListener('change', onMotionPreferenceChange);
    };
  }, [size]);

  return (
    <canvas
      ref={canvasRef}
      className={className}
      aria-hidden="true"
      // Own token, not --color-accent-glow (orange) — the particles are
      // blue→magenta→cyan, so the glow around them should be too.
      style={{ filter: 'drop-shadow(0 0 24px var(--color-sphere-glow))' }}
    />
  );
}
