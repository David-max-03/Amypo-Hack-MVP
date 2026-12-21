import { useEffect, useState } from 'react';
import { api } from '../api.js';
import Icon from '../components/Icon.jsx';
import { CountUp } from '../components/Motion.jsx';
import { Meta } from '../components/UI.jsx';
import PageHeader, { Skeleton, StateBlock } from '../components/PageHeader.jsx';
import { useAppData } from '../state/AppData.jsx';

const DECISIONS = [
  ['PASS', 'Accepted'],
  ['REVIEW', 'Needs review'],
  ['REJECT', 'Rejected'],
];
const TYPE_LABEL = { mcq: 'MCQ', fill_in_blank: 'Fill-in', coding: 'Coding', descriptive: 'Descriptive' };

function Kpi({ icon, label, value, decimals, suffix, tone = '', hint, onOpen }) {
  const body = (
    <>
      <div className="kpi-label"><Icon name={icon} size={15} />{label}{onOpen && <Icon name="chevron-right" size={14} className="kpi-go" />}</div>
      <div className="kpi-value">{value === undefined ? <Skeleton lines={1} /> : <CountUp value={value} decimals={decimals} suffix={suffix} />}</div>
      {hint && <div className="kpi-hint">{hint}</div>}
    </>
  );
  return onOpen
    ? <button type="button" className={`kpi kpi-link ${tone}`} onClick={onOpen} aria-label={`${label}: open`}>{body}</button>
    : <div className={`kpi ${tone}`}>{body}</div>;
}

/** A stacked bar of real decision counts; segment widths animate in. */
function DecisionBar({ counts }) {
  const total = DECISIONS.reduce((a, [d]) => a + (counts[d] || 0), 0);
  if (!total) return <div className="dbar empty" role="img" aria-label="No decisions yet" />;
  return (
    <div className="dbar" role="img" aria-label={DECISIONS.map(([d, l]) => `${l} ${counts[d] || 0}`).join(', ')}>
      {DECISIONS.map(([d]) => (counts[d] ? <i key={d} className={d} style={{ '--w': `${(counts[d] / total) * 100}%` }} /> : null))}
    </div>
  );
}

