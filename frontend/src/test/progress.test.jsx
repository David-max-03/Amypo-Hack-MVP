/**
 * Phase 3 M2: the progress card names the step the backend says is running.
 *
 * Each job here is shaped exactly as `progressView` builds it from GET /jobs/{id}:
 * the stage, the totals, and the backend's `current` event fields.
 */
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import PipelineProgress from '../components/PipelineProgress.jsx';
import { progressView } from '../pages/Generate.jsx';

function showing(stage, current = {}, { total = 3, done = 0 } = {}) {
  const job = progressView({
    current_stage: stage, requested_count: total, generated_count: done, results: [],
    current: { variation: 2, attempt: 1, ...current },
  });
  render(<PipelineProgress active elapsed={12} job={job} />);
  return screen.getByTestId('progress');
}
// What the card says is happening now - the live line and its reason, not the static footer.
const live = (card) => [card.querySelector('.progress-now'), card.querySelector('.progress-reason')]
  .filter(Boolean).map((el) => el.textContent).join(' ');

describe('progress stages (M2)', () => {
  it('PS8 validation', () => {
    expect(showing('validating')).toHaveTextContent('Validating variation 2 · PS8 structure');
  });

  it('PS2 verification', () => {
    expect(showing('verifying')).toHaveTextContent('Verifying variation 2 · PS2 grounding');
  });

  it('the answer check, which includes the premise', () => {
    expect(showing('checking_answer')).toHaveTextContent('Checking the answer to variation 2 · premise & answer');
  });

  it('a re-check after a retry names the attempt', () => {
    expect(showing('validating', { attempt: 2 })).toHaveTextContent('Validating variation 2 · PS8 structure · attempt 2');
  });

  it('an answer repair says the question was kept - never "Regenerating"', () => {
    const card = showing('repairing_answer', { attempt: 2, reason: 'answer failed verification: fails 2 of 10 test inputs' });
    expect(card).toHaveTextContent('Repairing the answer to variation 2 · attempt 2');
    expect(card).toHaveTextContent('Question kept. Previous answer rejected: answer failed verification: fails 2 of 10 test inputs');
    expect(live(card)).not.toMatch(/regenerat/i);
  });

  it('a question regeneration is still reported as one', () => {
    const card = showing('regenerating', { attempt: 2, reason: 'PS2 verdict misleading' });
    expect(card).toHaveTextContent('Regenerating variation 2 · attempt 2');
    expect(card).toHaveTextContent('Previous attempt rejected: PS2 verdict misleading');
  });

  it('decided no longer claims the next variation is being validated', () => {
    expect(showing('decided', {}, { total: 3, done: 2 })).toHaveTextContent('Variation 2 decided — starting the next');
  });

  it('the last decision does not promise a next variation', () => {
    expect(showing('decided', { variation: 3 }, { total: 3, done: 3 })).not.toHaveTextContent(/starting the next|validating/i);
  });

  it('a stage this build does not know is shown neutrally, never guessed at', () => {
    const card = showing('sandbox_warmup');
    expect(card).toHaveTextContent('Working on variation 2');
    expect(live(card)).not.toMatch(/validat|verif|repair|regenerat/i);
  });
});
