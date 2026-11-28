import React, { useMemo } from 'react';
import './StarrySky.css';

interface Star {
  id: number;
  x: number;
  y: number;
  size: number;
  opacity: number;
  duration: number;
  delay: number;
  color: string;
  glow: boolean;
}

// Deterministic pseudo-random generator so stars stay stable across renders
function seededRandom(seed: number): number {
  const x = Math.sin(seed * 9301 + 49297) * 233280;
  return x - Math.floor(x);
}

export const StarrySky: React.FC = () => {
  const stars = useMemo<Star[]>(() => {
    const colors = ['#ffffff', '#e0f2fe', '#bae6fd', '#c7d2fe', '#fef9c3'];
    return Array.from({ length: 135 }, (_, i) => {
      const r1 = seededRandom(i + 1);
      const r2 = seededRandom(i * 3 + 7);
      const r3 = seededRandom(i * 7 + 13);
      const r4 = seededRandom(i * 11 + 19);
      const r5 = seededRandom(i * 17 + 29);

      const isBright = r3 > 0.86;
      const size = isBright ? 2 + r4 * 1.4 : 0.9 + r4 * 1.3;

      return {
        id: i,
        x: r1 * 100,
        y: r2 * 100,
        size,
        opacity: isBright ? 0.75 + r5 * 0.25 : 0.35 + r5 * 0.5,
        duration: 2.5 + r3 * 4.5,
        delay: r4 * 6,
        color: colors[Math.floor(r5 * colors.length)],
        glow: isBright,
      };
    });
  }, []);

  return (
    <div className="starry-sky-layer" aria-hidden="true">
      {/* Deep sky gradient + subtle cosmic horizon glow */}
      <div className="sky-gradient-base" />
      <div className="sky-nebula-glow sky-nebula-top" />
      <div className="sky-nebula-glow sky-nebula-horizon" />

      {/* Twinkling starfield */}
      <div className="stars-container">
        {stars.map((star) => (
          <span
            key={star.id}
            className={`sky-star ${star.glow ? 'sky-star-bright' : ''}`}
            style={{
              left: `${star.x}%`,
              top: `${star.y}%`,
              width: `${star.size}px`,
              height: `${star.size}px`,
              backgroundColor: star.color,
              opacity: star.opacity,
              animationDuration: `${star.duration}s`,
              animationDelay: `${star.delay}s`,
              boxShadow: star.glow ? `0 0 ${star.size * 3}px ${star.color}` : undefined,
            }}
          />
        ))}
      </div>

      {/* Occasional subtle shooting stars */}
      <div className="shooting-star shooting-star-1" />
      <div className="shooting-star shooting-star-2" />
    </div>
  );
};
