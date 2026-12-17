/**
 * Live progress of a generate-and-verify run.
 *
 * Driven by the job the backend updates at every real step it reports: seed parsed,
 * a variation generating / regenerating, each gate as it starts (PS8, PS2, the
 * premise and answer check), and the decision. Nothing here is simulated: a step is
 * lit only when the backend has said it started.
 */

const STEPS = [
  { key: 'seed', label: 'Seed' },
  { key: 'generate', label: 'Generate' },
  { key: 'ps8', label: 'PS8 structure' },
  { key: 'ps2', label: 'PS2 grounding' },
  { key: 'answer', label: 'Premise & answer' },
  { key: 'decide', label: 'Decision' },
];

const STAGE_STEP = {
  parsing_seed: 'seed',
  generating: 'generate',
  regenerating: 'generate',
  validating_ps8: 'ps8',
  verifying_ps2: 'ps2',
  checking_answer: 'answer',
  decided: 'decide',
  complete: 'decide',
};

/** Which step is live, for the stepper. Unknown stages light nothing. */
export function activeStep(stage) {
  return STEPS.findIndex((s) => s.key === STAGE_STEP[stage]);
}

function Stepper({ job }) {
  const at = activeStep(job?.stage);
  const repair = job?.stage === 'regenerating' && job.action === 'repair answer';
  return (
    <ol className="stepper-track" aria-label="Pipeline steps" data-testid="pipeline-steps">
      {STEPS.map((s, i) => {
        const state = at < 0 ? 'todo' : i < at ? 'done' : i === at ? 'now' : 'todo';
        let label = s.label;
        if (s.key === 'generate' && job?.stage === 'regenerating') label = repair ? 'Repair answer' : 'Regenerate';
        return (
          <li key={s.key} className={`pstep ${state}`} data-step={s.key} data-state={state}
            aria-current={state === 'now' ? 'step' : undefined}>
            <span className="pstep-dot" aria-hidden="true">{state === 'done' ? '✓' : i + 1}</span>
            <span className="pstep-label">{label}</span>
          </li>
        );
      })}
    </ol>
  );
}

export default function PipelineProgress({ active, elapsed, job, foot }) {
  if (!active) return null;

  const total = job?.total ?? null;
  const done = job?.done ?? 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const which = job?.variation ? `Variation ${job.variation}${total ? ` of ${total}` : ''}${job.attempt > 1 ? ` · attempt ${job.attempt}` : ''}` : '';

  let line = 'Starting the pipeline…';
  let reason = null;
  if (job?.stage === 'parsing_seed') {
    line = 'Analysing the seed question';
  } else if (job?.stage === 'generating') {
    line = `Generating variation ${job.variation} of ${total}` +
      (job.strategy ? ` · ${job.strategy}` : '') + (job.method ? ` · ${job.method}` : '');
  } else if (job?.stage === 'regenerating') {
    line = job.action === 'repair answer'
      ? `Repairing the answer for variation ${job.variation} · attempt ${job.attempt} (question kept)`
      : `Regenerating variation ${job.variation} · attempt ${job.attempt}`;
    reason = job.reason ? `Previous attempt rejected: ${job.reason}` : null;
  } else if (job?.stage === 'validating_ps8') {
    line = `${which} · PS8 structural checks`;
  } else if (job?.stage === 'verifying_ps2') {
    line = `${which} · PS2 grounding against the reference corpus`;
  } else if (job?.stage === 'checking_answer') {
    line = `${which} · checking the premise and running the answer in the sandbox`;
  } else if (job?.stage === 'decided') {
    line = `Variation ${job.variation} decided — starting the next`;
  } else if (job?.stage === 'complete') {
    line = 'Finishing up';
  }

  return (
    <div className="progress-card" data-testid="progress" role="status" aria-live="polite" aria-busy="true">
      <Stepper job={job} />
      <div className="progress-head">
        <span className="progress-now"><span className="ai-dot" aria-hidden="true" />{line}</span>
        <span className="progress-count">{total ? `${done} / ${total} decided · ` : ''}{elapsed}s</span>
      </div>
      {reason && <div className="progress-reason">{reason}</div>}
      <div className="bar" style={{ marginTop: 10 }} aria-hidden="true">
        <i className="ai" style={{ width: `${Math.max(pct, total ? 2 : 0)}%` }} />
      </div>
      {job?.decisions?.length > 0 && (
        <div className="progress-decisions">
          {job.decisions.map((d) => (
            <span key={d.variation} className={`badge ${d.decision}`}>
              #{d.variation} {d.decision}{d.attempts > 1 ? ` · ${d.attempts} attempts` : ''}
            </span>
          ))}
        </div>
      )}
      <div className="progress-foot">
        {foot || 'A local 7B model takes roughly 20–40 s per variation on a laptop; regeneration adds more.'}
      </div>
    </div>
  );
}
