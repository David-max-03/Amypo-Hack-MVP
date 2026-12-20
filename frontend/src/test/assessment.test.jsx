/**
 * PS8 Assessment page. These tests mock `fetch` itself (not the api module), so the
 * real api.js builds every URL, method and body - the contract is checked end to end
 * on the client side:
 *   POST /api/v1/assessments/jobs, GET /api/v1/assessments/jobs/{id},
 *   POST /api/v1/assessments/jobs/{id}/cancel, GET /api/v1/assessments,
 *   GET /api/v1/assessments/{id}, GET /api/v1/assessments/{id}/export?format=json|csv
 */
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { formatDetail } from '../api.js';
import {
  answerCheckView, buildAssessmentRequest, correctOptionIndex, parseSubtopics, validateAssessment,
} from '../pages/Assessment.jsx';
import { health, taxonomy } from './fixtures.js';

const question = (n, extra = {}) => ({
  id: `aq_${n}`, question: `Question ${n} about BSTs`, question_type: 'descriptive', options: null,
  answer_key: `Answer ${n}`, explanation: `Because ${n}.`, difficulty: 'medium',
  tags: { topic: 'Binary search trees', subtopic: 'insertion', difficulty: 'medium', question_type: 'descriptive', domain: 'data_structures' },
  answer_check: { status: 'not_checked', method: 'none', reason: null },
  ...extra,
});

const assessment = (extra = {}) => ({
  assessment_id: 'asm_1', created_at: '2026-12-18T10:00:00+00:00',
  request: {
    topic: 'Binary search trees', subtopics: ['insertion', 'deletion'], domain: 'data_structures', total_questions: 5,
    difficulty_distribution: { easy: 20, medium: 50, hard: 30 }, question_types: ['mcq', 'coding', 'descriptive'], verify_answer_keys: true,
  },
  questions: [
    question(1, {
      question_type: 'mcq', difficulty: 'easy', options: ['O(1)', 'O(log n)', 'O(n^2)'], answer_key: 'B',
      tags: { topic: 'Binary search trees', subtopic: 'search', difficulty: 'easy', question_type: 'mcq', domain: 'data_structures' },
      answer_check: { status: 'verified', method: 'grounding', reason: 'Confirmed by the reference corpus' },
    }),
    question(2, {
      question_type: 'coding', difficulty: 'hard', answer_key: 'def insert(root, k): ...',
      answer_check: { status: 'failed', method: 'execution', reason: '2 of 5 tests failed' },
    }),
    question(3, { answer_check: { status: 'unverifiable', method: 'none', reason: 'No checker for prose answers' } }),
    question(4),
  ],
  summary: {
    requested: 5, generated: 4,
    by_difficulty: { easy: 1, medium: 2, hard: 1 }, by_type: { mcq: 1, coding: 1, descriptive: 2 },
    answer_checks: { verified: 1, failed: 1, unverifiable: 1, not_checked: 1 },
    shortfall: [{ difficulty: 'hard', question_type: 'mcq', reason: 'Every attempt duplicated an earlier question' }],
  },
  timings_ms: { total_ms: 1234 },
  ...extra,
});

const listItem = { assessment_id: 'asm_old', topic: 'Graphs', created_at: '2026-12-17T10:00:00+00:00', total: 6, by_difficulty: { easy: 2, medium: 4 }, by_type: { mcq: 6 } };

/** A tiny fake backend: `handler(method, path, body)` returns [status, json] or undefined. */
let calls;
let handler;
function respond(status, body) {
  return { ok: status < 400, status, json: async () => body };
}
beforeEach(() => {
  calls = [];
  handler = () => undefined;
  vi.stubGlobal('fetch', vi.fn(async (url, opts = {}) => {
    const method = opts.method || 'GET';
    const path = String(url).replace(/^\/api\/v1/, '');
    const body = opts.body ? JSON.parse(opts.body) : undefined;
    calls.push({ method, path, body });
    const custom = handler(method, path, body);
    if (custom instanceof Error) throw custom;
    if (custom) return respond(...custom);
    if (path === '/health') return respond(200, health);
    if (path === '/taxonomy') return respond(200, taxonomy);
    if (path === '/domains') return respond(200, []);
    if (path === '/assessments') return respond(200, []);
    return respond(404, { detail: `unmocked ${method} ${path}` });
  }));
});
afterEach(() => { vi.unstubAllGlobals(); });

