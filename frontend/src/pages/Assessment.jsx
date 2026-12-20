import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import Icon from '../components/Icon.jsx';
import PageHeader, { Skeleton, StateBlock } from '../components/PageHeader.jsx';
import { AreaSelect } from '../components/TaxonomyFilters.jsx';
import { useToast } from '../components/Toast.jsx';
import { areaLabel, useAppData } from '../state/AppData.jsx';

/**
 * PS8 assessments: the user specifies a topic, subtopics, a difficulty mix, a total
 * and question types; the backend generates a tagged question set with an answer key
 * per question (POST /assessments/jobs, then GET /assessments/jobs/{id} until done).
 *
 * The job runs on the server. Its id is remembered, so leaving this page or reloading
 * resumes watching it. Every answer-check label comes from the backend's
 * `answer_check.status`; a missing or unknown status is shown as "Not checked",
 * never as verified.
 */

export const MAX_QUESTIONS = 60;
export const QUESTION_TYPES = [
  ['mcq', 'MCQ'],
  ['fill_in_blank', 'Fill in the blank'],
  ['coding', 'Coding'],
  ['descriptive', 'Descriptive'],
];
const TYPE_LABEL = Object.fromEntries(QUESTION_TYPES);
const LEVELS = [['easy', 'Easy'], ['medium', 'Medium'], ['hard', 'Hard']];
const TERMINAL = new Set(['completed', 'failed', 'cancelled']);
const JOB_KEY = 'amypo.assessmentJobId';

const DEFAULT_FORM = {
  topic: '',
  subtopics: '',
  domain: '',
  total: '10',
  mix: { easy: '30', medium: '50', hard: '20' },
  types: ['mcq', 'fill_in_blank'],
  verify: true,
};

/* ---------------- form logic (exported for tests) ---------------- */

/** Comma-separated subtopics -> trimmed, de-duplicated list (first spelling wins). */
export function parseSubtopics(text) {
  const seen = new Set();
  const out = [];
  String(text || '').split(',').forEach((raw) => {
    const s = raw.trim().replace(/\s+/g, ' ');
    if (s && !seen.has(s.toLowerCase())) { seen.add(s.toLowerCase()); out.push(s); }
  });
  return out;
}

const isWhole = (v) => /^\d+$/.test(String(v ?? '').trim());
export const mixSum = (mix) => LEVELS.reduce((sum, [k]) => sum + (isWhole(mix[k]) ? Number(mix[k]) : 0), 0);

/** Field -> message for everything the backend contract would reject. Empty = valid. */
export function validateAssessment(form, taxonomy) {
  const errors = {};
  const topic = form.topic.trim();
  if (!topic) errors.topic = 'Enter the topic the assessment covers.';
  else if (topic.length > 200) errors.topic = 'Keep the topic under 200 characters.';

  if (!form.domain) errors.domain = 'Choose a subject area.';
  else if (taxonomy && !taxonomy.subject_areas?.some((a) => a.id === form.domain)) errors.domain = 'Unknown subject area.';

  const total = Number(form.total);
  if (!isWhole(form.total) || total < 1 || total > MAX_QUESTIONS) {
    errors.total = `Enter a whole number of questions from 1 to ${MAX_QUESTIONS}.`;
  }

  const bad = LEVELS.filter(([k]) => !isWhole(form.mix[k]) || Number(form.mix[k]) > 100);
  if (bad.length) {
    errors.mix = `Each percentage must be a whole number from 0 to 100 (check ${bad.map(([, l]) => l).join(', ')}).`;
  } else {
    const sum = mixSum(form.mix);
    if (sum !== 100) errors.mix = `The percentages add up to ${sum}%. They must add up to exactly 100%.`;
  }

  if (!form.types.length) errors.types = 'Pick at least one question type.';
  return errors;
}

/** The POST /assessments/jobs body, exactly as the contract names it. */
export function buildAssessmentRequest(form) {
  return {
    topic: form.topic.trim(),
    subtopics: parseSubtopics(form.subtopics),
    domain: form.domain,
    total_questions: Number(form.total),
    difficulty_distribution: {
      easy: Number(form.mix.easy), medium: Number(form.mix.medium), hard: Number(form.mix.hard),
    },
    question_types: QUESTION_TYPES.map(([k]) => k).filter((k) => form.types.includes(k)),
    verify_answer_keys: !!form.verify,
  };
}

