import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Icon from './Icon.jsx';
import { CountUp, useSlidingIndicator } from './Motion.jsx';

/** An info icon that explains a term on hover and on keyboard focus (role="tooltip"). */
export function Tip({ children, label = 'More information' }) {
  const id = useId();
  return (
    <span className="tip">
      <button type="button" className="tip-btn" aria-label={label} aria-describedby={id}>
        <Icon name="info" size={14} />
      </button>
      <span className="tip-bubble" role="tooltip" id={id}>{children}</span>
    </span>
  );
}

/** A titled expandable section with a smooth height transition. Collapsed content stays
 *  in the document (for find-in-page and tests) but is inert, so it cannot take focus. */
export function Disclosure({ title, count, icon, defaultOpen = false, tone = '', children, testId }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  const body = useRef(null);
  useLayoutEffect(() => {
    if (!body.current) return;
    if (open) body.current.removeAttribute('inert'); else body.current.setAttribute('inert', '');
  }, [open]);
  return (
    <section className={`g-disclosure ${open ? 'open' : ''} ${tone}`} data-testid={testId}>
      <button type="button" className="g-disclosure-head" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}>
        <Icon name="chevron-right" size={16} className="g-disclosure-caret" />
        {icon && <Icon name={icon} size={16} className="g-disclosure-icon" />}
        <span className="g-disclosure-title">{title}</span>
        {typeof count === 'number' && <span className="g-count">{count}</span>}
      </button>
      <div className="g-disclosure-panel" id={id} ref={body}>
        <div className="g-disclosure-inner"><div className="g-disclosure-body">{children}</div></div>
      </div>
    </section>
  );
}

/** Ordinary metadata as plain text separated by middots: no pills, no boxes. */
export function Meta({ items, className = '' }) {
  const shown = items.filter((x) => x !== null && x !== undefined && x !== false && x !== '');
  if (!shown.length) return null;
  return <span className={`g-meta ${className}`}>{shown.map((x, i) => <span key={i}>{x}</span>)}</span>;
}

/** Difficulty as text with a small coloured dot. */
export function Difficulty({ value }) {
  if (!value) return null;
  return <span className={`g-diff ${value}`}><i aria-hidden="true" />{String(value).charAt(0).toUpperCase() + String(value).slice(1)}</span>;
}

/** Determinate (value 0–1) or indeterminate progress bar. */
export function ProgressBar({ value, label, tone = '' }) {
  const det = typeof value === 'number';
  return (
    <div className={`g-progress ${det ? '' : 'indeterminate'} ${tone}`} role="progressbar" aria-label={label}
      aria-valuemin={det ? 0 : undefined} aria-valuemax={det ? 100 : undefined} aria-valuenow={det ? Math.round(value * 100) : undefined}>
      <i style={det ? { width: `${Math.max(0, Math.min(1, value)) * 100}%` } : undefined} />
    </div>
  );
}

/** Segmented control with a sliding active indicator. `items` = [[value, label, extraClass?], …]. */
export function Segmented({ items, value, onChange, label, disabled = false, className = '' }) {
  const ref = useRef(null);
  const box = useSlidingIndicator(ref, 'button.active', [value, items.length, items.map((i) => i[1]).join('|')]);
  return (
    <div className={`segmented g-segmented ${className}`} role="group" aria-label={label} ref={ref}>
      {box && <span className="g-seg-indicator" aria-hidden="true" style={{ transform: `translate(${box.x}px, ${box.y}px)`, width: box.w, height: box.h }} />}
      {items.map(([v, text, extraClass = '']) => (
        <button key={String(v) + String(text)} type="button" className={`${value === v ? 'active' : ''} ${extraClass}`} aria-pressed={value === v}
          disabled={disabled} onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  );
}

/** Accessible modal dialog: focus moves in, Tab is trapped, Escape and the backdrop close it,
 *  and focus returns to the trigger. Animated in and out. */
export function Dialog({ open, title, children, actions, onClose, tone = '' }) {
  const [mounted, setMounted] = useState(open);
  const [closing, setClosing] = useState(false);
  const panel = useRef(null);
  const trigger = useRef(null);
  const titleId = useId();

  useEffect(() => {
    if (open) { trigger.current = document.activeElement; setMounted(true); setClosing(false); return undefined; }
    if (!mounted) return undefined;
    setClosing(true);
    const t = setTimeout(() => { setMounted(false); setClosing(false); trigger.current?.focus?.(); }, 160);
    return () => clearTimeout(t);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!mounted || closing) return undefined;
    const focusables = () => [...(panel.current?.querySelectorAll('button, [href], input, textarea, select, [tabindex]:not([tabindex="-1"])') || [])].filter((e) => !e.disabled);
    (focusables()[0] || panel.current)?.focus();
    const onKey = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
      if (e.key === 'Tab') {
        const f = focusables(); if (!f.length) return;
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [mounted, closing, onClose]);

  if (!mounted) return null;
  return createPortal(
    <div className={`g-dialog-backdrop ${closing ? 'closing' : ''}`} onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`g-dialog ${tone}`} role="dialog" aria-modal="true" aria-labelledby={titleId} ref={panel} tabIndex={-1}>
        <h2 className="g-dialog-title" id={titleId}>{title}</h2>
        <div className="g-dialog-body">{children}</div>
        <div className="g-dialog-actions">{actions}</div>
      </div>
    </div>,
    document.body,
  );
}

const VERDICT_TEXT = {
  trustworthy: 'Supported by the reference corpus',
  partially_reliable: 'Partly supported',
  misleading: 'Contradicts trusted material',
  fabricated: 'Contains invented sources or figures',
  unverifiable: 'Cannot be confirmed either way',
};

/** The verdict as the first thing a reader sees: label, meaning, and the three PS2 scores. */
export function VerdictHero({ rv, extra }) {
  const verdict = rv?.verdict || 'unverifiable';
  const num = (v) => (typeof v === 'number' ? <CountUp value={v} decimals={3} /> : '—');
  return (
    <div className={`verdict-hero v-${verdict}`} data-testid="verdict-hero">
      <div className="vh-main">
        <span className="vh-kicker">PS2 verdict</span>
        <span className="vh-verdict">{verdict.replace(/_/g, ' ')}</span>
        <span className="vh-meaning">{VERDICT_TEXT[verdict]}</span>
      </div>
      <dl className="vh-scores">
        <div><dt>Reliability<Tip label="About reliability">Overall PS2 score from 0 to 1. The verdict bands are set on this value.</Tip></dt>
          <dd className="num">{num(rv?.reliability_score)}</dd></div>
        <div><dt>Hallucination<Tip label="About hallucination probability">Risk index from unsupported claims and fabrication markers. Lower is better.</Tip></dt>
          <dd className="num">{num(rv?.hallucination_probability)}</dd></div>
        <div><dt>Confidence<Tip label="About confidence">How much evidence the score rests on (breadth of checked claims).</Tip></dt>
          <dd className="num">{num(rv?.confidence_score)}</dd></div>
        {extra}
      </dl>
    </div>
  );
}
