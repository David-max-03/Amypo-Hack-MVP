/**
 * How long a run will take, from what this machine actually measured.
 *
 * The backend records `metrics.avg_candidate_ms` for every finished job, but keeps
 * jobs in memory only. The last measurement is therefore also kept in the browser,
 * tagged with the model it was measured on: an estimate is shown only for that same
 * model, and never invented when nothing has been measured.
 */

const KEY = 'amypo.lastMeasuredRun';

export function measuredFrom(job) {
  const ms = job?.metrics?.avg_candidate_ms;
  if (!job || job.demo || job.status !== 'completed' || !(ms > 0)) return null;
  return { ms, at: job.completed_at || null, candidates: job.generated_count };
}

export function saveMeasurement(m, model) {
  if (!m || !model) return;
  try { localStorage.setItem(KEY, JSON.stringify({ ...m, model })); } catch { /* private mode: skip */ }
}

export function loadMeasurement(model) {
  try {
    const m = JSON.parse(localStorage.getItem(KEY) || 'null');
    return m && m.model === model && m.ms > 0 ? m : null;
  } catch {
    return null;
  }
}

export function duration(ms) {
  const s = Math.round(ms / 1000);
  if (s < 90) return `${s} s`;
  const min = Math.round(s / 60);
  if (min < 90) return `${min} min`;
  return `${Math.floor(min / 60)} h ${min % 60} min`;
}
