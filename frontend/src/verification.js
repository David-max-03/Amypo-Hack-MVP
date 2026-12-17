/**
 * Display state for the answer check, the question-premise check and the regeneration
 * history - read only from what the backend recorded (`answer_validation`,
 * `answer_validation.premise`, `regeneration_history`).
 *
 * Nothing here decides anything. The overall PASS / REVIEW / REJECT is always the
 * backend's `decision`; these helpers only say which recorded check explains it.
 * Absent data is never shown as passed: it is "not checked".
 */

const METHOD = {
  execution: 'Executed in the sandbox',
  sql: 'Run against SQLite datasets',
  math: 'Independent SymPy calculation',
  grounding: 'Statements checked against the reference corpus',
  premise: 'Not run: the question premise was false',
  none: 'No checker',
};

/** Why the answer passed, in the checker's own terms. */
function passSummary(av) {
  if (av.method === 'execution') return `Passed ${av.tests_passed}/${av.tests_run} executed test inputs`;
  if (av.method === 'sql') return `Returned the expected rows on ${av.tests_passed}/${av.tests_run} datasets`;
  if (av.method === 'math') return 'Matches an independent calculation';
  if (av.method === 'grounding') return 'Every statement is confirmed by the reference corpus';
  return 'Verified';
}

const NOT_CHECKED = (summary) => ({ state: 'not_checked', label: 'Not checked', tone: 'neutral', summary, details: [], evidence: [] });

/**
 * The answer check. `tone` is pass | reject | review | neutral; `state` names the status.
 */
export function answerView(av, { demo = false } = {}) {
  if (!av) {
    return NOT_CHECKED(demo
      ? 'Answer verification is off in Demo Mode, so this answer was not checked.'
      : 'No answer check was recorded for this candidate.');
  }
  const details = [];
  if (av.method && METHOD[av.method] && av.status !== 'SKIPPED') {
    details.push(['Method', METHOD[av.method] + (av.language ? ` · ${av.language}` : '')]);
  }
  if (av.tests_run) {
    details.push(av.method === 'grounding'
      ? ['Statements', `${av.tests_passed} of ${av.tests_run} confirmed by the corpus`]
      : ['Tests', `${av.tests_passed} passed · ${av.tests_failed} failed of ${av.tests_run}`]);
  }
  if (av.timeouts) details.push(['Timeouts', String(av.timeouts)]);
  if (av.supplied_test_cases_checked) {
    details.push(['Listed test cases', `${av.supplied_test_cases_checked} checked · ${av.supplied_test_cases_wrong} wrong`]);
  }
  if (av.reference_agreement) details.push(['Expected results from', av.reference_agreement]);
  const evidence = av.evidence || [];

  if (av.status === 'PASS') return { state: 'PASS', label: 'Verified', tone: 'pass', summary: passSummary(av), details, evidence };
  if (av.status === 'FAIL') {
    return { state: 'FAIL', label: 'Failed', tone: 'reject', summary: av.failure_reason || 'The answer failed verification.', details, evidence };
  }
  if (av.status === 'UNVERIFIABLE') {
    return { state: 'UNVERIFIABLE', label: 'Could not verify', tone: 'review', summary: av.failure_reason || 'The answer could not be verified.', details, evidence };
  }
  if (av.status === 'SKIPPED') {
    return {
      ...NOT_CHECKED(av.method === 'premise'
        ? 'Not checked: the question claims its material is wrong, but that material is correct.'
        : `Not checked: ${av.failure_reason || 'the question failed validation first.'}`),
      state: 'SKIPPED',
    };
  }
  return { state: 'unknown', label: 'Unknown', tone: 'neutral', summary: `Unrecognised status "${av.status}".`, details, evidence };
}

/**
 * The question's premise ("this code has a bug"). A missing premise means "no defect
 * claimed" only when the premise check actually ran; otherwise it was not checked.
 */