const posts = (path) => calls.filter((c) => c.method === 'POST' && c.path === path);

async function openPage() {
  const user = userEvent.setup();
  render(<App pollMs={15} />);
  await user.click(screen.getByRole('button', { name: /^Assessment/ }));
  await waitFor(() => expect(screen.getByTestId('assessment-submit')).toBeEnabled());   // taxonomy loaded
  return user;
}
async function setNumber(user, label, value) {
  const input = screen.getByLabelText(label);
  await user.clear(input);
  if (value !== '') await user.type(input, String(value));
}

describe('Assessment form', () => {
  it('is reachable from the navigation and defaults the subject area from the taxonomy', async () => {
    await openPage();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Assessment');
    expect(screen.getByLabelText('Subject area')).toHaveValue('programming');      // taxonomy.default_subject_area
    expect(screen.getByTestId('mix-sum')).toHaveTextContent('100%');
  });

  it('checks the difficulty percentages add up to 100 while typing, and blocks the request until they do', async () => {
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await setNumber(user, 'Medium %', 40);
    expect(screen.getByTestId('mix-sum')).toHaveTextContent('90%');
    expect(screen.getByTestId('mix-sum')).toHaveTextContent('must be 100%');
    expect(screen.getByText(/add up to 90%\. They must add up to exactly 100%/)).toBeInTheDocument();

    await user.click(screen.getByTestId('assessment-submit'));
    expect(posts('/assessments/jobs')).toHaveLength(0);
    expect(screen.getByTestId('form-invalid')).toBeInTheDocument();

    await setNumber(user, 'Hard %', 30);
    expect(screen.getByTestId('mix-sum')).toHaveTextContent('100%');
    expect(screen.getByTestId('mix-sum')).toHaveTextContent('adds up to 100%');
    expect(screen.queryByText(/They must add up to exactly 100%/)).not.toBeInTheDocument();
  });

  it('reports a missing topic, no question type and an out-of-range total without calling the backend', async () => {
    const user = await openPage();
    await user.click(screen.getByRole('checkbox', { name: 'MCQ' }));
    await user.click(screen.getByRole('checkbox', { name: 'Fill in the blank' }));
    expect(screen.getByText('Pick at least one question type.')).toBeInTheDocument();
    await setNumber(user, 'Total questions', 61);
    expect(screen.getByText(/whole number of questions from 1 to 60/)).toBeInTheDocument();
    await user.click(screen.getByTestId('assessment-submit'));
    expect(screen.getByText('Enter the topic the assessment covers.')).toBeInTheDocument();
    expect(posts('/assessments/jobs')).toHaveLength(0);
  });

  it('sends exactly the contract body', async () => {
    const user = await openPage();
    handler = (method, path) => {
      if (method === 'POST' && path === '/assessments/jobs') return [202, { job_id: 'ajob_1', status: 'queued' }];
      if (path === '/assessments/jobs/ajob_1') return [200, { job_id: 'ajob_1', status: 'running', progress: { done: 0, total: 12, stage: 'generating' }, error: null, assessment_id: null, result: null }];
      return undefined;
    };
    await user.type(screen.getByLabelText('Topic'), '  Binary search trees ');
    await user.type(screen.getByLabelText('Subtopics'), ' insertion, deletion ,Insertion,, traversal');
    expect(screen.getAllByTestId('subtopic-chip').map((c) => c.textContent)).toEqual(['insertion', 'deletion', 'traversal']);
    await user.selectOptions(screen.getByLabelText('Subject area'), 'algorithms');
    await setNumber(user, 'Total questions', 12);
    await setNumber(user, 'Easy %', 20);
    await setNumber(user, 'Hard %', 30);
    await user.click(screen.getByRole('checkbox', { name: 'Fill in the blank' }));
    await user.click(screen.getByRole('checkbox', { name: 'Coding' }));
    await user.click(screen.getByRole('switch'));                               // verify answer keys: off
    await user.click(screen.getByTestId('assessment-submit'));

    await waitFor(() => expect(posts('/assessments/jobs')).toHaveLength(1));
    expect(posts('/assessments/jobs')[0].body).toEqual({
      topic: 'Binary search trees',
      subtopics: ['insertion', 'deletion', 'traversal'],
      domain: 'algorithms',
      total_questions: 12,
      difficulty_distribution: { easy: 20, medium: 50, hard: 30 },
      question_types: ['mcq', 'coding'],
      verify_answer_keys: false,
    });
    // While the job runs the form is locked and the button says so.
    expect(await screen.findByTestId('assessment-progress')).toHaveTextContent('Generating');
    expect(screen.getByTestId('assessment-submit')).toBeDisabled();
    expect(screen.getByLabelText('Topic')).toBeDisabled();
  });
});