function timeAgo(iso) {
  if (!iso) return '';
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export default function OverviewPage({ go }) {
  const { health, job } = useAppData();
  const [stats, setStats] = useState(null);
  const [jobs, setJobs] = useState(null);
  const [assessments, setAssessments] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setError(null);
    api.reportStats().then(setStats).catch((e) => setError(e.message));
    api.jobs(6).then((d) => setJobs(d.jobs || [])).catch(() => setJobs([]));
    api.assessments().then((d) => setAssessments(Array.isArray(d) ? d : [])).catch(() => setAssessments([]));
  }, [job?.status]);

  const counts = Object.fromEntries(DECISIONS.map(([d]) => [d, stats?.decisions?.[d]?.count || 0]));
  const passRate = stats ? (stats.total ? (counts.PASS / stats.total) * 100 : 0) : undefined;
  const storage = health?.storage;

  return (
    <div data-testid="overview">
      <PageHeader title="Overview" description="Generation, verification and review at a glance.">
        <button className="btn ghost" onClick={() => go('verify')}><Icon name="verify" size={16} />Verify text</button>
        <button className="btn primary" onClick={() => go('generate')}><Icon name="generate" size={16} />New generation</button>
      </PageHeader>

      <section className="kpi-row" aria-label="Key figures">
        <Kpi icon="bank" label="Question bank" value={storage?.accepted_questions} hint="accepted questions" onOpen={() => go('bank')} />
        <Kpi icon="review" label="Awaiting review" value={storage?.review_queue} tone={storage?.review_queue ? 'attn' : ''} hint="need a human decision" onOpen={() => go('review')} />
        <Kpi icon="reports" label="Decisions recorded" value={stats ? stats.total : undefined} hint="stored validation reports" onOpen={() => go('reports')} />
        <Kpi icon="check-circle" label="Pass rate" value={passRate} decimals={1} suffix="%" tone="good" hint="accepted without review" />
      </section>

      <div className="ov-grid">
        <section className="panel" aria-labelledby="ov-dec">
          <div className="panel-head"><h2 id="ov-dec"><Icon name="layers" />Verification outcomes</h2>
            <button className="btn ghost sm" onClick={() => go('reports')}>Reports<Icon name="chevron-right" size={14} /></button></div>
          {error ? <StateBlock tone="error" title="Could not load statistics">{error}</StateBlock> : !stats ? <Skeleton lines={3} /> : (
            <>
              <DecisionBar counts={counts} />
              <ul className="legend">
                {DECISIONS.map(([d, label]) => (
                  <li key={d}><span className={`swatch ${d}`} />{label}<b><CountUp value={counts[d]} /></b>
                    <span className="muted mono">{stats.total ? `${((counts[d] / stats.total) * 100).toFixed(0)}%` : '0%'}</span></li>
                ))}
              </ul>
            </>
          )}
        </section>

        <section className="panel" aria-labelledby="ov-sys">
          <div className="panel-head"><h2 id="ov-sys"><Icon name="bolt" />System</h2></div>
          <ul className="sys-list">
            <li><span>Backend</span><b className={health?.status === 'ok' ? 'good' : 'mid'}>{health?.status ?? '…'}</b></li>
            <li><span>Generation model</span><b>{health?.ollama?.model ?? '…'}</b></li>
            <li><span>Model server</span><b className={health?.ollama?.reachable && health?.ollama?.model_available ? 'good' : 'bad'}>{health ? (health.ollama?.reachable ? 'reachable' : 'unreachable') : '…'}</b></li>
            <li><span>Embeddings</span><b className={health?.embeddings?.is_minilm ? 'good' : 'mid'}>{health ? (health.embeddings?.is_minilm ? 'MiniLM' : 'fallback') : '…'}</b></li>
            <li><span>Reference corpus</span><b>{health?.corpus?.entry_count ?? '…'} entries</b></li>
          </ul>
        </section>
      </div>

      <div className="ov-grid">
        <section className="panel" aria-labelledby="ov-runs">
          <div className="panel-head"><h2 id="ov-runs"><Icon name="history" />Recent generation runs</h2>
            <button className="btn ghost sm" onClick={() => go('generate')}>Generate<Icon name="chevron-right" size={14} /></button></div>
          {!jobs ? <Skeleton lines={4} /> : !jobs.length ? (
            <StateBlock title="No runs since the backend started" action={<button className="btn primary sm" onClick={() => go('generate')}>Start a run</button>} />
          ) : (
            <ul className="runs">
              {jobs.map((j, i) => {
                const c = { PASS: j.accepted_count || 0, REVIEW: j.review_count || 0, REJECT: j.rejected_count || 0 };
                return (
                  <li key={j.job_id} style={{ '--i': i }}>
                    <div className="run-top">
                      <span className="run-seed">{j.demo ? 'Demo scenario' : j.seed}</span>
                      <span className={`status-pill ${j.status}`}>{j.status}</span>
                    </div>
                    <DecisionBar counts={c} />
                    <div className="run-meta mono">{c.PASS} pass · {c.REVIEW} review · {c.REJECT} reject · {Math.round(j.elapsed_s || 0)} s</div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="panel" aria-labelledby="ov-asmt">
          <div className="panel-head"><h2 id="ov-asmt"><Icon name="assessment" />Recent assessments</h2>
            <button className="btn ghost sm" onClick={() => go('assessment')}>Assessment<Icon name="chevron-right" size={14} /></button></div>
          {!assessments ? <Skeleton lines={4} /> : !assessments.length ? (
            <StateBlock title="No assessments yet" action={<button className="btn primary sm" onClick={() => go('assessment')}>Build one</button>} />
          ) : (
            <ul className="runs">
              {assessments.slice(0, 5).map((a, i) => (
                <li key={a.assessment_id || i} style={{ '--i': i }}>
                  <div className="run-top">
                    <span className="run-seed">{a.topic || 'Assessment'}</span>
                    <span className="run-meta mono">{timeAgo(a.created_at)}</span>
                  </div>
                  <Meta items={[`${a.total ?? 0} questions`, ...Object.entries(a.by_type || {}).filter(([, n]) => n).map(([t, n]) => `${n} ${TYPE_LABEL[t] || t}`)]} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