/* ---------------- display helpers ---------------- */

const CHECK = {
  verified: { label: 'Verified', tone: 'pass', icon: 'check-circle' },
  failed: { label: 'Failed', tone: 'reject', icon: 'x-circle' },
  unverifiable: { label: 'Unverifiable', tone: 'review', icon: 'alert' },
  not_checked: { label: 'Not checked', tone: 'neutral', icon: 'minus' },
};

/** Label and tone for a question's answer check. Unknown or missing -> "Not checked". */
export function answerCheckView(check) {
  const status = check?.status;
  return CHECK[status] ? { ...CHECK[status], status } : { ...CHECK.not_checked, status: 'not_checked' };
}

/** Index of the option the answer key names: by text, by "B) text", or by its letter. -1 if none. */
export function correctOptionIndex(options, answerKey) {
  if (!Array.isArray(options) || !options.length || answerKey == null) return -1;
  const key = String(answerKey).trim();
  const strip = (s) => String(s).trim().replace(/^\(?[A-Za-z][).:]\s+/, '').trim().toLowerCase();
  let i = options.findIndex((o) => String(o).trim().toLowerCase() === key.toLowerCase());
  if (i >= 0) return i;
  i = options.findIndex((o) => strip(o) === strip(key));
  if (i >= 0) return i;
  const letter = key.match(/^(?:option\s+)?\(?([A-Za-z])\)?(?:[.:]|$)/i);
  if (letter) {
    const idx = letter[1].toUpperCase().charCodeAt(0) - 65;
    if (idx >= 0 && idx < options.length) return idx;
  }
  return -1;
}

const sentence = (s) => {
  const t = String(s || '').replace(/_/g, ' ').trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : '';
};
const text = (v) => (v == null ? '' : typeof v === 'string' ? v : JSON.stringify(v, null, 2));
const when = (iso) => {
  const t = Date.parse(iso);
  return Number.isNaN(t) ? '—' : new Date(t).toLocaleString();
};
/** {easy: 3, medium: 5} -> "3 Easy · 5 Medium" in a fixed order, unknown keys last. */
function countsLine(counts, labels) {
  if (!counts || typeof counts !== 'object') return '—';
  const order = Object.keys(labels);
  const keys = [...order.filter((k) => k in counts), ...Object.keys(counts).filter((k) => !order.includes(k))];
  const parts = keys.filter((k) => counts[k]).map((k) => `${counts[k]} ${labels[k] || sentence(k)}`);
  return parts.length ? parts.join(' · ') : '—';
}
const LEVEL_LABEL = Object.fromEntries(LEVELS);

/* ---------------- job tracking ---------------- */

function readStored() {
  try {
    const raw = window.localStorage.getItem(JOB_KEY);
    const v = raw ? JSON.parse(raw) : null;
    return v && typeof v.id === 'string' ? v : null;
  } catch { return null; }
}
function store(v) {
  try {
    if (v) window.localStorage.setItem(JOB_KEY, JSON.stringify(v));
    else window.localStorage.removeItem(JOB_KEY);
  } catch { /* storage unavailable: the job still runs, only resume-on-reload is lost */ }
}

/**
 * Poll one assessment job until it is terminal. One request at a time (each poll is
 * scheduled after the previous answer), so a slow backend never gets a pile-up.
 */
function useAssessmentJob(pollMs, onTerminal) {
  const [tracked, setTracked] = useState(readStored);
  const [job, setJob] = useState(null);
  const [pollError, setPollError] = useState(null);
  const onTerminalRef = useRef(onTerminal);
  onTerminalRef.current = onTerminal;

  useEffect(() => {
    if (!tracked?.id) { setJob(null); return undefined; }
    let stopped = false;
    let timer;
    let sawRunning = false;
    const tick = () => {
      api.assessmentJob(tracked.id)
        .then((j) => {
          if (stopped) return;
          setJob(j);
          setPollError(null);
          if (TERMINAL.has(j.status)) onTerminalRef.current?.(j, sawRunning || tracked.fresh);
          else { sawRunning = true; timer = setTimeout(tick, pollMs); }
        })
        .catch((e) => {
          if (stopped) return;
          // 404: the backend no longer knows this job (restarted) - stop tracking it.
          if (e.status === 404) { store(null); setTracked(null); setPollError(null); return; }
          setPollError(e.message);
          timer = setTimeout(tick, pollMs * 2);
        });
    };
    tick();
    return () => { stopped = true; clearTimeout(timer); };
  }, [tracked, pollMs]);

  const track = useCallback((started) => {
    const v = { id: started.job_id, startedAt: Date.now() };
    store(v);
    setJob({ job_id: started.job_id, status: started.status || 'queued', progress: null, error: null, assessment_id: null, result: null });
    setPollError(null);
    setTracked({ ...v, fresh: true });
  }, []);

  return { tracked, job, setJob, pollError, track };
}