describe('Assessment job and results', () => {
  async function runToCompletion(final = assessment()) {
    let polls = 0;
    handler = (method, path) => {
      if (method === 'POST' && path === '/assessments/jobs') return [202, { job_id: 'ajob_1', status: 'queued' }];
      if (path === '/assessments/jobs/ajob_1') {
        polls += 1;
        if (polls < 8) return [200, { job_id: 'ajob_1', status: 'running', progress: { done: 1, total: 5, stage: 'verifying_answer_keys' }, error: null, assessment_id: null, result: null }];
        return [200, { job_id: 'ajob_1', status: 'completed', progress: { done: 5, total: 5, stage: 'complete' }, error: null, assessment_id: 'asm_1', result: final }];
      }
      return undefined;
    };
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await user.click(screen.getByTestId('assessment-submit'));
    return user;
  }

  it('polls the job, shows its progress, then renders the summary and every question', async () => {
    const user = await runToCompletion();
    const progress = await screen.findByTestId('assessment-progress');
    expect(progress).toHaveTextContent('Verifying answer keys');
    expect(progress).toHaveTextContent('1 / 5 questions');

    const summary = await screen.findByTestId('assessment-summary');
    expect(screen.queryByTestId('assessment-progress')).not.toBeInTheDocument();
    expect(calls.filter((c) => c.path === '/assessments/jobs/ajob_1').length).toBeGreaterThanOrEqual(8);
    expect(within(summary).getByTestId('stat-generated')).toHaveTextContent('4 / 5');
    expect(within(summary).getByTestId('stat-verified')).toHaveTextContent('1');
    expect(within(summary).getByTestId('stat-failed')).toHaveTextContent('1');
    expect(within(summary).getByTestId('stat-unverifiable')).toHaveTextContent('1');
    expect(within(summary).getByTestId('stat-not-checked')).toHaveTextContent('1');
    expect(within(summary).getByTestId('by-difficulty-medium')).toHaveTextContent('2 generated · 50% requested');
    expect(within(summary).getByTestId('by-type-descriptive')).toHaveTextContent('2 generated');
    expect(within(summary).getByTestId('shortfall')).toHaveTextContent('4 of 5 questions were generated');
    expect(within(summary).getByTestId('shortfall')).toHaveTextContent('Hard · MCQ — Every attempt duplicated an earlier question');

    const cards = screen.getAllByTestId('assessment-question');
    expect(cards).toHaveLength(4);
    // MCQ: the option the answer key names ("B") is marked, with text, not colour alone.
    expect(within(cards[0]).getByTestId('correct-option')).toHaveTextContent('O(log n)');
    expect(within(cards[0]).getByTestId('correct-option')).toHaveTextContent('Correct answer');
    // Metadata tags on every question.
    expect(within(cards[0]).getByRole('list', { name: 'Metadata tags' })).toHaveTextContent(/Topic Binary search trees.*Subtopic search.*Difficulty easy.*Type MCQ.*Domain Data Structures/);
    // Answer key and explanation are collapsible.
    const fold = within(cards[1]).getByText(/Answer key & explanation/).closest('details');
    expect(fold).not.toHaveAttribute('open');
    await user.click(within(cards[1]).getByText(/Answer key & explanation/));
    expect(fold).toHaveAttribute('open');
    expect(within(cards[1]).getByTestId('answer-key')).toHaveTextContent('def insert(root, k): ...');
    expect(cards[1]).toHaveTextContent('Because 2.');
    expect(await screen.findByText('Assessment ready — 4 of 5 questions')).toBeInTheDocument();
    expect(screen.getByTestId('assessment-submit')).toBeEnabled();
  });

  it('labels each answer check honestly: "not checked" never looks like "verified"', async () => {
    await runToCompletion();
    await screen.findByTestId('assessment-summary');
    const badges = screen.getAllByTestId('answer-check');
    expect(badges.map((b) => b.dataset.status)).toEqual(['verified', 'failed', 'unverifiable', 'not_checked']);
    expect(badges.map((b) => b.textContent)).toEqual(['Answer verified', 'Answer failed', 'Answer unverifiable', 'Answer not checked']);
    expect(badges[0]).toHaveClass('pass');
    expect(badges[1]).toHaveClass('reject');
    expect(badges[2]).toHaveClass('review');
    expect(badges[3]).not.toHaveClass('pass');
    expect(badges[3].textContent).not.toMatch(/verified/i);
    const reasons = screen.getAllByTestId('answer-check-reason');
    expect(reasons[1]).toHaveTextContent('2 of 5 tests failed (method: execution)');
    expect(reasons[3]).toHaveTextContent('Answer check: Not checked. No check was run on this answer key.');
  });

  it('offers JSON and CSV export of the result', async () => {
    await runToCompletion();
    const summary = await screen.findByTestId('assessment-summary');
    expect(within(summary).getByTestId('export-json')).toHaveAttribute('href', '/api/v1/assessments/asm_1/export?format=json');
    expect(within(summary).getByTestId('export-csv')).toHaveAttribute('href', '/api/v1/assessments/asm_1/export?format=csv');
  });

  it('fetches the assessment by id when the finished job carries only its id', async () => {
    handler = (method, path) => {
      if (method === 'POST' && path === '/assessments/jobs') return [202, { job_id: 'ajob_2', status: 'queued' }];
      if (path === '/assessments/jobs/ajob_2') return [200, { job_id: 'ajob_2', status: 'completed', progress: { done: 5, total: 5, stage: 'complete' }, error: null, assessment_id: 'asm_1', result: null }];
      if (path === '/assessments/asm_1') return [200, assessment()];
      return undefined;
    };
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await user.click(screen.getByTestId('assessment-submit'));
    expect(await screen.findByTestId('assessment-summary')).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/assessments/asm_1')).toBe(true);
  });

  it('notes when answer-key verification was switched off', async () => {
    const a = assessment();
    await runToCompletion({ ...a, request: { ...a.request, verify_answer_keys: false } });
    expect(await screen.findByTestId('verify-off-note')).toHaveTextContent('not checked');
  });

  it('cancels the running job through the backend', async () => {
    let cancelled = false;
    handler = (method, path) => {
      if (method === 'POST' && path === '/assessments/jobs') return [202, { job_id: 'ajob_3', status: 'queued' }];
      if (method === 'POST' && path === '/assessments/jobs/ajob_3/cancel') { cancelled = true; return [200, { job_id: 'ajob_3', status: 'running' }]; }
      if (path === '/assessments/jobs/ajob_3') {
        return [200, { job_id: 'ajob_3', status: cancelled ? 'cancelled' : 'running', progress: { done: 0, total: 10, stage: 'generating' }, error: null, assessment_id: null, result: null }];
      }
      return undefined;
    };
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await user.click(screen.getByTestId('assessment-submit'));
    await user.click(await screen.findByTestId('assessment-cancel'));
    expect(posts('/assessments/jobs/ajob_3/cancel')).toHaveLength(1);
    expect(await screen.findByText(/The assessment job was cancelled/)).toBeInTheDocument();
    expect(screen.queryByTestId('assessment-progress')).not.toBeInTheDocument();
    expect(screen.getByTestId('assessment-submit')).toBeEnabled();
  });

  it('resumes watching a job after the page is left and reopened', async () => {
    window.localStorage.setItem('amypo.assessmentJobId', JSON.stringify({ id: 'ajob_9', startedAt: Date.now() }));
    handler = (method, path) => {
      if (path === '/assessments/jobs/ajob_9') return [200, { job_id: 'ajob_9', status: 'running', progress: { done: 2, total: 6, stage: 'generating' }, error: null, assessment_id: null, result: null }];
      return undefined;
    };
    const user = userEvent.setup();
    render(<App pollMs={15} />);
    await user.click(screen.getByRole('button', { name: /^Assessment/ }));
    expect(await screen.findByTestId('assessment-progress')).toHaveTextContent('2 / 6 questions');
    expect(screen.getByTestId('assessment-submit')).toBeDisabled();             // one job at a time
  });
});

