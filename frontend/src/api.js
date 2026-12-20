/**
 * Thin API client for the Code Titans backend.
 *
 * Requests go to a relative /api path so Vite's dev proxy handles the origin.
 * Errors are normalised so the UI can always show something meaningful.
 */

const BASE = '/api/v1';

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
  } catch (err) {
    throw new Error(
      `Cannot reach the backend at ${BASE}. Is it running on port 8000? (${err.message})`
    );
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (body.detail) detail = formatDetail(body.detail);
    } catch {
      /* response had no JSON body; keep the status line */
    }
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }

  return response.json();
}

/**
 * FastAPI's `detail` as one readable line. A 422 carries a list of
 * `{loc, msg}` items; name the field each message is about.
 */
export function formatDetail(detail) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      if (!d || typeof d !== 'object') return String(d);
      const field = (d.loc || []).filter((part) => part !== 'body').join('.');
      return field ? `${field}: ${d.msg}` : (d.msg || JSON.stringify(d));
    }).join('; ');
  }
  return JSON.stringify(detail);
}

/** Query string from the defined, non-empty values only. */
function query(params) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') q.set(k, v); });
  return q.toString();
}

export const api = {
  health: () => request('/health'),
  domains: () => request('/domains'),
  strategies: () => request('/strategies'),

  generateAndVerify: (payload) =>
    request('/generate-and-verify', { method: 'POST', body: JSON.stringify(payload) }),

  generate: (payload) =>
    request('/generate', { method: 'POST', body: JSON.stringify(payload) }),

  verify: (payload) =>
    request('/verify', { method: 'POST', body: JSON.stringify(payload) }),

  progress: (jobId) => request(`/progress/${encodeURIComponent(jobId)}`),
  taxonomy: () => request('/taxonomy'),
  startJob: (payload) => request('/jobs', { method: 'POST', body: JSON.stringify(payload) }),
  startDemoJob: () => request('/jobs/demo', { method: 'POST' }),
  job: (jobId) => request(`/jobs/${encodeURIComponent(jobId)}`),
  jobs: (limit = 20) => request(`/jobs?limit=${limit}`),
  cancelJob: (jobId) => request(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }),
  runDemo: (jobId) => request('/demo/run', { method: 'POST', body: JSON.stringify({ job_id: jobId }) }),

  questions: () => request('/questions?limit=1000'),
  reviewQueue: () => request('/review-queue?limit=1000'),
  approveReview: (id, note) =>
    request(`/review-queue/${encodeURIComponent(id)}/approve`, {
      method: 'POST', body: JSON.stringify({ note: note || null }),
    }),
  rejectReview: (id, note) =>
    request(`/review-queue/${encodeURIComponent(id)}/reject`, {
      method: 'POST', body: JSON.stringify({ note: note || null }),
    }),
  validationReports: (filters = {}) => request(`/validation-reports?${query({ limit: 200, ...filters })}`),
  reportStats: (filters = {}) => request(`/validation-reports/stats?${query(filters)}`),
  demoFixtures: () => request('/demo/problematic-responses'),

  exportUrl: (fmt) => `${BASE}/export?fmt=${fmt}`,

  // PS8 assessments: topic, subtopics, difficulty mix and question types -> a tagged question set.
  startAssessment: (payload) => request('/assessments/jobs', { method: 'POST', body: JSON.stringify(payload) }),
  assessmentJob: (jobId) => request(`/assessments/jobs/${encodeURIComponent(jobId)}`),
  cancelAssessmentJob: (jobId) => request(`/assessments/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }),
  assessments: () => request('/assessments'),
  assessment: (id) => request(`/assessments/${encodeURIComponent(id)}`),
  assessmentExportUrl: (id, format) => `${BASE}/assessments/${encodeURIComponent(id)}/export?format=${format}`,
};