/* ---------------- components ---------------- */

function AssessmentProgress({ job, elapsed, cancelling }) {
  const p = job?.progress || {};
  const total = typeof p.total === 'number' && p.total > 0 ? p.total : null;
  const done = typeof p.done === 'number' ? p.done : 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const line = cancelling ? 'Cancelling — the job stops at its next checkpoint'
    : job?.status === 'queued' ? 'Queued — waiting to start'
      : p.stage ? sentence(p.stage) : 'Starting…';
  return (
    <div className="progress-card" data-testid="assessment-progress" role="status" aria-live="polite" aria-busy="true">
      <div className="progress-head">
        <span className="progress-now"><span className="ai-dot" aria-hidden="true" />{line}</span>
        <span className="progress-count">{total ? `${done} / ${total} questions · ` : ''}{elapsed}s</span>
      </div>
      <div className="bar" style={{ marginTop: 10 }} aria-hidden="true">
        <i className="ai" style={{ width: `${Math.max(pct, total ? 2 : 0)}%` }} />
      </div>
      <div className="progress-foot">
        Stages and counts are reported by the backend as it works. A local model takes a while per question;
        answer-key verification adds more.
      </div>
    </div>
  );
}

function ExportLinks({ id }) {
  return (
    <div className="assess-export" role="group" aria-label="Export this assessment">
      <a className="btn ghost sm" href={api.assessmentExportUrl(id, 'json')} download data-testid="export-json">
        <Icon name="download" size={14} />JSON
      </a>
      <a className="btn ghost sm" href={api.assessmentExportUrl(id, 'csv')} download data-testid="export-csv">
        <Icon name="download" size={14} />CSV
      </a>
    </div>
  );
}

