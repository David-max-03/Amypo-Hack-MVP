import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { AttemptTimeline, EvidenceTable, RegenerationDetail } from '../components/CandidateCard.jsx';
import FlaggedSpans from '../components/FlaggedSpans.jsx';
import Icon from '../components/Icon.jsx';
import { animateOut } from '../components/Motion.jsx';
import { Dialog, Difficulty, Disclosure, Meta } from '../components/UI.jsx';
import PageHeader, { Skeleton } from '../components/PageHeader.jsx';
import ScoreBar from '../components/ScoreBar.jsx';
import { useToast } from '../components/Toast.jsx';
import TaxonomyFilters from '../components/TaxonomyFilters.jsx';
import { VerificationPanel } from '../components/ValidationReport.jsx';
import { answerView } from '../verification.js';
import { areaLabel, areaOf, matchesFilters, useAppData } from '../state/AppData.jsx';

export default function ReviewPage() {
  const { taxonomy, refreshHealth } = useAppData();
  const toast = useToast();
  const [tf, setTf] = useState({ area: '', difficulty: '' });
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(null);
  const [message, setMessage] = useState(null);
  const [confirm, setConfirm] = useState(null);   // item whose rejection awaits confirmation in the dialog
  const cards = useRef({});

  const load = useCallback(() => {
    setError(null);
    setLoading(true);
    api.reviewQueue().then(setData).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, []);
  useEffect(load, [load]);

  async function act(item, action) {
    setBusy(item.id);
    setMessage(null);
    try {
      await (action === 'approve' ? api.approveReview : api.rejectReview)(item.id, notes[item.id]);
      await animateOut(cards.current[item.id]);
      setMessage(action === 'approve'
        ? `Approved — "${item.question.slice(0, 70)}…" moved to the Question Bank.`
        : `Rejected — "${item.question.slice(0, 70)}…" removed from the queue.`);
      toast(action === 'approve' ? 'Approved — moved to the Question Bank' : 'Rejected — removed from the queue', action === 'approve' ? 'success' : 'warn');
      load();
      refreshHealth();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  const shown = [...(data?.items || [])].reverse().filter((it) => matchesFilters(it, tf));

  return (
    <>
    <PageHeader eyebrow="Human in the loop" title="Review Queue"
      description="Decide what the system could not confirm. Approve adds it to the bank; reject records why.">
      <button className="btn ghost" onClick={load} disabled={loading}><Icon name="refresh" size={16} />Refresh</button>
    </PageHeader>
    <div className="panel" data-testid="review">
      <div className="toolbar">
        <h2>Waiting for a decision <span className="status-pill">{data?.count ?? 0}</span></h2>
      </div>

      <div className="filters filters-2">
        <TaxonomyFilters idPrefix="rev" value={tf} onChange={setTf} />
      </div>

      {message && <div className="notice ok" role="status">{message}</div>}
      {error && <div className="error" role="alert">{error}</div>}

      {loading && !data ? (
        <div aria-busy="true" data-testid="review-loading"><Skeleton lines={3} /></div>
      ) : !data ? null : !data.items?.length ? (   /* load failed: the error above says why */
        <div className="empty state-ok"><Icon name="check-circle" size={20} /><span>Review queue is empty.</span></div>
      ) : !shown.length ? (
        <div className="empty">No review items match these filters ({data.items.length} waiting in total).</div>
      ) : (
        shown.map((item) => {
          const ans = answerView(item.answer_validation);
          const reasons = [...(item.review_reasons || []), ...(item.structural_reasons || [])];
          const hasPs2 = typeof item.reliability_score === 'number';
          return (
          <article className="review-card" key={item.id} data-testid="review-item" ref={(el) => { cards.current[item.id] = el; }}>
            <header className="review-head">
              <Meta className="review-id" items={[areaLabel(taxonomy, areaOf(item)), <Difficulty value={item.difficulty} />,
                item.strategy_label || item.variation_strategy, item.solution_method && `${item.solution_method} method`,
                (item.attempts ?? 1) > 1 ? `${item.attempts} attempts` : 'first attempt']} />
              <div className="review-status" aria-label="Verification status">
                <span className={`vstatus ${ans.tone}`} title={ans.summary}>Answer: {ans.label}</span>
                {hasPs2 && <span className={`verdict ${item.verdict}`}>{item.verdict?.replace(/_/g, ' ')}</span>}
              </div>
            </header>

            <AttemptTimeline history={item.regeneration_history} finalDecision="REVIEW" attempts={item.attempts ?? 1} />
            <div className="question">{item.question}</div>
            <details className="inline-fold">
              <summary>Answer key</summary>
              <pre className="answer mono" style={{ whiteSpace: 'pre-wrap' }}>{item.answer_key || 'missing'}</pre>
            </details>

            <div className="review-body">
              <section className="review-machine" aria-label="Machine decision">
                <h3 className="section-label"><Icon name="cpu" size={15} />Machine decision <span className="badge REVIEW">REVIEW</span></h3>
                <ul className="reasons compact">{reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
                {hasPs2 ? (
                  <div className="mini-scores">
                    <ScoreBar label="PS2 reliability score" value={item.reliability_score} />
                    <ScoreBar label="Hallucination probability" value={item.hallucination_probability} invert />
                  </div>
                ) : <p className="muted small">No PS2 score — PS8 structural validation failed on the final attempt.</p>}
                <VerificationPanel engine="ans" tag="ANSWER" title="Answer verification" testId="review-answer"
                  view={ans} />
                {item.flagged_spans?.length > 0 && (
                  <Disclosure title="Flagged spans" count={item.flagged_spans.length} icon="alert"><FlaggedSpans spans={item.flagged_spans} /></Disclosure>
                )}
                {item.evidence?.length > 0 && (
                  <Disclosure title="Evidence" count={item.evidence.length} icon="search"><EvidenceTable evidence={item.evidence} /></Disclosure>
                )}
                {item.regeneration_history?.length > 0 && (
                  <Disclosure title="Rejected attempts in full" count={item.regeneration_history.length} icon="history">
                    <RegenerationDetail history={item.regeneration_history} />
                  </Disclosure>
                )}
              </section>

              <section className="review-human" aria-label="Your decision">
                <h3 className="section-label"><Icon name="user" size={15} />Your decision</h3>
                <label htmlFor={`note-${item.id}`} className="sr-only">Reviewer note</label>
                <textarea id={`note-${item.id}`} placeholder="Note (optional) — recorded with your decision" aria-label="Reviewer note"
                  value={notes[item.id] || ''} onChange={(e) => setNotes({ ...notes, [item.id]: e.target.value })} />
                <div className="decide">
                  <button className="btn primary approve" disabled={busy === item.id} onClick={() => act(item, 'approve')}>
                    <Icon name="check" size={15} />Approve → bank
                  </button>
                  <button className="btn ghost reject" disabled={busy === item.id} onClick={() => setConfirm(item)}>Reject</button>
                </div>
                <p className="muted small">Approving keeps the machine decision and answer status on record.</p>
              </section>
            </div>
          </article>
          );
        })
      )}
    </div>
    <Dialog open={!!confirm} title="Reject this question?" tone="danger" onClose={() => setConfirm(null)}
      actions={<>
        <button className="btn ghost" onClick={() => setConfirm(null)}>Cancel</button>
        <button className="btn danger" disabled={busy === confirm?.id} onClick={() => { const it = confirm; setConfirm(null); act(it, 'reject'); }}>Reject question</button>
      </>}>
      <p>It leaves the queue and is recorded as rejected. It will not enter the question bank.</p>
      {confirm && (
        <>
          <p className="dialog-quote">{confirm.question?.slice(0, 180)}{confirm.question?.length > 180 ? '…' : ''}</p>
          <label htmlFor="reject-note">Reason (optional)</label>
          <textarea id="reject-note" value={notes[confirm.id] || ''} onChange={(e) => setNotes({ ...notes, [confirm.id]: e.target.value })}
            placeholder="Why is it rejected?" />
        </>
      )}
    </Dialog>
    </>
  );
}