describe('Assessment errors', () => {
  it('shows a 422 validation detail from the backend, field by field', async () => {
    handler = (method, path) => (method === 'POST' && path === '/assessments/jobs'
      ? [422, { detail: [{ loc: ['body', 'total_questions'], msg: 'Input should be less than or equal to 60', type: 'less_than_equal' }] }]
      : undefined);
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await user.click(screen.getByTestId('assessment-submit'));
    expect(await screen.findByTestId('assessment-error')).toHaveTextContent('Could not start the assessment: total_questions: Input should be less than or equal to 60');
    expect(screen.getByTestId('assessment-submit')).toBeEnabled();
  });

  it('shows a network failure', async () => {
    handler = (method, path) => (method === 'POST' && path === '/assessments/jobs' ? new TypeError('Failed to fetch') : undefined);
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await user.click(screen.getByTestId('assessment-submit'));
    expect(await screen.findByTestId('assessment-error')).toHaveTextContent(/Cannot reach the backend.*Failed to fetch/);
  });

  it('shows why a job failed', async () => {
    handler = (method, path) => {
      if (method === 'POST' && path === '/assessments/jobs') return [202, { job_id: 'ajob_4', status: 'queued' }];
      if (path === '/assessments/jobs/ajob_4') return [200, { job_id: 'ajob_4', status: 'failed', progress: { done: 0, total: 5, stage: 'failed' }, error: 'Ollama is not reachable', assessment_id: null, result: null }];
      return undefined;
    };
    const user = await openPage();
    await user.type(screen.getByLabelText('Topic'), 'Binary search trees');
    await user.click(screen.getByTestId('assessment-submit'));
    expect(await screen.findByTestId('assessment-error')).toHaveTextContent('Assessment failed: Ollama is not reachable');
    expect(screen.queryByTestId('assessment-summary')).not.toBeInTheDocument();
  });

  it('shows the previous-assessments error with a working retry', async () => {
    let fail = true;
    handler = (method, path) => {
      if (path === '/assessments') {
        if (fail) { fail = false; return [500, { detail: 'storage unavailable' }]; }
        return [200, [listItem]];
      }
      return undefined;
    };
    const user = await openPage();
    const history = screen.getByTestId('assessment-history');
    expect(await within(history).findByRole('alert')).toHaveTextContent('storage unavailable');
    await user.click(within(history).getByRole('button', { name: 'Try again' }));
    expect(await within(history).findByTestId('history-row')).toHaveTextContent('Graphs');
  });
});