function AssessmentSummary({ a, taxonomy, source }) {
  const s = a.summary || {};
  const checks = s.answer_checks || {};
  const req = a.request || {};
  const mix = req.difficulty_distribution || {};
  const shortfall = Array.isArray(s.shortfall) ? s.shortfall : [];
  const requested = s.requested ?? req.total_questions;
  const generated = s.generated ?? (a.questions || []).length;
  const types = req.question_types?.length ? req.question_types : Object.keys(s.by_type || {});
  return (
    <section className="panel" data-testid="assessment-summary">
      <div className="panel-head">
        <h2><Icon name="assessment" />Assessment summary{source === 'saved' && <span className="hint">· saved</span>}</h2>
        <ExportLinks id={a.assessment_id} />
      </div>
      <p className="seed-line">
        <span className="k">Topic</span>{req.topic || '—'}
        {req.domain && <span className="k sep">{areaLabel(taxonomy, req.domain)}</span>}
        <span className="k mono">{a.assessment_id}</span>
      </p>
      {req.subtopics?.length > 0 && (
        <div className="cand-chips assess-subtopics" aria-label="Subtopics">
          {req.subtopics.map((t) => <span key={t} className="chip-static">{t}</span>)}
        </div>
      )}
      <div className="stat-row">
        <div className="stat"><span className="k">Requested</span><span className="v">{requested ?? '—'}</span></div>
        <div className="stat" data-testid="stat-generated"><span className="k">Generated</span><span className="v">{generated}<small> / {requested ?? '—'}</small></span></div>
        <div className="stat PASS" data-testid="stat-verified"><span className="k">Verified</span><span className="v">{checks.verified ?? 0}</span></div>
        <div className="stat REJECT" data-testid="stat-failed"><span className="k">Failed check</span><span className="v">{checks.failed ?? 0}</span></div>
        <div className="stat REVIEW" data-testid="stat-unverifiable"><span className="k">Unverifiable</span><span className="v">{checks.unverifiable ?? 0}</span></div>
        <div className="stat" data-testid="stat-not-checked"><span className="k">Not checked</span><span className="v">{checks.not_checked ?? 0}</span></div>
      </div>

      <div className="kv-grid assess-breakdown">
        {LEVELS.map(([k, label]) => (
          <div key={k} data-testid={`by-difficulty-${k}`}>
            <span>{label}</span>
            <b>{s.by_difficulty?.[k] ?? 0} generated{typeof mix[k] === 'number' ? ` · ${mix[k]}% requested` : ''}</b>
          </div>
        ))}
        {types.map((k) => (
          <div key={k} data-testid={`by-type-${k}`}>
            <span>{TYPE_LABEL[k] || sentence(k)}</span><b>{s.by_type?.[k] ?? 0} generated</b>
          </div>
        ))}
        {a.created_at && <div><span>Created</span><b>{when(a.created_at)}</b></div>}
      </div>

      {req.verify_answer_keys === false && (
        <div className="notice" data-testid="verify-off-note">
          Answer-key verification was switched off for this assessment, so its answer keys are <b>not checked</b>.
        </div>
      )}
      {shortfall.length > 0 ? (
        <div className="notice" data-testid="shortfall">
          <b>Shortfall — {generated} of {requested} questions were generated.</b>
          <ul className="reasons">
            {shortfall.map((x, i) => (
              <li key={i}>
                {[x.difficulty && LEVEL_LABEL[x.difficulty], x.question_type && (TYPE_LABEL[x.question_type] || sentence(x.question_type))].filter(Boolean).join(' · ') || 'Unspecified'}
                {x.reason ? ` — ${x.reason}` : ''}
              </li>
            ))}
          </ul>
        </div>
      ) : typeof requested === 'number' && generated < requested ? (
        <div className="notice" data-testid="shortfall">
          <b>Shortfall — {generated} of {requested} questions were generated.</b> The backend gave no reason.
        </div>
      ) : null}
    </section>
  );
}

function QuestionCard({ q, n, taxonomy }) {
  const view = answerCheckView(q.answer_check);
  const isMcq = q.question_type === 'mcq' && Array.isArray(q.options) && q.options.length > 0;
  const correct = isMcq ? correctOptionIndex(q.options, q.answer_key) : -1;
  const tags = q.tags || {};
  const reason = q.answer_check?.reason;
  const method = q.answer_check?.method;
  return (
    <article className="cand assess-q" data-testid="assessment-question">
      <div className="cand-head">
        <div className="cand-chips">
          <span className="qid mono">Q{n}</span>
          <span className={`difficulty ${q.difficulty}`}>{q.difficulty}</span>
          <span className="chip-static">{TYPE_LABEL[q.question_type] || sentence(q.question_type)}</span>
        </div>
        <span className={`vstatus ${view.tone}`} data-testid="answer-check" data-status={view.status}>
          <Icon name={view.icon} size={14} />Answer {view.label.toLowerCase()}
        </span>
      </div>

      <p className="assess-qtext">{q.question}</p>

      {isMcq && (
        <>
          <ol className="assess-options" type="A" aria-label="Options">
            {q.options.map((o, i) => (
              <li key={i} className={i === correct ? 'correct' : undefined} data-testid={i === correct ? 'correct-option' : undefined}>
                <span>{o}</span>
                {i === correct && <span className="correct-tag"><Icon name="check" size={14} />Correct answer</span>}
              </li>
            ))}
          </ol>
          {correct < 0 && <p className="vreason">The answer key does not match any option exactly; see the answer key below.</p>}
        </>
      )}

      <ul className="cand-chips assess-tags" aria-label="Metadata tags">
        <li className="chip-static"><span className="k">Topic</span> {tags.topic || '—'}</li>
        <li className="chip-static"><span className="k">Subtopic</span> {tags.subtopic || '—'}</li>
        <li className="chip-static"><span className="k">Difficulty</span> {tags.difficulty || q.difficulty || '—'}</li>
        <li className="chip-static"><span className="k">Type</span> {TYPE_LABEL[tags.question_type] || tags.question_type || '—'}</li>
        <li className="chip-static"><span className="k">Domain</span> {tags.domain ? areaLabel(taxonomy, tags.domain) : '—'}</li>
      </ul>

      <div className={`check-strip ${view.tone}`}>
        <Icon name={view.icon} size={16} />
        <p className="vreason" data-testid="answer-check-reason">
          <b>Answer check: {view.label}.</b>{' '}
          {reason || (view.status === 'not_checked' ? 'No check was run on this answer key.' : 'No reason was recorded.')}
          {method && method !== 'none' ? ` (method: ${method})` : ''}
        </p>
      </div>

      <details className="fold">
        <summary><Icon name="chevron-right" size={16} className="caret" />Answer key{q.explanation ? ' & explanation' : ''}</summary>
        <div className="fold-body">
          <span className="eyebrow">Answer key</span>
          <pre className="answer mono" data-testid="answer-key">{text(q.answer_key) || 'missing'}</pre>
          {q.explanation && (<><span className="eyebrow assess-gap">Explanation</span><p className="assess-expl">{q.explanation}</p></>)}
        </div>
      </details>
    </article>
  );
}