export function premiseView(av, { demo = false } = {}) {
  if (!av) {
    return NOT_CHECKED(demo ? 'Premise checks are off in Demo Mode.' : 'No premise check was recorded for this candidate.');
  }
  const p = av.premise;
  if (!p && av.status === 'SKIPPED' && av.method !== 'premise') {
    return NOT_CHECKED('Not checked: the question failed validation first.');
  }
  if (!p || p.status === 'NOT_APPLICABLE') {
    return {
      state: 'NOT_APPLICABLE', label: 'No defect claimed', tone: 'neutral',
      summary: 'The question does not claim that the material it gives is wrong, so there was nothing to check.',
      details: [], evidence: [],
    };
  }
  const details = [];
  if (p.claim) details.push(['Claim', `“${p.claim}”`]);
  if (p.artifact_kind) {
    details.push(['Material', p.artifact_kind === 'math' ? 'stated result' : p.artifact_kind === 'sql' ? 'SQL query' : 'code']);
  }
  if (p.tests_run) details.push(['Checks', `${p.tests_passed} of ${p.tests_run} matched the reference`]);
  const evidence = p.evidence || [];
  if (p.status === 'FALSE') {
    return {
      state: 'FALSE', label: 'Premise false', tone: 'reject',
      summary: 'The material the question calls wrong is actually correct, so the question itself is defective.',
      reason: p.reason, details, evidence,
    };
  }
  if (p.status === 'TRUE') {
    return { state: 'TRUE', label: 'Defect confirmed', tone: 'pass', summary: p.reason || 'The defect the question claims is real.', details, evidence };
  }
  if (p.status === 'UNVERIFIABLE') {
    return { state: 'UNVERIFIABLE', label: 'Could not establish', tone: 'review', summary: p.reason || 'The claimed defect could not be checked.', details, evidence };
  }
  return { state: 'unknown', label: 'Unknown', tone: 'neutral', summary: `Unrecognised premise status "${p.status}".`, details, evidence };
}

/**
 * What one rejected attempt led to, from the backend's recorded `action`.
 * Records from before actions were recorded are question regenerations.
 */
export function historyView(h) {
  const action = h?.action || 'regenerate question';
  if (action === 'repair answer') {
    return {
      kind: 'answer_repair', title: 'Answer repaired — question kept', questionLabel: 'Question (unchanged)',
      cause: h.answer_failure ? `Answer check: ${h.answer_failure}` : null,
    };
  }
  if (action === 'regenerate question (false premise)') {
    return {
      kind: 'question_regen_premise', title: 'Question regenerated — its premise was false', questionLabel: 'Rejected question',
      cause: 'The question claimed a defect in material that was actually correct.',
    };
  }
  return {
    kind: 'question_regen', title: 'Question regenerated', questionLabel: 'Rejected question',
    cause: h?.answer_status === 'FAIL' && h.answer_failure ? `Answer check: ${h.answer_failure}` : null,
  };
}

/** The actions the pipeline records (pipeline.py). Anything else is not recognised. */
const KNOWN_ACTIONS = {
  'repair answer': 'answer_repair',
  'regenerate question': 'question_regen',
  'regenerate question (false premise)': 'question_regen',
};

/**
 * The card's retry chip, from the recorded history actions - never from the decision.
 * Answer repairs keep the question; regenerations replace it. An action this build does
 * not know is never guessed at: the chip falls back to a plain "Retried", because
 * claiming the wrong one would be exactly the error this panel exists to prevent.
 */
export function attemptsLabel(history) {
  const records = history || [];
  if (!records.length) return { label: 'Retried', title: 'Earlier attempts were not recorded' };
  // A record with no action predates the field; those were question regenerations.
  const kinds = records.map((h) => (h?.action == null ? 'question_regen' : KNOWN_ACTIONS[h.action] || 'unknown'));
  if (kinds.includes('unknown')) {
    return { label: 'Retried', title: 'The recorded retry actions were not recognised' };
  }
  const repairs = kinds.filter((k) => k === 'answer_repair').length;
  if (repairs === kinds.length) return { label: 'Answer repaired', title: 'The answer was repaired; the question was kept' };
  if (repairs === 0) return { label: 'Question regenerated', title: 'The question was regenerated from the rejection reasons' };
  return { label: 'Regenerated & repaired', title: 'The question was regenerated and the answer repaired' };
}

/**
 * A one-line explanation of the backend's decision, naming the recorded check behind
 * it. The tone is ALWAYS the decision itself; this never says "passed" for a candidate
 * the backend did not PASS.
 */