describe('Previous assessments', () => {
  it('lists saved assessments, opens one, and links its exports', async () => {
    handler = (method, path) => {
      if (path === '/assessments') return [200, [listItem]];
      if (path === '/assessments/asm_old') return [200, assessment({ assessment_id: 'asm_old' })];
      return undefined;
    };
    const user = await openPage();
    const row = await screen.findByTestId('history-row');
    expect(row).toHaveTextContent('Graphs');
    expect(row).toHaveTextContent('2 Easy · 4 Medium');
    expect(row).toHaveTextContent('6 MCQ');
    expect(within(row).getByTestId('export-csv')).toHaveAttribute('href', '/api/v1/assessments/asm_old/export?format=csv');
    await user.click(within(row).getByRole('button', { name: /Open assessment Graphs/ }));
    const summary = await screen.findByTestId('assessment-summary');
    expect(summary).toHaveTextContent('saved');
    expect(summary).toHaveTextContent('asm_old');
    expect(screen.getAllByTestId('assessment-question')).toHaveLength(4);
  });
});

describe('Assessment helpers', () => {
  const base = {
    topic: 'Graphs', subtopics: '', domain: 'algorithms', total: '10',
    mix: { easy: '30', medium: '50', hard: '20' }, types: ['mcq'], verify: true,
  };

  it('validates against the contract', () => {
    expect(validateAssessment(base, taxonomy)).toEqual({});
    expect(validateAssessment({ ...base, total: '0' }, taxonomy)).toHaveProperty('total');
    expect(validateAssessment({ ...base, total: '60' }, taxonomy)).toEqual({});
    expect(validateAssessment({ ...base, total: '2.5' }, taxonomy)).toHaveProperty('total');
    expect(validateAssessment({ ...base, mix: { easy: '-10', medium: '90', hard: '20' } }, taxonomy).mix).toMatch(/Easy/);
    expect(validateAssessment({ ...base, mix: { easy: '0', medium: '100', hard: '0' } }, taxonomy)).toEqual({});
    expect(validateAssessment({ ...base, domain: 'astrology' }, taxonomy)).toHaveProperty('domain');
    expect(validateAssessment({ ...base, topic: '   ' }, taxonomy)).toHaveProperty('topic');
  });

  it('builds the request with types in contract order and de-duplicated subtopics', () => {
    expect(buildAssessmentRequest({ ...base, types: ['descriptive', 'mcq'], subtopics: 'BFS, bfs , DFS' })).toEqual({
      topic: 'Graphs', subtopics: ['BFS', 'DFS'], domain: 'algorithms', total_questions: 10,
      difficulty_distribution: { easy: 30, medium: 50, hard: 20 }, question_types: ['mcq', 'descriptive'], verify_answer_keys: true,
    });
    expect(parseSubtopics(' , ,')).toEqual([]);
  });

  it('finds the correct option by text, prefixed text or letter, and admits when it cannot', () => {
    const opts = ['O(1)', 'O(log n)', 'O(n)'];
    expect(correctOptionIndex(opts, 'O(n)')).toBe(2);
    expect(correctOptionIndex(opts, 'B) O(log n)')).toBe(1);
    expect(correctOptionIndex(opts, 'c')).toBe(2);
    expect(correctOptionIndex(opts, 'Option A')).toBe(0);
    expect(correctOptionIndex(opts, 'A linked list')).toBe(-1);
    expect(correctOptionIndex(opts, 'E')).toBe(-1);
  });

  it('never turns a missing or unknown answer check into "verified"', () => {
    expect(answerCheckView(undefined)).toMatchObject({ status: 'not_checked', label: 'Not checked' });
    expect(answerCheckView({ status: 'PASS' })).toMatchObject({ status: 'not_checked' });
    expect(answerCheckView({ status: 'verified' })).toMatchObject({ label: 'Verified', tone: 'pass' });
  });

  it('formats FastAPI 422 details', () => {
    expect(formatDetail('plain')).toBe('plain');
    expect(formatDetail([{ loc: ['body', 'difficulty_distribution'], msg: 'must sum to 100' }, { loc: ['body'], msg: 'bad' }]))
      .toBe('difficulty_distribution: must sum to 100; bad');
  });
});
