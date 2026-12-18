/**
 * Phase 3 M1.1: answer and premise verification made visible and honest.
 *
 * Every fixture in fixtures/verification.json was produced by the real backend pipeline
 * (PipelineCandidate JSON), except `premise_not_applicable_pass`, which is derived and
 * marked `_synthetic` because the validator stores `premise: null` instead.
 */
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App.jsx';
import { api } from '../api.js';
import CandidateCard from '../components/CandidateCard.jsx';
import { VerificationPanel } from '../components/ValidationReport.jsx';
import { ToastProvider } from '../components/Toast.jsx';
import { AppDataProvider } from '../state/AppData.jsx';
import { answerView, attemptsLabel, bankVerification, decisionSummary, historyView, premiseView } from '../verification.js';
import { health, taxonomy } from './fixtures.js';
import FX from './fixtures/verification.json';

vi.mock('../api.js', () => ({
  api: {
    health: vi.fn(), taxonomy: vi.fn(), domains: vi.fn(), startJob: vi.fn(), startDemoJob: vi.fn(),
    job: vi.fn(), jobs: vi.fn(), cancelJob: vi.fn(), questions: vi.fn(), reviewQueue: vi.fn(),
    validationReports: vi.fn(), reportStats: vi.fn(), demoFixtures: vi.fn(), verify: vi.fn(),
    approveReview: vi.fn(), rejectReview: vi.fn(), exportUrl: (fmt) => `/api/v1/export?fmt=${fmt}`,
  },
}));

const emptyStats = {
  total: 0, runs: [], reports_without_run: 0,
  decisions: { PASS: { count: 0, percent: 0 }, REVIEW: { count: 0, percent: 0 }, REJECT: { count: 0, percent: 0 } },
};

beforeEach(() => {
  vi.clearAllMocks();
  api.health.mockResolvedValue(health);
  api.taxonomy.mockResolvedValue(taxonomy);
  api.domains.mockResolvedValue([]);
  api.questions.mockResolvedValue({ count: 0, questions: [] });
  api.reviewQueue.mockResolvedValue({ count: 0, items: [] });
  api.validationReports.mockResolvedValue({ count: 0, reports: [] });
  api.reportStats.mockResolvedValue(emptyStats);
  api.demoFixtures.mockResolvedValue({ cases: [] });
  api.jobs.mockResolvedValue({ count: 0, jobs: [] });
});

async function renderCard(item, { demo = false } = {}) {
  const view = render(
    <ToastProvider>
      <AppDataProvider pollMs={60000}>
        <CandidateCard item={item} index={0} demo={demo} />
      </AppDataProvider>
    </ToastProvider>,
  );
  // Let the provider's taxonomy/health requests settle before asserting.
  await act(async () => {});
  return view;
}
const panel = (id) => screen.getByTestId(id);
const status = (id) => panel(id).querySelector('.vstatus');

/** A stored validation report, shaped exactly as pipeline._persist writes it. */
function asReport(item) {
  return {
    candidate_id: item.candidate.id, question: item.candidate.question, domain: item.candidate.domain,
    subject_area: item.subject_area, seed_question: 'Write a function to check whether a number is prime.',
    job_id: 'job_test', difficulty: item.candidate.difficulty, variation_strategy: item.candidate.variation_strategy,
    solution_method: item.candidate.solution_method, decision: item.decision, decision_reasons: item.decision_reasons,
    attempts: item.attempts, regeneration_history: item.regeneration_history,
    structural_validation: item.structural_validation, reliability_verification: item.reliability_verification,
    answer_validation: item.answer_validation, created_at: new Date().toISOString(),
  };
}

