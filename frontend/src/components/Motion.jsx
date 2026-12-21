import { useEffect, useLayoutEffect, useRef, useState } from 'react';

/* GENVA motion system. One vocabulary for the whole product:
 *   duration  120 ms feedback · 200 ms state change · 320 ms entrance
 *   easing    standard cubic-bezier(.2,.8,.2,1) · decelerate cubic-bezier(.16,1,.3,1)
 * Everything goes through reducedMotion(): when the user (or a test environment) cannot
 * or does not want motion, final states are shown immediately. */

export const EASE = 'cubic-bezier(0.16, 1, 0.3, 1)';

/** True when motion should be skipped: prefers-reduced-motion, or no matchMedia (tests, SSR). */
export function reducedMotion() {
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

/** Position of the active item inside a container, for one sliding indicator element
 *  (navigation marker, tab underline). Re-measures on resize. */
export function useSlidingIndicator(containerRef, activeSelector, deps = []) {
  const [box, setBox] = useState(null);
  useLayoutEffect(() => {
    const measure = () => {
      const root = containerRef.current;
      const el = root?.querySelector(activeSelector);
      if (!root || !el) { setBox(null); return; }
      const r = root.getBoundingClientRect();
      const a = el.getBoundingClientRect();
      setBox({ x: a.left - r.left + root.scrollLeft, y: a.top - r.top + root.scrollTop, w: a.width, h: a.height });
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return box;
}

/** FLIP list animation: children carrying data-flip="key" glide from their previous
 *  position when the list reorders or filters, and new children fade up. Uses the
 *  Web Animations API, so it needs no library and is skipped under reduced motion. */
export function useFlip(containerRef, deps) {
  const rects = useRef(new Map());
  useLayoutEffect(() => {
    const root = containerRef.current;
    if (!root) return;
    const nodes = [...root.querySelectorAll(':scope > [data-flip]')];
    const next = new Map(nodes.map((n) => [n.dataset.flip, n.getBoundingClientRect()]));
    if (!reducedMotion() && typeof Element !== 'undefined' && Element.prototype.animate) {
      nodes.forEach((n, i) => {
        const before = rects.current.get(n.dataset.flip);
        const after = next.get(n.dataset.flip);
        if (before) {
          const dy = before.top - after.top;
          if (Math.abs(dy) > 1) n.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: 260, easing: EASE });
        } else if (rects.current.size) {
          n.animate([{ opacity: 0, transform: 'translateY(6px)' }, { opacity: 1, transform: 'none' }],
            { duration: 260, delay: Math.min(i, 8) * 18, easing: EASE, fill: 'backwards' });
        }
      });
    }
    rects.current = next;
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Plays a short exit animation on an element, then resolves (immediately under reduced motion). */
export function animateOut(el, { duration = 220 } = {}) {
  if (!el || reducedMotion() || !el.animate) return Promise.resolve();
  const h = el.getBoundingClientRect().height;
  const a = el.animate(
    [{ opacity: 1, transform: 'none', height: `${h}px` },
      { opacity: 0, transform: 'translateX(12px)', height: `${h}px`, offset: 0.6 },
      { opacity: 0, height: '0px', marginBottom: '0px', paddingTop: '0px', paddingBottom: '0px' }],
    { duration: duration * 1.6, easing: EASE, fill: 'forwards' });
  return a.finished.catch(() => {});
}
