import { useEffect, useRef, useState } from 'react';

/** True when the user asked for reduced motion, or the environment cannot tell (tests, SSR):
 *  in both cases numbers and transitions are shown in their final state immediately. */
function reducedMotion() {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return true;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** Animates a number from its previous value to the new one (ease-out, ~0.7 s).
 *  Always renders the real value; the animation only interpolates between real values. */
export function CountUp({ value, decimals = 0, duration = 700, suffix = '' }) {
  const target = typeof value === 'number' && Number.isFinite(value) ? value : null;
  const [shown, setShown] = useState(() => (reducedMotion() ? target : 0));
  const from = useRef(shown ?? 0);

  useEffect(() => {
    if (target === null) return undefined;
    if (reducedMotion()) { setShown(target); from.current = target; return undefined; }
    const start = performance.now();
    const origin = from.current ?? 0;
    let frame;
    const tick = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - (1 - t) ** 3;
      setShown(origin + (target - origin) * eased);
      if (t < 1) frame = requestAnimationFrame(tick);
      else from.current = target;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);

  if (target === null) return <span>—</span>;
  return <span className="num">{(shown ?? target).toFixed(decimals)}{suffix}</span>;
}

/** Staggered entrance: children animate in one after another (CSS handles timing and reduced motion). */
export function Stagger({ as: Tag = 'div', className = '', children, ...rest }) {
  const items = Array.isArray(children) ? children : [children];
  return (
    <Tag className={`stagger ${className}`} {...rest}>
      {items.map((child, i) => (child ? <div className="stagger-item" style={{ '--i': i }} key={child.key ?? i}>{child}</div> : null))}
    </Tag>
  );
}
