import { useId } from 'react';
import Icon from './Icon.jsx';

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

/** A titled expandable section. Keeps detail available without filling the page. */
export function Disclosure({ title, count, icon, defaultOpen = false, tone = '', children, testId }) {
  return (
    <details className={`disclosure ${tone}`} open={defaultOpen} data-testid={testId}>
      <summary>
        <Icon name="chevron-right" size={16} className="disclosure-caret" />
        {icon && <Icon name={icon} size={16} />}
        <span className="disclosure-title">{title}</span>
        {typeof count === 'number' && <span className="disclosure-count">{count}</span>}
      </summary>
      <div className="disclosure-body">{children}</div>
    </details>
  );
}

const VERDICT_TEXT = {
  trustworthy: 'Supported by the reference corpus',
  partially_reliable: 'Partly supported',
  misleading: 'Contradicts trusted material',
  fabricated: 'Contains invented sources or figures',
  unverifiable: 'Cannot be confirmed either way',
};

const fmt = (v, d = 3) => (typeof v === 'number' ? v.toFixed(d) : '—');

/** The verdict as the first thing a reader sees: label, meaning, and the three PS2 scores. */
export function VerdictHero({ rv, extra }) {
  const verdict = rv?.verdict || 'unverifiable';
  return (
    <div className={`verdict-hero v-${verdict}`} data-testid="verdict-hero">
      <div className="vh-main">
        <span className="vh-kicker">PS2 verdict</span>
        <span className="vh-verdict">{verdict.replace(/_/g, ' ')}</span>
        <span className="vh-meaning">{VERDICT_TEXT[verdict]}</span>
      </div>
      <dl className="vh-scores">
        <div><dt>Reliability<Tip label="About reliability">Overall PS2 score from 0 to 1. The verdict bands are set on this value.</Tip></dt>
          <dd className="num">{fmt(rv?.reliability_score)}</dd></div>
        <div><dt>Hallucination<Tip label="About hallucination probability">Risk index from unsupported claims and fabrication markers. Lower is better.</Tip></dt>
          <dd className="num">{fmt(rv?.hallucination_probability)}</dd></div>
        <div><dt>Confidence<Tip label="About confidence">How much evidence the score rests on (breadth of checked claims).</Tip></dt>
          <dd className="num">{fmt(rv?.confidence_score)}</dd></div>
        {extra}
      </dl>
    </div>
  );
}
