"""P3-A4 fix_subtopic_coverage: A3-D9 - uncovered subtopics are reported."""

from __future__ import annotations

from backend.app.ps8 import assessment as A

from .test_assessment import RoutingFake, request


def test_more_subtopics_than_slots_are_reported(temp_data_dir):
    asmt, _ = A.generate_assessment(request(total_questions=2, question_types=["mcq"],
                                            subtopics=["S1", "S2", "S3", "S4"]), client=RoutingFake())
    assert [q.tags.subtopic for q in asmt.questions] == ["S1", "S2"]
    assert asmt.summary.uncovered_subtopics == ["S3", "S4"]


def test_subtopic_lost_to_shortfall_is_reported(temp_data_dir):
    bad = '{"question": "no blank here at all", "answer_key": "x"}'
    fake = RoutingFake(scripted={"fill_in_blank": [bad] * 3})
    asmt, _ = A.generate_assessment(request(total_questions=2, question_types=["mcq", "fill_in_blank"],
                                            subtopics=["Stacks", "Queues"]), client=fake)
    assert len(asmt.summary.shortfall) == 1
    covered = {q.tags.subtopic for q in asmt.questions}
    assert asmt.summary.uncovered_subtopics == [s for s in ["Stacks", "Queues"] if s not in covered]
    assert len(asmt.summary.uncovered_subtopics) == 1


def test_all_covered_or_none_requested_is_empty(temp_data_dir):
    asmt, _ = A.generate_assessment(request(total_questions=4, subtopics=["S1", "S2"]), client=RoutingFake())
    assert asmt.summary.uncovered_subtopics == []
    asmt, _ = A.generate_assessment(request(total_questions=2), client=RoutingFake())
    assert asmt.summary.uncovered_subtopics == []
