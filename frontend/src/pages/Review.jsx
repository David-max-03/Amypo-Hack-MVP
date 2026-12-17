import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api.js';
import { AttemptTimeline, EvidenceTable, RegenerationDetail } from '../components/CandidateCard.jsx';
import FlaggedSpans from '../components/FlaggedSpans.jsx';
import PageHeader from '../components/PageHeader.jsx';
import ScoreBar from '../components/ScoreBar.jsx';
import { useToast } from '../components/Toast.jsx';
import TaxonomyFilters from '../components/TaxonomyFilters.jsx';
import { VerificationPanel } from '../components/ValidationReport.jsx';
import { areaLabel, areaOf, difficultyOf, matchesFilters, useAppData } from '../state/AppData.jsx';
import { REVIEW_CATEGORIES, answerView, premiseView, reviewCategories } from '../verification.js';

const CATEGORY = Object.fromEntries(REVIEW_CATEGORIES.map((c) => [c.key, c]));

/** Keys typed into a field are text, not shortcuts. */
const typing = (el) => el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);

function ReasonChips({ keys }) {
  return keys.map((k) => (
    <span key={k} className={`reason-chip cat-${k}`} title={CATEGORY[k].hint}>{CATEGORY[k].label}</span>
  ));
}

function Detail({ item, taxonomy, note, onNote, busy, onAct, position }) {
  const av = item.answer_validation;
  const reasons = [...(item.review_reasons || []), ...(item.structural_reasons || [])];
  return (
    <article className="inspect-detail review-detail" data-testid="review-detail" aria-label="Selected review item">
      <div className="review-bar">
        <div className="review-bar-meta">
          <span className="badge REVIEW">REVIEW</span>
          <span className="review-pos">{position}</span>
        </div>
        <div className="review-actions">
          <input placeholder="Reviewer note (optional)" aria-label="Reviewer note" value={note}
            onChange={(e) => onNote(e.target.value)} />
          <button className="approve" disabled={busy} onClick={() => onAct('approve')}>
            Approve → bank <kbd>A</kbd>
          </button>
          <button className="reject" disabled={busy} onClick={() => onAct('reject')}>
            Reject <kbd>R</kbd>
          </button>
        </div>
      </div>

      <div className="meta">
        <span className="tag mono">{item.id}</span>
        <span className="tag ps8">{item.strategy_label || item.variation_strategy}</span>
        {item.solution_method && <span className="tag ps8">method: {item.solution_method}</span>}
        <span className="tag">{item.difficulty}</span>
        <span className="tag">{areaLabel(taxonomy, areaOf(item))}</span>
      </div>

      <AttemptTimeline history={item.regeneration_history} finalDecision="REVIEW" attempts={item.attempts ?? 1} />
      <div className="question">{item.question}</div>
      <details>
        <summary>Answer key</summary>
        <pre className="answer mono" style={{ whiteSpace: 'pre-wrap' }}>{item.answer_key || 'missing'}</pre>
      </details>

      <div className="reject-box REVIEW">
        <b>Why it needs a human</b>
        <div className="reason-chips"><ReasonChips keys={reviewCategories(item)} /></div>
        <ul className="reasons">{reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
      </div>

      {av ? (
        <div className="gate-pair verify-pair">
          <VerificationPanel engine="prem" tag="PREMISE" title="Question premise" view={premiseView(av)} testId="review-premise" />
          <VerificationPanel engine="ans" tag="ANSWER" title="Answer verification" view={answerView(av)} testId="review-answer" />
        </div>
      ) : (
        <p className="legacy-note">Not answer-verified (legacy): queued before answer checks existed.</p>
      )}

      {typeof item.reliability_score === 'number' ? (
        <div className="gates" style={{ marginTop: 12 }}>
          <div className="gate ps2">
            <ScoreBar label="PS2 reliability score" value={item.reliability_score} />
            <ScoreBar label="Hallucination probability" value={item.hallucination_probability} invert />
            <div className="verdict-line">PS2 verdict: <span className={`verdict ${item.verdict}`}>{item.verdict?.replace(/_/g, ' ')}</span></div>
          </div>
        </div>
      ) : (
        <div style={{ fontSize: 13, color: 'var(--muted)', marginTop: 12 }}>
          No PS2 score — PS8 structural validation failed on the final attempt.
        </div>
      )}

      {item.flagged_spans?.length > 0 && (
        <section className="spans-panel" aria-label="Flagged spans">
          <h4>{item.flagged_spans.length} flagged span(s) — why PS2 raised them</h4>
          <FlaggedSpans spans={item.flagged_spans} />
        </section>
      )}
      {item.evidence?.length > 0 && (
        <details><summary>Evidence ({item.evidence.length} claim checks)</summary><EvidenceTable evidence={item.evidence} /></details>
      )}
      {item.regeneration_history?.length > 0 && (
        <details>
          <summary>Rejected attempts in full ({item.regeneration_history.length})</summary>
          <RegenerationDetail history={item.regeneration_history} />
        </details>
      )}
    </article>
  );
}

export default function ReviewPage() {
  const { taxonomy, refreshHealth } = useAppData();
  const toast = useToast();
  const [tf, setTf] = useState({ area: '', difficulty: '' });
  const [reason, setReason] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [selected, setSelected] = useState(null);
  const listRef = useRef(null);

  const load = useCallback(() => {
    setError(null);
    return api.reviewQueue().then(setData).catch((e) => setError(e.message));
  }, []);
  useEffect(() => { load(); }, [load]);

  // Newest first, each with its reason categories worked out once.
  const items = useMemo(
    () => [...(data?.items || [])].reverse().map((it) => ({ ...it, _cats: reviewCategories(it) })),
    [data],
  );
  const inScope = useMemo(() => items.filter((it) => matchesFilters(it, tf)), [items, tf]);
  const rows = useMemo(() => (reason ? inScope.filter((it) => it._cats.includes(reason)) : inScope), [inScope, reason]);
  const counts = useMemo(() => {
    const c = {};
    for (const it of inScope) for (const k of it._cats) c[k] = (c[k] || 0) + 1;
    return c;
  }, [inScope]);

  const index = Math.max(0, rows.findIndex((it) => it.id === selected));
  const current = rows[index] || null;

  const move = useCallback((step) => {
    if (!rows.length) return;
    const next = rows[Math.min(rows.length - 1, Math.max(0, index + step))];
    setSelected(next.id);
    listRef.current?.querySelector(`[data-id="${next.id}"]`)?.scrollIntoView?.({ block: 'nearest' });
  }, [rows, index]);

  const act = useCallback(async (action) => {
    if (!current || busy) return;
    const item = current;
    // After a decision, land on the item that took this one's place.
    const following = rows[index + 1] || rows[index - 1] || null;
    setBusy(true);
    setMessage(null);
    try {
      await (action === 'approve' ? api.approveReview : api.rejectReview)(item.id, notes[item.id]);
      setMessage(action === 'approve'
        ? `Approved — "${item.question.slice(0, 70)}…" moved to the Question Bank.`
        : `Rejected — "${item.question.slice(0, 70)}…" removed from the queue.`);
      toast(action === 'approve' ? 'Approved — moved to the Question Bank' : 'Rejected — removed from the queue', action === 'approve' ? 'success' : 'warn');
      setSelected(following?.id ?? null);
      await load();
      refreshHealth();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }, [current, busy, rows, index, notes, toast, load, refreshHealth]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey || typing(e.target)) return;
      const k = e.key.toLowerCase();
      if (k === 'j' || e.key === 'ArrowDown') { e.preventDefault(); move(1); }
      else if (k === 'k' || e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
      else if (k === 'a') { e.preventDefault(); act('approve'); }
      else if (k === 'r') { e.preventDefault(); act('reject'); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [move, act]);

  const present = REVIEW_CATEGORIES.filter((c) => counts[c.key]);

  return (
    <>
    <PageHeader eyebrow="Human in the loop" title="Review Queue"
      description="Candidates the system could not confirm either way are routed to a human instead of being discarded. Approve moves a question into the bank; reject records the decision.">
      <button className="btn ghost" onClick={load}>Refresh</button>
    </PageHeader>
    <div className="panel" data-testid="review">
      <div className="toolbar">
        <h2>Waiting for a decision <span className="status-pill">{data?.count ?? 0}</span></h2>
        <span className="kbd-hint" aria-hidden="true"><kbd>J</kbd><kbd>K</kbd> move · <kbd>A</kbd> approve · <kbd>R</kbd> reject</span>
      </div>

      <div className="filters filters-2">
        <TaxonomyFilters idPrefix="rev" value={tf} onChange={setTf} />
      </div>

      {items.length > 0 && (
        <div className="reason-filter" role="group" aria-label="Filter by reason">
          <button className={`chip ${reason === '' ? 'active' : ''}`} aria-pressed={reason === ''} onClick={() => setReason('')}>
            All reasons <span className="chip-count">{inScope.length}</span>
          </button>
          {present.map((c) => (
            <button key={c.key} className={`chip ${reason === c.key ? 'active' : ''}`} aria-pressed={reason === c.key}
              title={c.hint} onClick={() => setReason(reason === c.key ? '' : c.key)}>
              {c.label} <span className="chip-count">{counts[c.key]}</span>
            </button>
          ))}
        </div>
      )}

      {message && <div className="notice ok" role="status">{message}</div>}
      {error && <div className="error">{error}</div>}

      {!items.length ? (
        <div className="empty">Review queue is empty.</div>
      ) : !rows.length ? (
        <div className="empty">No items match these filters.</div>
      ) : (
        <div className="inspect">
          <ul className="inspect-list" aria-label="Items waiting for review" ref={listRef}>
            {rows.map((it) => (
              <li key={it.id}>
                <button className={`inspect-row ${current?.id === it.id ? 'active' : ''}`} data-id={it.id}
                  data-testid="review-item" aria-current={current?.id === it.id ? 'true' : undefined}
                  onClick={() => setSelected(it.id)}>
                  <span className="reason-chips"><ReasonChips keys={it._cats.slice(0, 2)} /></span>
                  <span className="inspect-q">{it.question}</span>
                  <span className="inspect-meta">
                    {areaLabel(taxonomy, areaOf(it))} · {difficultyOf(it) || it.difficulty || '—'}
                    {typeof it.reliability_score === 'number' ? ` · PS2 ${it.reliability_score.toFixed(2)}` : ' · PS8 failed'}
                    {(it.attempts ?? 1) > 1 ? ` · ${it.attempts} attempts` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {current && (
            <Detail item={current} taxonomy={taxonomy} note={notes[current.id] || ''} busy={busy}
              onNote={(v) => setNotes({ ...notes, [current.id]: v })} onAct={act}
              position={`${index + 1} of ${rows.length}`} />
          )}
        </div>
      )}
    </div>
    </>
  );
}