// ---------------------------------------------------------------------------
describe('answer verification panel shows the backend status, never the decision', () => {
  it('1. PASS: verified, with the executed-test evidence', async () => {
    await renderCard(FX.pass_answer_verified);
    expect(panel('gate-answer')).toHaveAttribute('data-state', 'PASS');
    expect(status('gate-answer')).toHaveTextContent('Verified');
    expect(within(panel('gate-answer')).getByText(/Passed \d+\/\d+ executed test inputs/)).toBeInTheDocument();
    expect(within(panel('gate-answer')).getByText(/Evidence \(\d+\)/)).toBeInTheDocument();
  });

  it('2. FAIL: failed, with the reason the backend recorded', async () => {
    const item = FX.answer_fail_reject;
    await renderCard(item);
    expect(panel('gate-answer')).toHaveAttribute('data-state', 'FAIL');
    expect(status('gate-answer')).toHaveTextContent('Failed');
    expect(within(panel('gate-answer')).getByText(item.answer_validation.failure_reason)).toBeInTheDocument();
    expect(screen.getByLabelText(/Candidate 1: REJECT/)).toBeInTheDocument();
  });

  it('3. UNVERIFIABLE: could not verify, with the reason', async () => {
    const item = FX.answer_unverifiable_review;
    await renderCard(item);
    expect(status('gate-answer')).toHaveTextContent('Could not verify');
    expect(within(panel('gate-answer')).getByText(item.answer_validation.failure_reason)).toBeInTheDocument();
  });

  it('4. SKIPPED (question failed first): not checked, and the premise is not checked either', async () => {
    await renderCard(FX.skipped_question_failed);
    expect(panel('gate-answer')).toHaveAttribute('data-state', 'SKIPPED');
    expect(status('gate-answer')).toHaveTextContent('Not checked');
    expect(panel('gate-premise')).toHaveAttribute('data-state', 'not_checked');
  });

  it('5. missing answer_validation: not checked - never shown as passed', async () => {
    await renderCard({ ...FX.pass_answer_verified, answer_validation: null });
    expect(panel('gate-answer')).toHaveAttribute('data-state', 'not_checked');
    expect(within(panel('gate-answer')).getByText(/No answer check was recorded/)).toBeInTheDocument();
    expect(within(panel('gate-answer')).queryByText('Verified')).toBeNull();
  });

  it('16. Demo Mode: answer and premise are shown as not checked, and say why', async () => {
    const item = FX.demo_not_checked;
    expect(item.answer_validation).toBeNull();
    await renderCard(item, { demo: true });
    expect(within(panel('gate-answer')).getByText(/Answer verification is off in Demo Mode/)).toBeInTheDocument();
    expect(within(panel('gate-premise')).getByText(/off in Demo Mode/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Candidate 1: PASS/)).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
describe('question-premise panel', () => {
  it('6. TRUE: the claimed defect was confirmed', async () => {
    await renderCard(FX.premise_true_pass);
    expect(panel('gate-premise')).toHaveAttribute('data-state', 'TRUE');
    expect(status('gate-premise')).toHaveTextContent('Defect confirmed');
  });

  it('7. FALSE: the material was actually correct; the answer was not checked', async () => {
    await renderCard(FX.premise_false_at_cap_review);
    expect(status('gate-premise')).toHaveTextContent('Premise false');
    expect(within(panel('gate-premise')).getByText(/actually correct/)).toBeInTheDocument();
    expect(within(panel('gate-answer')).getByText(/material is wrong, but that material is correct/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Candidate 1: REVIEW/)).toBeInTheDocument();
  });

  it('8. UNVERIFIABLE: could not establish it - and the card is REVIEW even though the answer verified', async () => {
    await renderCard(FX.premise_unverifiable_review);
    expect(status('gate-premise')).toHaveTextContent('Could not establish');
    expect(status('gate-answer')).toHaveTextContent('Verified');
    expect(screen.getByLabelText(/Candidate 1: REVIEW/)).toBeInTheDocument();
  });

  it('9. NOT_APPLICABLE: neutral "No defect claimed", not a failure', async () => {
    await renderCard(FX.premise_not_applicable_pass);
    expect(status('gate-premise')).toHaveTextContent('No defect claimed');
    expect(status('gate-premise')).toHaveClass('neutral');
    expect(status('gate-premise')).not.toHaveClass('reject');
  });

  it('10. missing premise after a real answer check: neutral "No defect claimed"', async () => {
    expect(FX.pass_answer_verified.answer_validation.premise).toBeNull();
    await renderCard(FX.pass_answer_verified);
    expect(status('gate-premise')).toHaveTextContent('No defect claimed');
    expect(status('gate-premise')).toHaveClass('neutral');
  });
});

// ---------------------------------------------------------------------------
describe('overall status comes from the backend decision', () => {
  it('11. REGRESSION: clean PS8 + PS2 but an answer REVIEW never shows "All gates satisfied"', async () => {
    const item = FX.answer_unverifiable_review;
    expect(item.decision).toBe('REVIEW');
    expect(item.structural_validation.passed).toBe(true);
    api.validationReports.mockResolvedValue({ count: 1, reports: [asReport(item)] });
    render(<App pollMs={60000} />);
    await userEvent.click(screen.getByRole('button', { name: /^Reports/ }));
    const card = await screen.findByTestId('report-card');
    expect(within(card).queryByText(/All gates satisfied/i)).toBeNull();
    expect(within(card).getByText('Answer could not be verified')).toBeInTheDocument();
    expect(within(card).getAllByText('REVIEW').length).toBeGreaterThan(0);
  });

  it('11b. a premise REVIEW names the premise, not "all passed"', () => {
    expect(decisionSummary(FX.premise_unverifiable_review)).toEqual(['REVIEW', 'Premise could not be established']);
    expect(decisionSummary(FX.premise_false_at_cap_review)).toEqual(['REVIEW', 'Question premise is false']);
  });

  it('12. normal PASS with a verified answer', async () => {
    expect(decisionSummary(FX.pass_answer_verified)).toEqual(['PASS', 'Passed every check']);
    await renderCard(FX.pass_answer_verified);
    expect(screen.getByLabelText(/Candidate 1: PASS/)).toBeInTheDocument();
  });

  it('a PASS without an answer check says so instead of claiming verification', () => {
    expect(decisionSummary(FX.demo_not_checked)).toEqual(['PASS', 'Passed — answer not verified']);
  });
});

// ---------------------------------------------------------------------------
describe('regeneration history distinguishes answer repair from question regeneration', () => {
  it('13. answer repair: question kept, never called a "Rejected question"', async () => {
    const item = FX.answer_repair_then_pass;
    await renderCard(item);
    const step = screen.getByTestId('regen-step');
    expect(step).toHaveAttribute('data-kind', 'answer_repair');
    expect(within(step).getByText('Answer repaired — question kept')).toBeInTheDocument();
    expect(within(step).getByText(/Question \(unchanged\)/)).toBeInTheDocument();
    expect(within(step).queryByText(/Rejected question/)).toBeNull();
    expect(within(step).getByText(/Answer check:/)).toBeInTheDocument();
    expect(screen.getByTestId('attempt-timeline')).toHaveTextContent('answer repaired');
    expect(screen.getByTestId('attempts-chip')).toHaveTextContent(/^Answer repaired \(attempt 2\)$/);
    expect(item.regeneration_history[0].rejected_question).toBe(item.candidate.question);
  });

  it('14. question regeneration after a false premise: a new question', async () => {
    const item = FX.premise_false_then_regenerated_pass;
    await renderCard(item);
    const step = screen.getByTestId('regen-step');
    expect(step).toHaveAttribute('data-kind', 'question_regen_premise');
    expect(within(step).getByText('Question regenerated — its premise was false')).toBeInTheDocument();
    expect(within(step).getByText(/Rejected question/)).toBeInTheDocument();
    expect(item.regeneration_history[0].rejected_question).not.toBe(item.candidate.question);
    // REGRESSION: a regenerated question is never called "repaired", even on a PASS.
    expect(screen.getByTestId('attempts-chip')).toHaveTextContent(/^Question regenerated/);
    expect(screen.getByTestId('attempts-chip')).not.toHaveTextContent(/repaired/i);
  });

  it('records without an action are question regenerations', () => {
    expect(historyView({ attempt: 1, decision: 'REJECT' }).kind).toBe('question_regen');
  });

  it('the retry chip follows the recorded actions, not the decision', () => {
    const repair = { attempt: 1, decision: 'REJECT', action: 'repair answer' };
    const regen = { attempt: 2, decision: 'REJECT', action: 'regenerate question' };
    const premise = { attempt: 1, decision: 'REJECT', action: 'regenerate question (false premise)' };
    expect(attemptsLabel([repair]).label).toBe('Answer repaired');
    expect(attemptsLabel([regen]).label).toBe('Question regenerated');
    expect(attemptsLabel([premise]).label).toBe('Question regenerated');
    expect(attemptsLabel([{ attempt: 1, decision: 'REJECT' }]).label).toBe('Question regenerated');
    expect(attemptsLabel([repair, regen]).label).toBe('Regenerated & repaired');
    expect(attemptsLabel([]).label).toBe('Retried');
  });

  it('an action this build does not recognise is never guessed at', () => {
    // The backend writes three actions today; regeneration_history is an untyped dict,
    // so an unknown one must not be reported as either a repair or a regeneration.
    const unknown = attemptsLabel([{ attempt: 1, decision: 'REJECT', action: 'repair answer v2' }]);
    expect(unknown.label).toBe('Retried');
    expect(unknown.title).toMatch(/not recognised/);
    expect(attemptsLabel([
      { attempt: 1, decision: 'REJECT', action: 'repair answer' },
      { attempt: 2, decision: 'REJECT', action: 'something new' },
    ]).label).toBe('Retried');
    expect(attemptsLabel(null).label).toBe('Retried');
    expect(attemptsLabel(undefined).label).toBe('Retried');
  });

  it('retries with no recorded history say only "Retried", never "repaired"', async () => {
    // attempts > 1 with an empty history: the card must not claim what happened.
    const item = { ...FX.pass_answer_verified, attempts: 3, regeneration_history: [] };
    await renderCard(item);
    const chip = screen.getByTestId('attempts-chip');
    expect(chip).toHaveTextContent(/^Retried \(attempt 3\)$/);
    expect(chip).not.toHaveTextContent(/repaired|regenerated/i);
    expect(screen.queryByTestId('attempt-timeline')).toBeNull();
  });
});

// ---------------------------------------------------------------------------
describe('legacy records', () => {
  it('15. a bank record saved before answer verification is "Not answer-verified (legacy)", never "Verified"', async () => {
    const legacy = FX.legacy_bank_record;
    expect(legacy.answer_validation).toBeUndefined();
    api.questions.mockResolvedValue({ count: 1, questions: [legacy] });
    render(<App pollMs={60000} />);
    await userEvent.click(screen.getByRole('button', { name: /^Question Bank/ }));
    const row = await screen.findByTestId('bank-row');
    expect(within(row).getByText('Not answer-verified (legacy)')).toBeInTheDocument();
    expect(within(row).queryByText('Verified')).toBeNull();
    expect(within(row).queryByText('Answer verified')).toBeNull();
  });

  it('bank labels follow the recorded answer check', () => {
    expect(bankVerification({ ...FX.legacy_bank_record, answer_validation: FX.pass_answer_verified.answer_validation }).label)
      .toBe('Answer verified');
    expect(bankVerification({ validation_status: 'approved by human reviewer' }).label).toBe('Approved by reviewer');
  });
});

// ---------------------------------------------------------------------------
describe('status mapping (unit)', () => {
  it('unknown or absent data is never shown as passed', () => {
    expect(answerView(undefined).state).toBe('not_checked');
    expect(answerView({ status: 'SOMETHING_NEW' }).tone).toBe('neutral');
    expect(premiseView(undefined).state).toBe('not_checked');
    expect(premiseView({ status: 'PASS', premise: { status: 'SOMETHING_NEW' } }).tone).toBe('neutral');
  });
});

// ---------------------------------------------------------------------------
describe('evidence rows (E1.2)', () => {
  it('excluded and not-checked rows are labelled as such, never as a mismatch', () => {
    const evidence = [
      { input: '[1, 2]', expected: '[2, 1]', actual: '[2, 1]', passed: true, status: 'passed' },
      { input: '[3, 4]', expected: '[4, 3]', actual: '[3]', passed: false, status: 'failed' },
      { input: '{}', expected: null, actual: null, passed: false, status: 'excluded',
        note: 'not compared: malformed reference input, not run' },
      { input: '[5]', expected: '5', actual: '[5]', passed: false, status: 'not_checked',
        note: 'listed test not checked: ambiguous' },
      { input: '[6]', expected: '6', actual: '7', passed: false },             // recorded before `status` existed
    ];
    render(<VerificationPanel engine="ps8" tag="A" title="Answer" testId="ev" view={{ evidence, tone: 'neutral' }} />);
    const cells = [...screen.getByTestId('ev').querySelectorAll('tbody tr td:last-child')];
    expect(cells.map((c) => c.textContent.split(' · ')[0])).toEqual(['match', 'mismatch', 'excluded', 'not checked', 'mismatch']);
    expect(cells.map((c) => c.className)).toEqual(['ok', 'bad', 'skip', 'skip', 'bad']);
  });
});