export function decisionSummary(record) {
  const decision = record?.decision || 'REVIEW';
  const av = record?.answer_validation;
  const p = av?.premise;
  const sv = record?.structural_validation;
  if (decision === 'PASS') return [decision, av?.status === 'PASS' ? 'Passed every check' : 'Passed — answer not verified'];
  let cause = 'Needs a human decision';
  if (p?.status === 'FALSE') cause = 'Question premise is false';
  else if (sv && sv.passed === false) cause = 'Question failed PS8';
  else if (p?.status === 'UNVERIFIABLE') cause = 'Premise could not be established';
  else if (av?.status === 'FAIL') cause = 'Answer failed verification';
  else if (av?.status === 'UNVERIFIABLE') cause = 'Answer could not be verified';
  else if (record?.reliability_verification && record.reliability_verification.verdict !== 'trustworthy') cause = 'PS2 could not confirm it';
  return [decision, decision === 'REJECT' ? `Rejected: ${cause.charAt(0).toLowerCase()}${cause.slice(1)}` : cause];
}

/**
 * The Question Bank's verification label. Only a recorded answer PASS earns
 * "Answer verified"; records saved before answer checks existed are legacy.
 */
export function bankVerification(record) {
  if (/human|approved/i.test(record?.validation_status || '')) return { label: 'Approved by reviewer', tone: 'human' };
  const status = record?.answer_validation?.status;
  if (status === 'PASS') return { label: 'Answer verified', tone: 'ok' };
  if (status) return { label: 'Answer not verified', tone: 'warn' };
  return { label: 'Not answer-verified (legacy)', tone: 'legacy' };
}

/**
 * Review Queue triage: why a REVIEW item is waiting, grouped so a reviewer can work
 * through one kind of problem at a time. Read only from what the backend recorded:
 * the answer and premise statuses, the PS2 verdict, and the reason strings the
 * decision engine and PS8 wrote. It labels reasons; it never re-decides anything.
 * Listed in triage order: the first category an item has is its primary reason.
 */
export const REVIEW_CATEGORIES = [
  { key: 'answer', label: 'Answer unverified', hint: 'The answer could not be executed or confirmed' },
  { key: 'premise', label: 'Premise unverified', hint: 'A "find the error" premise could not be checked' },
  { key: 'similar', label: 'Too similar', hint: 'Near-duplicate of the seed, the bank or another variation' },
  { key: 'offtarget', label: 'Off target', hint: 'Wrong solution method, or drifted from the learning objective' },
  { key: 'corpus', label: "Corpus can't confirm", hint: 'PS2 found no evidence either way in the reference corpus' },
  { key: 'borderline', label: 'Borderline score', hint: 'PS2 reliability between the review floor and the pass threshold' },
  { key: 'retry', label: 'Retry limit reached', hint: 'Still failing after the maximum regeneration attempts' },
  { key: 'other', label: 'Other', hint: 'A reason this build does not group' },
];

const REASON_PATTERNS = [
  ['similar', /similarity too high|paraphrase|duplicate/i],
  ['offtarget', /method mismatch|method not required|drifted|learning objective|objective changed/i],
  ['corpus', /'unverifiable'|no evidence either way/i],
  ['borderline', /between the review floor/i],
  ['retry', /maximum of \d+ regeneration/i],
];

export function reviewCategories(item) {
  const found = new Set();
  const av = item?.answer_validation;
  if (av && av.status && av.status !== 'PASS' && av.status !== 'SKIPPED') found.add('answer');
  if (av?.premise?.status === 'UNVERIFIABLE' || av?.premise?.status === 'FALSE') found.add('premise');
  // Review-queue items and stored reports record the same facts under different keys.
  if ((item?.verdict ?? item?.reliability_verification?.verdict) === 'unverifiable') found.add('corpus');
  const reasons = [
    ...(item?.review_reasons || []), ...(item?.structural_reasons || []),
    ...(item?.decision_reasons || []), ...(item?.structural_validation?.reasons || []),
  ];
  for (const r of reasons) {
    for (const [key, re] of REASON_PATTERNS) if (re.test(r)) found.add(key);
  }
  if (!found.size) found.add('other');
  return REVIEW_CATEGORIES.map((c) => c.key).filter((k) => found.has(k));
}