const CHECK_FILTERS = [['', 'All'], ['verified', 'Verified'], ['unverifiable', 'Unverifiable'], ['failed', 'Failed'], ['not_checked', 'Not checked']];

function AssessmentResult({ a, taxonomy, source }) {
  const questions = a.questions || [];
  const [show, setShow] = useState('');
  const statusOf = (q) => answerCheckView(q.answer_check).status;
  const countOf = (s) => (s ? questions.filter((q) => statusOf(q) === s).length : questions.length);
  const visible = questions.map((q, i) => ({ q, n: i + 1 })).filter(({ q }) => !show || statusOf(q) === show);
  return (
    <div data-testid="assessment-result">
      <AssessmentSummary a={a} taxonomy={taxonomy} source={source} />
      <div className="results-head">
        <h2>Questions <span className="hint">({questions.length})</span></h2>
        {questions.length > 1 && (
          <div className="segmented" role="group" aria-label="Filter questions by answer check">
            {CHECK_FILTERS.filter(([s]) => !s || countOf(s) > 0).map(([s, label]) => (
              <button key={label} className={show === s ? 'active' : ''} aria-pressed={show === s} onClick={() => setShow(s)}>
                {label} <span className="seg-count">{countOf(s)}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      {questions.length ? (
        visible.map(({ q, n }) => <QuestionCard key={q.id || n} q={q} n={n} taxonomy={taxonomy} />)
      ) : (
        <StateBlock title="No questions were generated">See the shortfall above for the reasons the backend gave.</StateBlock>
      )}
    </div>
  );
}

function PreviousAssessments({ state, onOpen, onReload, openId, opening }) {
  const { list, error, loading } = state;
  return (
    <section className="panel" aria-labelledby="prev-title" data-testid="assessment-history">
      <div className="panel-head">
        <h2 id="prev-title"><Icon name="history" />Previous assessments</h2>
        <button className="btn ghost sm" onClick={onReload} disabled={loading}><Icon name="refresh" size={14} />Refresh</button>
      </div>
      {error ? (
        <StateBlock tone="error" title="Could not load previous assessments"
          action={<button className="btn ghost" onClick={onReload}>Try again</button>}>{error}</StateBlock>
      ) : loading && !list ? (
        <div aria-busy="true" data-testid="history-loading"><Skeleton lines={3} /></div>
      ) : !list?.length ? (
        <p className="hint">No assessments saved yet. Generated assessments appear here.</p>
      ) : (
        <div className="table-wrap">
          <table className="assess-table">
            <thead>
              <tr><th scope="col">Topic</th><th scope="col">Created</th><th scope="col">Questions</th>
                <th scope="col">Difficulty</th><th scope="col">Types</th><th scope="col">Actions</th></tr>
            </thead>
            <tbody>
              {list.map((x) => (
                <tr key={x.assessment_id} data-testid="history-row" className={openId === x.assessment_id ? 'open' : undefined}>
                  <td><div className="qtitle">{x.topic || '—'}</div><div className="qid mono">{x.assessment_id}</div></td>
                  <td>{when(x.created_at)}</td>
                  <td>{x.total ?? '—'}</td>
                  <td>{countsLine(x.by_difficulty, LEVEL_LABEL)}</td>
                  <td>{countsLine(x.by_type, TYPE_LABEL)}</td>
                  <td>
                    <div className="assess-row-actions">
                      <button className="btn ghost sm" onClick={() => onOpen(x.assessment_id)} disabled={opening === x.assessment_id}
                        aria-label={`Open assessment ${x.topic || x.assessment_id}`}>
                        {opening === x.assessment_id ? <><span className="spinner" />Opening…</> : 'Open'}
                      </button>
                      <ExportLinks id={x.assessment_id} />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/* ---------------- page ---------------- */

export default function AssessmentPage() {
  const { taxonomy, pollMs = 1500 } = useAppData();
  const toast = useToast();
  const [form, setForm] = useState(DEFAULT_FORM);
  const [attempted, setAttempted] = useState(false);
  const [topicTouched, setTopicTouched] = useState(false);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState(null);
  const [cancelling, setCancelling] = useState(false);
  const [shown, setShown] = useState(null);          // { assessment, source: 'job' | 'saved' }
  const [resultError, setResultError] = useState(null);
  const [opening, setOpening] = useState(null);
  const [history, setHistory] = useState({ list: null, error: null, loading: true });

  const loadHistory = useCallback(() => {
    setHistory((h) => ({ ...h, error: null, loading: true }));
    api.assessments()
      .then((list) => setHistory({ list: Array.isArray(list) ? [...list].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || ''))) : [], error: null, loading: false }))
      .catch((e) => setHistory((h) => ({ ...h, error: e.message, loading: false })));
  }, []);
  useEffect(loadHistory, [loadHistory]);

  const onTerminal = useCallback((j, announce) => {
    setCancelling(false);
    if (j.status === 'completed' || j.status === 'cancelled') {
      if (j.result) setShown({ assessment: j.result, source: 'job' });
      else if (j.assessment_id) {
        api.assessment(j.assessment_id)
          .then((a) => setShown({ assessment: a, source: 'job' }))
          .catch((e) => setResultError(`The assessment was generated but could not be loaded: ${e.message}`));
      } else if (j.status === 'completed') {
        setResultError('The job finished but the backend returned no assessment.');
      }
      loadHistory();
    }
    if (!announce) return;
    if (j.status === 'completed') {
      const s = j.result?.summary;
      toast(s ? `Assessment ready — ${s.generated} of ${s.requested} questions` : 'Assessment ready', 'success');
    } else if (j.status === 'cancelled') toast('Assessment cancelled', 'warn');
    else toast(`Assessment failed — ${j.error || 'see the Assessment page'}`, 'error', 10000);
  }, [loadHistory, toast]);

  const { tracked, job, setJob, pollError, track } = useAssessmentJob(pollMs, onTerminal);
  const running = !!job && !TERMINAL.has(job.status);
  const busy = running || starting;

  // Elapsed time of the tracked job, measured client-side from when it was started.
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!running) return undefined;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [running]);
  const elapsed = tracked?.startedAt ? Math.max(0, Math.round((now - tracked.startedAt) / 1000)) : 0;

  // Default the subject area once the shared taxonomy arrives.
  useEffect(() => {
    if (taxonomy && !form.domain) {
      setForm((f) => ({ ...f, domain: taxonomy.default_subject_area || taxonomy.subject_areas?.[0]?.id || '' }));
    }
  }, [taxonomy, form.domain]);

  const errors = validateAssessment(form, taxonomy);
  const show = (k) => errors[k] && (attempted || k === 'mix' || k === 'total' || k === 'types' || (k === 'topic' && topicTouched));
  const sum = mixSum(form.mix);
  const subtopics = parseSubtopics(form.subtopics);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const setMix = (k, v) => setForm((f) => ({ ...f, mix: { ...f.mix, [k]: v } }));
  const toggleType = (k) => setForm((f) => ({ ...f, types: f.types.includes(k) ? f.types.filter((x) => x !== k) : [...f.types, k] }));
  const clampTotal = (n) => String(Math.max(1, Math.min(MAX_QUESTIONS, Number.isFinite(n) ? n : 1)));

  async function submit(e) {
    e.preventDefault();
    setAttempted(true);
    if (Object.keys(errors).length || busy) return;
    setStartError(null);
    setResultError(null);
    setStarting(true);
    try {
      const started = await api.startAssessment(buildAssessmentRequest(form));
      setShown(null);
      setCancelling(false);
      track(started);
      toast(`Assessment started — ${form.total} question${Number(form.total) === 1 ? '' : 's'}`, 'info', 3500);
    } catch (err) {
      setStartError(err.message);
    } finally {
      setStarting(false);
    }
  }

  async function cancel() {
    if (!job?.job_id) return;
    setCancelling(true);
    try {
      const r = await api.cancelAssessmentJob(job.job_id);
      if (r && typeof r === 'object' && r.status) setJob((cur) => ({ ...cur, ...r }));
    } catch (err) {
      setCancelling(false);
      toast(`Could not cancel: ${err.message}`, 'error');
    }
  }

  async function openSaved(id) {
    setOpening(id);
    setResultError(null);
    try {
      setShown({ assessment: await api.assessment(id), source: 'saved' });
    } catch (err) {
      setResultError(`Could not open assessment ${id}: ${err.message}`);
    } finally {
      setOpening(null);
    }
  }

  const describedBy = (k) => (show(k) ? `as-${k}-error` : undefined);

  return (
    <div data-testid="assessment">
      <PageHeader eyebrow="PS8 · Assessments" title="Assessment"
        description="Build a tagged assessment with an answer key checked for every question." />

      <section className="panel" aria-labelledby="as-spec-title">
        <div className="panel-head">
          <h2 id="as-spec-title"><Icon name="list" />Assessment specification</h2>
        </div>

        <form onSubmit={submit} noValidate>
          <div className="field">
            <div className="field-head"><label htmlFor="as-topic">Topic</label><span className="hint mono">required</span></div>
            <input id="as-topic" value={form.topic} disabled={busy} placeholder="e.g. Binary search trees"
              onChange={(e) => set({ topic: e.target.value })} onBlur={() => setTopicTouched(true)}
              aria-invalid={!!show('topic')} aria-describedby={describedBy('topic')} />
            {show('topic') && <p id="as-topic-error" className="field-error">{errors.topic}</p>}
          </div>

          <div className="field">
            <div className="field-head"><label htmlFor="as-subtopics">Subtopics</label><span className="hint mono">comma-separated · optional</span></div>
            <input id="as-subtopics" value={form.subtopics} disabled={busy} placeholder="e.g. insertion, deletion, traversal"
              onChange={(e) => set({ subtopics: e.target.value })} aria-describedby="as-subtopics-preview" />
            <div id="as-subtopics-preview" className="cand-chips assess-subtopics" aria-live="polite">
              {subtopics.length
                ? subtopics.map((t) => <span key={t} className="chip-static" data-testid="subtopic-chip">{t}</span>)
                : <span className="hint">No subtopics: questions cover the topic as a whole.</span>}
            </div>
          </div>

          <div className="spec-grid assess-grid">
            <div>
              <AreaSelect id="as-domain" value={form.domain} onChange={(domain) => set({ domain })} allowAll={false}
                label="Subject area" disabled={busy} />
              {show('domain') && <p className="field-error">{errors.domain}</p>}
            </div>
            <div>
              <label htmlFor="as-total">Total questions</label>
              <div className="stepper">
                <button type="button" onClick={() => set({ total: clampTotal(Number(form.total) - 1) })} disabled={busy || Number(form.total) <= 1} aria-label="Fewer questions"><Icon name="minus" size={16} /></button>
                <input id="as-total" type="number" inputMode="numeric" min="1" max={MAX_QUESTIONS} value={form.total} disabled={busy}
                  onChange={(e) => set({ total: e.target.value })} aria-invalid={!!show('total')} aria-describedby={describedBy('total')} />
                <button type="button" onClick={() => set({ total: clampTotal(Number(form.total) + 1) })} disabled={busy || Number(form.total) >= MAX_QUESTIONS} aria-label="More questions"><Icon name="plus" size={16} /></button>
              </div>
              {show('total') && <p id="as-total-error" className="field-error">{errors.total}</p>}
            </div>
            <div>
              <span className="label" id="as-verify-label">Answer keys</span>
              <label className="toggle" htmlFor="as-verify">
                <span>Verify answer keys</span>
                <input id="as-verify" type="checkbox" role="switch" checked={form.verify} disabled={busy} aria-labelledby="as-verify-label"
                  onChange={(e) => set({ verify: e.target.checked })} />
                <span className="track" aria-hidden="true" />
              </label>
            </div>
          </div>

          <fieldset className="assess-fieldset" disabled={busy} aria-describedby="as-mix-sum">
            <legend>Difficulty distribution (%)</legend>
            <div className="assess-mix">
              {LEVELS.map(([k, label]) => (
                <div key={k}>
                  <label htmlFor={`as-mix-${k}`}>{label} %</label>
                  <input id={`as-mix-${k}`} type="number" inputMode="numeric" min="0" max="100" step="1" value={form.mix[k]}
                    onChange={(e) => setMix(k, e.target.value)} aria-invalid={!!show('mix')} />
                </div>
              ))}
              <div className={`assess-sum ${sum === 100 && !errors.mix ? 'ok' : 'bad'}`} id="as-mix-sum" data-testid="mix-sum" aria-live="polite">
                <span className="k">Total</span><b>{sum}%</b>
                <span>{sum === 100 && !errors.mix ? <><Icon name="check" size={14} />adds up to 100%</> : 'must be 100%'}</span>
              </div>
            </div>
            {show('mix') && <p className="field-error" role="alert">{errors.mix}</p>}
          </fieldset>

          <fieldset className="assess-fieldset" disabled={busy}>
            <legend>Question types</legend>
            <div className="assess-types">
              {QUESTION_TYPES.map(([k, label]) => (
                <label key={k} className={`chip assess-type ${form.types.includes(k) ? 'active' : ''}`}>
                  <input type="checkbox" checked={form.types.includes(k)} onChange={() => toggleType(k)} />
                  {label}
                </label>
              ))}
            </div>
            {show('types') && <p className="field-error" role="alert">{errors.types}</p>}
          </fieldset>

          <div className="form-actions">
            <button type="submit" className="btn primary" data-testid="assessment-submit" disabled={busy || !taxonomy}>
              {busy ? <><span className="spinner" />{starting ? 'Starting…' : 'Generating…'}</> : <><Icon name="bolt" />Generate assessment</>}
            </button>
            {!taxonomy && <span className="hint">Loading subject areas…</span>}
            {attempted && Object.keys(errors).length > 0 && !busy && (
              <span className="field-error" data-testid="form-invalid">Fix the highlighted fields to continue.</span>
            )}
          </div>
        </form>

        {running && (
          <>
            <AssessmentProgress job={job} elapsed={elapsed} cancelling={cancelling || job.status === 'cancelling'} />
            <div className="job-note">
              <span>This job runs on the server. You can leave this page; coming back resumes watching it.</span>
              <button className="btn ghost sm" onClick={cancel} disabled={cancelling} data-testid="assessment-cancel">
                <Icon name="stop" size={14} />{cancelling ? 'Cancelling…' : 'Cancel job'}
              </button>
            </div>
          </>
        )}
      </section>

      {startError && <div className="error" role="alert" data-testid="assessment-error">Could not start the assessment: {startError}</div>}
      {pollError && <div className="error" role="alert">Lost contact with the job: {pollError}. Retrying…</div>}
      {job?.status === 'failed' && (
        <div className="error" role="alert" data-testid="assessment-error">Assessment failed: {job.error || 'the backend gave no reason.'}</div>
      )}
      {job?.status === 'cancelled' && (
        <div className="notice" role="status">The assessment job was cancelled{shown?.source === 'job' ? '; the questions finished before it stopped are shown below.' : '.'}</div>
      )}
      {resultError && <div className="error" role="alert">{resultError}</div>}

      {shown ? (
        <AssessmentResult a={shown.assessment} taxonomy={taxonomy} source={shown.source} />
      ) : !running && (
        <StateBlock title="No assessment shown">
          Fill in the specification and generate, or open a previous assessment below.
        </StateBlock>
      )}

      <PreviousAssessments state={history} onOpen={openSaved} onReload={loadHistory}
        openId={shown?.assessment?.assessment_id} opening={opening} />
    </div>
  );
}
