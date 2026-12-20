import { useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api.js';
import { EvidenceTable } from '../components/CandidateCard.jsx';
import FlaggedSpans from '../components/FlaggedSpans.jsx';
import HighlightedText from '../components/HighlightedText.jsx';
import Icon from '../components/Icon.jsx';
import PageHeader, { StateBlock } from '../components/PageHeader.jsx';
import { Disclosure, Tip, VerdictHero } from '../components/UI.jsx';
import TaxonomyFilters from '../components/TaxonomyFilters.jsx';
import { areaLabel, areaOf, difficultyOf, matchesFilters, useAppData } from '../state/AppData.jsx';

/**
 * PS2 Verifier - an inspection view of results that were ALREADY verified
 * automatically by the pipeline (active job results + stored validation reports).
 * Nothing here re-runs verification; it shows what PS2 concluded and why.
 * The free-text verifier is kept below for ad-hoc checks.
 */

const fmt = (v, d = 3) => (typeof v === 'number' ? v.toFixed(d) : '—');

function useVerifiedItems(job) {
  const [reports, setReports] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => {
    setLoading(true);
    api.validationReports()
      .then((d) => { setReports(d.reports || []); setError(null); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);
  useEffect(load, [load]);
  // Refresh when a job finishes, so its persisted reports appear.
  useEffect(() => { if (job?.status === 'completed' || job?.status === 'cancelled') load(); }, [job?.status, load]);

  const items = useMemo(() => {
    const out = [];
    const seen = new Set();
    (job?.results || []).forEach((r, i) => {
      seen.add(r.candidate.id);
      out.push({
        key: `job-${r.candidate.id}`, source: job.demo ? 'DEMO job' : 'current job',
        question: r.candidate.question, answer: r.candidate.answer_key, decision: r.decision,
        subject_area: r.subject_area, domain: r.candidate.domain, difficulty: r.candidate.difficulty,
        strategy: r.candidate.variation_strategy, method: r.candidate.solution_method,
        rv: r.reliability_verification, sv: r.structural_validation, attempts: r.attempts, index: i + 1,
        candidate_id: r.candidate.id, job_id: job.job_id, created_at: null,
      });
    });
    [...reports].reverse().forEach((r) => {
      if (seen.has(r.candidate_id)) return;
      out.push({
        key: `rep-${r.candidate_id}-${r.created_at}`, source: 'stored report',
        question: r.question, answer: null, decision: r.decision,
        subject_area: r.subject_area, domain: r.domain, difficulty: r.difficulty,
        strategy: r.variation_strategy, method: r.solution_method,
        rv: r.reliability_verification, sv: r.structural_validation, attempts: r.attempts,
        created_at: r.created_at, candidate_id: r.candidate_id, job_id: r.job_id || null,
      });
    });
    return out;
  }, [job, reports]);
  return { items, error, loading, reload: load };
}

function Findings({ rv }) {
  const spans = rv.flagged_spans || [];
  const contradictions = rv.contradictions || [];
  return (
    <section className="findings" aria-label="Machine findings">
      <h3 className="section-label"><Icon name="cpu" size={15} />Machine findings</h3>
      {!spans.length && !contradictions.length ? (
        <div className="finding-clean"><Icon name="check-circle" size={16} />No claim was flagged.</div>
      ) : (
        <>
          {spans.length > 0 && <FlaggedSpans spans={spans} />}
          {contradictions.map((c, i) => (
            <div className="flag" key={`c${i}`}><div className="sev">{c.type}</div><div className="txt">"{c.claim_a}"</div><div className="txt">vs "{c.claim_b}"</div><div className="why">{c.reason}</div></div>
          ))}
        </>
      )}
      {rv.reasons?.length > 0 && (
        <ul className="reasons compact">{rv.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
      )}
    </section>
  );
}

function SupportingEvidence({ rv, evidenceTable }) {
  const claimTypes = (rv.claims || []).reduce((a, c) => ({ ...a, [c.claim_type]: (a[c.claim_type] || 0) + 1 }), {});
  return (
    <section className="supporting" aria-label="Supporting evidence">
      <h3 className="section-label"><Icon name="layers" size={15} />Supporting evidence</h3>
      <Disclosure title="Claims" count={rv.claims?.length ?? 0} icon="list">
        <div className="chips-row" style={{ marginBottom: 10 }}>
          {Object.entries(claimTypes).map(([k, v]) => <span className="chip-static" key={k}>{v} {k}</span>)}
        </div>
        <div className="table-wrap"><table>
          <thead><tr><th>Claim</th><th>Type</th></tr></thead>
          <tbody>{(rv.claims || []).map((c, i) => <tr key={i}><td>{c.text}</td><td>{c.claim_type}</td></tr>)}</tbody>
        </table></div>
      </Disclosure>
      {rv.evidence?.length > 0 && (
        <Disclosure title="Reference evidence" count={rv.evidence.length} icon="search">{evidenceTable}</Disclosure>
      )}
      {rv.recommendations?.length > 0 && (
        <Disclosure title="Recommendations" count={rv.recommendations.length} icon="check">
          <ul className="reasons compact">{rv.recommendations.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </Disclosure>
      )}
      <Disclosure title="Signals" count={Object.keys(rv.signals || {}).length} icon="reports">
        {Object.entries(rv.signals || {}).map(([k, v]) => (
          <div className="check" key={k}><span className="name">{k.replace(/_/g, ' ')}</span><span className="num">{typeof v === 'number' ? v.toFixed(3) : String(v)}</span></div>
        ))}
      </Disclosure>
    </section>
  );
}

function Detail({ item, taxonomy }) {
  const rv = item.rv;
  if (!rv) {
    return <div className="empty">No PS2 result is stored for this candidate (recorded before PS2 ran on every candidate).</div>;
  }
  return (
    <div className="inspect-detail" data-testid="ps2-detail">
      <div className="detail-meta">
        <span className={`badge lg ${item.decision}`}>{item.decision}</span>
        <span className="mono strong">#{item.candidate_id}</span>
        <span className="dot-sep" aria-hidden="true" />
        <span className="mono" title="generation job">{item.job_id || 'no job id'}</span>
        <span className="dot-sep" aria-hidden="true" />
        <span>{item.created_at ? new Date(item.created_at).toLocaleString() : 'this session'}</span>
      </div>
      <div className="chips-row">
        <span className="chip-static">{areaLabel(taxonomy, areaOf(item))}</span>
        {item.difficulty && <span className={`difficulty ${item.difficulty}`}>{item.difficulty}</span>}
        {item.strategy && <span className="chip-static">{item.strategy}</span>}
        {item.method && <span className="chip-static">method: {item.method}</span>}
      </div>
      <VerdictHero rv={rv} extra={
        <div><dt>PS8 gate</dt><dd>{item.sv ? (item.sv.passed ? 'passed' : 'failed') : '—'}</dd></div>
      } />
      <div className="question">
        <HighlightedText text={item.question} spans={rv.flagged_spans || []} />
      </div>
      <Findings rv={rv} />
      <SupportingEvidence rv={rv} evidenceTable={<EvidenceTable evidence={rv.evidence} />} />
    </div>
  );
}

function Inspector() {
  const { job, jobRunning, taxonomy } = useAppData();
  const { items, error, loading, reload } = useVerifiedItems(job);
  const [filters, setFilters] = useState({ area: '', difficulty: '' });
  const [decision, setDecision] = useState('');
  const [verdict, setVerdict] = useState('');
  const [selected, setSelected] = useState(null);

  const rows = items.filter((it) => matchesFilters(it, filters)
    && (!decision || it.decision === decision)
    && (!verdict || it.rv?.verdict === verdict));
  const current = rows.find((r) => r.key === selected) || rows[0] || null;

  return (
    <div className="panel" data-testid="ps2-inspector">
      <div className="toolbar">
        <h2>PS2-checked candidates <span className="status-pill">{rows.length} of {items.length}</span></h2>
        <div className="actions"><button className="btn ghost sm" onClick={reload} disabled={loading}><Icon name="refresh" size={14} />Refresh</button></div>
      </div>
      {jobRunning && (
        <div className="notice ok" role="status" data-testid="ps2-live">
          <span className="pulse" aria-hidden="true" /><b>Verifying now</b> · job <span className="mono">{job.job_id}</span> ·
          {job.current?.variation ? ` variation ${job.current.variation} of ${job.requested_count}` : ' first candidate'}
          {' '}· {job.current_stage.replace(/_/g, ' ')} · {job.generated_count} checked
        </div>
      )}
      <div className="filters">
        <TaxonomyFilters idPrefix="insp" value={filters} onChange={setFilters} />
        <div>
          <label htmlFor="insp-decision">Decision</label>
          <select id="insp-decision" value={decision} onChange={(e) => setDecision(e.target.value)}>
            <option value="">All decisions</option><option>PASS</option><option>REVIEW</option><option>REJECT</option>
          </select>
        </div>
        <div>
          <label htmlFor="insp-verdict">PS2 verdict</label>
          <select id="insp-verdict" value={verdict} onChange={(e) => setVerdict(e.target.value)}>
            <option value="">All verdicts</option>
            {['trustworthy', 'partially_reliable', 'unverifiable', 'misleading', 'fabricated'].map((v) => <option key={v} value={v}>{v.replace(/_/g, ' ')}</option>)}
          </select>
        </div>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {loading && !items.length ? (
        <div className="empty" aria-busy="true" data-testid="ps2-loading">Loading PS2-checked candidates…</div>
      ) : !rows.length ? (
        <StateBlock title="No PS2-checked candidates match">Change the filters, or run a job on Generate — every candidate appears here.</StateBlock>
      ) : (
        <div className="inspect">
          <ul className="inspect-list" aria-label="PS2-checked candidates">
            {rows.map((it) => (
              <li key={it.key}>
                <button className={`inspect-row ${current?.key === it.key ? 'active' : ''}`} onClick={() => setSelected(it.key)}>
                  <span className={`badge ${it.decision}`}>{it.decision}</span>
                  <span className="inspect-q">{it.question}</span>
                  <span className="inspect-meta">
                    {it.rv?.verdict && <span className={`vdot v-${it.rv.verdict}`} aria-hidden="true" />}
                    {it.rv?.verdict ? it.rv.verdict.replace(/_/g, ' ') : 'no PS2 result'} · {fmt(it.rv?.reliability_score, 2)} · {areaLabel(taxonomy, areaOf(it))} · {difficultyOf(it) || '—'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {current && <Detail item={current} taxonomy={taxonomy} />}
        </div>
      )}
    </div>
  );
}

function CustomVerify() {
  const [text, setText] = useState(
    'Reversing a singly linked list iteratively runs in O(log n) time. According to ' +
      'the 2019 Stanford Algorithms Report, it is 47.3% faster than recursion. ' +
      'Recursive reversal always uses O(1) space.'
  );
  const [context, setContext] = useState('');
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [fixtures, setFixtures] = useState([]);

  useEffect(() => {
    api.demoFixtures().then((d) => setFixtures(d.cases || [])).catch(() => {});
  }, []);

  async function run() {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(
        await api.verify({
          response_text: text,
          source_context: context.trim() ? context.split('\n').filter(Boolean) : [],
        })
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="verify-grid">
      <section className="panel verify-input" aria-labelledby="cv-title">
        <div className="panel-head">
          <h2 id="cv-title"><Icon name="verify" />Check any text</h2>
          <Tip label="About this check">Runs the standalone POST /api/v1/verify contract. Uses only the local MiniLM and NLI models and the reference corpus.</Tip>
        </div>
        <label htmlFor="rt">Response text</label>
        <textarea id="rt" value={text} onChange={(e) => setText(e.target.value)} style={{ minHeight: 140 }} />
        <details className="inline-fold" open={!!context}>
          <summary>Trusted sources (optional)</summary>
          <label htmlFor="ctx" className="sr-only">Optional source context (one trusted statement per line)</label>
          <textarea id="ctx" value={context} onChange={(e) => setContext(e.target.value)} placeholder="One trusted statement per line" />
        </details>
        <div className="verify-actions">
          <button className="primary" onClick={run} disabled={busy || !text.trim()}>
            {busy ? <><span className="spinner" /> Analysing…</> : 'Verify'}
          </button>
          <span className="hint">{text.trim() ? `${text.trim().split(/\s+/).length} words` : ''}</span>
        </div>
        {fixtures.length > 0 && (
          <div className="examples">
            <span className="examples-label">Try an example</span>
            <div className="chips-row">
              {fixtures.map((f) => (
                <button key={f.id} className="chip" title={f.expect}
                  onClick={() => { setText(f.response_text); setResult(null); setError(null); }}>
                  {f.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      <section className="verify-result" aria-live="polite">
        {error && <div className="error" role="alert">{error}</div>}
        {!result && !error && (
          busy ? <div className="panel"><div className="analysing"><span className="spinner" />Checking claims against the reference corpus…</div></div>
            : <StateBlock title="No result yet">Paste a response or pick an example, then verify.</StateBlock>
        )}
        {result && (
          <div className="panel result-panel">
            <h2 className="sr-only">Verdict: {result.verdict.replace(/_/g, ' ')}</h2>
            <VerdictHero rv={result} />
            <div className="result-meta">
              <span><Icon name="clock" size={14} />{Math.round(result.analysis_time_ms)} ms</span>
              <span className={result.within_latency_budget ? 'ok' : 'bad'}>{result.within_latency_budget ? 'Within 10 s budget' : 'Over 10 s budget'}</span>
              <span>{result.embedding_backend?.toLowerCase().includes('minilm') ? 'MiniLM' : result.embedding_backend}</span>
            </div>
            <Findings rv={result} />
            <section className="supporting" aria-label="Supporting evidence">
              <h3 className="section-label"><Icon name="layers" size={15} />Supporting evidence</h3>
              {result.recommendations?.length > 0 && (
                <Disclosure title="Recommendations" count={result.recommendations.length} icon="check" defaultOpen>
                  <ul className="reasons compact">{result.recommendations.map((r, i) => <li key={i}>{r}</li>)}</ul>
                </Disclosure>
              )}
              <Disclosure title="Evidence trail" count={result.evidence?.length ?? 0} icon="search">
                <div className="table-wrap"><table>
                  <thead><tr><th>Claim</th><th>Status</th><th>Sim.</th><th>Keyword</th><th>Source</th></tr></thead>
                  <tbody>
                    {(result.evidence || []).map((e, i) => (
                      <tr key={i}>
                        <td>{e.claim}</td><td>{e.status.replace(/_/g, ' ')}</td>
                        <td className="mono">{e.similarity?.toFixed(2)}</td><td className="mono">{e.keyword_grounding?.toFixed(2)}</td>
                        <td>{e.source_title || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              </Disclosure>
              <Disclosure title="Signals" count={Object.keys(result.signals || {}).length} icon="reports">
                {Object.entries(result.signals || {}).map(([k, v]) => (
                  <div className="check" key={k}><span className="name">{k.replace(/_/g, ' ')}</span><span className="num">{typeof v === 'number' ? v.toFixed(3) : String(v)}</span></div>
                ))}
              </Disclosure>
            </section>
          </div>
        )}
      </section>
    </div>
  );
}

export default function VerifierPage() {
  const [tab, setTab] = useState('pipeline');
  return (
    <>
      <PageHeader eyebrow="PS2 · Hallucination detection" title="Verifier"
        description="See how each candidate was verified, or check any text.">
        <div className="segmented" role="group" aria-label="Verifier view">
          <button className={tab === 'pipeline' ? 'active' : ''} aria-pressed={tab === 'pipeline'} onClick={() => setTab('pipeline')}>Pipeline results</button>
          <button className={tab === 'custom' ? 'active' : ''} aria-pressed={tab === 'custom'} onClick={() => setTab('custom')}>Verify custom text</button>
        </div>
      </PageHeader>
      <div className="tab-panel" key={tab}>
        {tab === 'pipeline' ? <Inspector /> : <CustomVerify />}
      </div>
    </>
  );
}
