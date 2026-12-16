/**
 * Live progress of a generate-and-verify run.
 *
 * Driven by the job's `current_stage`, which the backend updates as each real step
 * starts: seed parsed; per variation and attempt generating, validating (PS8),
 * verifying (PS2), checking the answer (premise included), then regenerating the
 * question or repairing the answer; decided. Nothing here is simulated, and a stage
 * this build does not know is shown neutrally rather than guessed at.
 */
export default function PipelineProgress({ active, elapsed, job }) {
  if (!active) return null;

  const total = job?.total ?? null;
  const done = job?.done ?? 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const v = job?.variation;
  const retry = job?.attempt > 1 ? ` · attempt ${job.attempt}` : '';

  let line = 'Starting the pipeline…';
  let reason = null;
  if (job?.stage === 'parsing_seed') {
    line = 'Analysing the seed question';
  } else if (job?.stage === 'generating') {
    line = `Generating variation ${v} of ${total}` +
      (job.strategy ? ` · ${job.strategy}` : '') + (job.method ? ` · ${job.method}` : '');
  } else if (job?.stage === 'validating') {
    line = `Validating variation ${v} · PS8 structure${retry}`;
  } else if (job?.stage === 'verifying') {
    line = `Verifying variation ${v} · PS2 grounding${retry}`;
  } else if (job?.stage === 'checking_answer') {
    line = `Checking the answer to variation ${v} · premise & answer${retry}`;
  } else if (job?.stage === 'repairing_answer') {
    line = `Repairing the answer to variation ${v} · attempt ${job.attempt}`;
    reason = `Question kept. ${job.reason ? `Previous answer rejected: ${job.reason}` : 'The previous answer was rejected.'}`;
  } else if (job?.stage === 'regenerating') {
    line = `Regenerating variation ${v} · attempt ${job.attempt}`;
    reason = job.reason ? `Previous attempt rejected: ${job.reason}` : null;
  } else if (job?.stage === 'decided') {
    line = `Variation ${v} decided` + (total && done < total ? ' — starting the next' : '');
  } else if (job?.stage === 'complete') {
    line = 'Finishing up';
  } else if (job?.stage && v) {
    line = `Working on variation ${v}`;
  }

  return (
    <div className="progress-card" data-testid="progress" role="status" aria-live="polite" aria-busy="true">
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
        A local 7B model takes roughly 20–40 s per variation on a laptop; regeneration adds more.
      </div>
    </div>
  );
}
