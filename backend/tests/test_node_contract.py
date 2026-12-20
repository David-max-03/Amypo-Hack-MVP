"""The question's node contract reaches execution (E1.3 Stage A2, RC2).

The node class a question defines is read from the question (input_format.node_contract),
written by the sandbox from its names alone, and used to build BOTH sides' inputs.
References are stubs: no model is called."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.answers import input_format, validator
from backend.app.answers import reference as refs
from backend.app.answers.sandbox import sandbox
from backend.app.schemas import Candidate

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "e13_questions.json").read_text())
BY_ID = {q["id"]: q for q in FIXTURE["questions"]}
REPLAY = FIXTURE["replay"]

# The 19 R2 questions that define a node class (S6 §5), with what must be read from each.
R2_CONTRACTS = {
    "r2-q_e9de53dc5d": ("Node", "next_node", ("value",)),
    "r2-q_155fe2fe73": ("ListNode", "next", ("val",)),
    "r2-q_bed1d7f109": ("TransactionNode", "next_node", ("timestamp", "details")),
    "r2-q_9bd00baf39": ("Node", "next_node", ("title",)),
    "r2-q_f99ed1735b": ("TaskNode", "next_task", ("task_id",)),
    "r2-q_9d0b543968": ("CommandNode", "next_command", ("command_id",)),
    "r2-q_b6a3571ad8": ("StudentRecord", "next_record", ("student_id", "grade")),
    "r2-q_816f0da0ee": ("PackageNode", "next_package", ("package_id", "destination", "departure_date")),
    "r2-q_39c264db2a": ("AssignmentNode", "next_assignment", ("assignment_id",)),
    "r2-q_f3d14bbe8e": ("OrderNode", "next_order", ("order_id", "order_date")),
    "r2-q_b5812e25e2": ("ViewingRecordNode", "next_record", ("user_id", "show_id", "timestamp")),
    "r2-q_aca8047949": ("TransactionNode", "next_transaction", ("transaction_id", "amount")),
    "r2-q_a16f0ae268": ("StudentNode", "next_student", ("student_id",)),
    "r2-q_1dc3dff7b8": ("SongNode", "next_song", ("song_id", "duration")),
    "r2-q_1f5b130ffc": ("BookNode", "next_book", ("title", "author")),
    "r2-q_2c6be3df43": ("BookNode", "next_book", ("book_id",)),
    "r2-q_a073372d5a": ("BorrowingHistoryNode", "next_entry", ("book_id", "borrow_date")),
    "r2-q_3ada2b2aae": ("ReviewNode", "next_review", ("review_id", "customer_name", "review_text")),
    "r2-q_fe871f3edd": ("PostNode", "next_post", ("content", "likes")),
}


class StubReference:
    model = None

    def __init__(self, first: dict, second: dict | None = None) -> None:
        self.first, self.second = first, second or first

    def generate(self, prompt, *, temperature=None, **_):
        return json.dumps(self.second if temperature == 0.6 else self.first)


@pytest.fixture(autouse=True)
def _fresh_cache():
    refs.clear_cache()
    yield
    refs.clear_cache()


def _cand(question: str, answer: str) -> Candidate:
    return Candidate(id="c1", question=question, answer_key=answer, domain="programming", topic="t",
                     difficulty="medium", question_type="coding", learning_objective="o",
                     variation_strategy="scenario")


# ======================================================================
# Reading the contract from the question (no execution)
# ======================================================================
@pytest.mark.parametrize("qid", sorted(R2_CONTRACTS))
def test_every_r2_node_class_is_read(qid):
    contract = input_format.node_contract(BY_ID[qid]["question"])
    name, pointer, fields = R2_CONTRACTS[qid]
    assert contract is not None
    assert (contract.class_name, contract.pointer, contract.payload_fields) == (name, pointer, fields)
    assert [p.name for p in contract.params] == list(fields) + [pointer]


def test_exactly_the_19_r2_questions_have_a_contract():
    r2 = [q for q in FIXTURE["questions"] if q["dataset"] == "R2"]
    assert len(r2) == 43
    assert {q["id"] for q in r2 if input_format.node_contract(q["question"])} == set(R2_CONTRACTS)


def test_a_class_without_a_link_is_no_contract():
    assert input_format.node_contract(BY_ID["r1-main-data_structures-3"]["question"]) is None   # class Stack


@pytest.mark.parametrize("question", [
    "Reverse the list.",
    # Two parameters look like links.
    "class N: def __init__(self, v, next_a=None, next_b=None): self.v = v",
    # The link has no None default.
    "class N: def __init__(self, v, next_node): self.v = v",
    # A default that is not a literal is never carried over.
    "```python\nclass N:\n    def __init__(self, v=make(), next=None):\n        self.v = v\n        self.next = next\n```",
    # Two different node classes.
    "class A: def __init__(self, x, next=None): self.x = x. class B: def __init__(self, y, next=None): self.y = y.",
    # Only a link, no value.
    "class N: def __init__(self, next=None): self.next = next",
])
def test_no_contract(question):
    assert input_format.node_contract(question) is None


def test_the_attribute_a_parameter_is_stored_in_is_kept():
    q = ("```python\nclass Item:\n    def __init__(self, data, next_item=None):\n        self.payload = data\n"
         "        self.link_to = next_item\n```")
    c = input_format.node_contract(q)
    assert (c.class_name, c.pointer, c.pointer_param, c.payload_fields) == ("Item", "link_to", "next_item", ("payload",))
    assert c.job() == {"class_name": "Item", "pointer": "link_to", "pointer_param": "next_item",
                       "payload_fields": ["payload"],
                       "params": [{"name": "data", "attr": "payload"},
                                  {"name": "next_item", "attr": "link_to", "default": None}]}


def test_the_reference_instruction_is_unchanged_by_a_contract():
    # Requests must stay byte-identical: the contract never reaches a prompt.
    fmt = input_format.resolve(BY_ID["r2-q_f99ed1735b"]["question"])
    rules = input_format.instruction(fmt, ["head"])
    assert "follows .next" in rules and "next_task" not in rules and "TaskNode" not in rules


# ======================================================================
# Execution with a contract (sandbox)
# ======================================================================
TASK_Q = ("Each task is a node in a singly linked list. Assume each task node is defined as follows: "
          "`class TaskNode: def __init__(self, task_id, next_task=None): self.task_id = task_id, "
          "self.next_task = next_task`. Write reverse_tasks(head) that returns the head of a new reversed list.")
TASK_CONTRACT = input_format.node_contract(TASK_Q).job()
COPYING_ANSWER = ("def reverse_tasks(head):\n    new = None\n    while head:\n"
                  "        new = TaskNode(head.task_id, new)\n        head = head.next_task\n    return new")
REF_WITH_CLASS = ("class TaskNode:\n    def __init__(self, task_id, next_task=None):\n        self.task_id = task_id\n"
                  "        self.next_task = next_task\n\n" + COPYING_ANSWER)
TASK_INPUTS = [[{"linked_list": []}], [{"linked_list": [1]}], [{"linked_list": [1, 2, 3]}],
               [{"linked_list": [{"task_id": 4}, {"task_id": 5}]}], [{"linked_list": [7, 8, 9, 10]}]]


def _run(candidate: str, reference: str | None, cases: list, contract: dict | None = TASK_CONTRACT, entry="reverse_tasks"):
    job = {"mode": "python", "entry": entry, "candidate": candidate, "cases": [{"args": c} for c in cases]}
    if reference is not None:
        job["reference"] = reference
    if contract is not None:
        job["contract"] = contract
    out = sandbox.run(job)
    assert out["ok"], out
    return out["result"]


@pytest.mark.sandbox
class TestRunner:
    def test_both_sides_get_the_questions_node_type(self):
        res = _run(COPYING_ANSWER, REF_WITH_CLASS, TASK_INPUTS)
        for side in ("candidate", "reference"):
            rows = res[side]["results"]
            assert all(r["ok"] for r in rows), rows
            assert [r["node_source"] for r in rows] == ["contract"] * len(TASK_INPUTS)
        assert [r["value"] for r in res["candidate"]["results"]] == [r["value"] for r in res["reference"]["results"]]

    def test_a_reference_without_the_class_gets_the_same_node_type(self):
        res = _run(COPYING_ANSWER, COPYING_ANSWER, TASK_INPUTS)
        assert all(r["ok"] and r["node_source"] == "contract" for r in res["reference"]["results"])

    def test_next_task_chains_are_normalised_as_linked_lists(self):
        res = _run(COPYING_ANSWER, None, TASK_INPUTS)
        values = [r["value"] for r in res["candidate"]["results"]]
        assert values == [None, {"__linked_list__": [1]}, {"__linked_list__": [3, 2, 1]},
                          {"__linked_list__": [5, 4]}, {"__linked_list__": [10, 9, 8, 7]}]
        assert res["candidate"]["results"][2]["args_before"] == [{"__linked_list__": [1, 2, 3]}]

    def test_an_annotation_with_the_questions_class_loads(self):
        q = BY_ID["r2-q_9d0b543968"]["question"]
        contract = input_format.node_contract(q).job()
        answer = ("def reverse_command_queue(head: CommandNode) -> CommandNode:\n    new = None\n    while head:\n"
                  "        new = CommandNode(head.command_id, new)\n        head = head.next_command\n    return new")
        res = _run(answer, None, [[{"linked_list": [1, 2]}]], contract, entry="reverse_command_queue")
        row = res["candidate"]["results"][0]
        assert row["ok"] and row["value"] == {"__linked_list__": [2, 1]} and row["node_source"] == "contract"

    def test_multi_field_values_are_mapped_onto_the_fields(self):
        contract = input_format.node_contract(BY_ID["r2-q_bed1d7f109"]["question"]).job()
        ident = "def ident(node):\n    return node"
        res = _run(ident, None, [
            [{"linked_list": [{"timestamp": 1, "details": "a"}, {"details": "b", "timestamp": 2}]}],
            [{"linked_list": [[3, "c"]]}],
            [{"linked_list": [4]}],
            [{"linked_list": [{"timestamp": 5, "unknown": 1}]}],
        ], contract, entry="ident")
        rows = res["candidate"]["results"]
        assert rows[0]["value"] == {"__linked_list__": [{"timestamp": 1, "details": "a"}, {"timestamp": 2, "details": "b"}]}
        assert rows[1]["value"] == {"__linked_list__": [{"timestamp": 3, "details": "c"}]}
        assert rows[2]["value"] == {"__linked_list__": [{"timestamp": 4, "details": None}]}
        assert "build_error" in rows[3] and "unknown" in rows[3]["build_error"]

    def test_a_redefinition_with_another_link_is_reported(self):
        other = ("class TaskNode:\n    def __init__(self, task_id, next=None):\n        self.task_id = task_id\n"
                 "        self.next = next\n\ndef reverse_tasks(head):\n    return head")
        res = _run(other, None, TASK_INPUTS)
        assert "contract_conflict" in res["candidate"] and "'next_task'" in res["candidate"]["contract_conflict"]

    def test_without_a_contract_nothing_changes_and_listnode_is_never_injected(self):
        res = _run("def f(head):\n    return ListNode(1)", None, [[{"linked_list": [1]}]], None, entry="f")
        row = res["candidate"]["results"][0]
        assert row["error"].startswith("NameError") and row["node_source"] == "harness"


@pytest.mark.sandbox
class TestVerdicts:
    def _check(self, question, answer, reference_code, inputs=TASK_INPUTS, second=None):
        ref = {"reference_code": reference_code, "inputs": inputs}
        return validator.validate_python(_cand(question, answer), StubReference(ref, second))

    def test_a_correct_answer_relying_on_the_questions_class_passes(self):
        r = self._check(TASK_Q, COPYING_ANSWER, REF_WITH_CLASS)
        assert r.status == "PASS", r.failure_reason
        assert r.tests_run == len(TASK_INPUTS)

    def test_a_redefinition_with_another_link_is_unverifiable_never_fail(self):
        other = ("class TaskNode:\n    def __init__(self, task_id, next=None):\n        self.task_id = task_id\n"
                 "        self.next = next\n\ndef reverse_tasks(head):\n    new = None\n    while head:\n"
                 "        new = TaskNode(head.task_id, new)\n        head = head.next\n    return new")
        r = self._check(TASK_Q, other, REF_WITH_CLASS)
        assert r.status == "UNVERIFIABLE" and "neither passed nor failed" in r.failure_reason

    def test_a_reference_redefining_the_class_differently_is_replaced_never_used(self):
        bad_ref = ("class TaskNode:\n    def __init__(self, task_id, next=None):\n        self.task_id = task_id\n"
                   "        self.next = next\n\ndef reverse_tasks(head):\n    return head")
        r = self._check(TASK_Q, COPYING_ANSWER, bad_ref)
        assert r.status == "UNVERIFIABLE" and "the question defines" in r.failure_reason

    def test_an_answer_using_an_undefined_listnode_still_fails_with_a_contract(self):
        answer = ("def reverse_tasks(head):\n    new = None\n    while head:\n"
                  "        new = ListNode(head.task_id, new)\n        head = head.next_task\n    return new")
        r = self._check(TASK_Q, answer, REF_WITH_CLASS)
        assert r.status == "FAIL" and "`ListNode`" in r.failure_reason

    # ---- no contract -----------------------------------------------------------
    NO_CLASS_Q = ("Each node contains a task ID and a reference to the next task. Write reverse_tasks(head) "
                  "that reverses the singly linked list and returns the new head.")

    def test_an_answer_expecting_fields_on_the_harness_listnode_is_never_failed(self):
        answer = ("def reverse_tasks(head):\n    prev = None\n    while head:\n        nxt = head.next_task\n"
                  "        head.next_task = prev\n        prev, head = head, nxt\n    return prev")
        ref = ("def reverse_tasks(head):\n    prev = None\n    while head:\n        nxt = head.next\n"
               "        head.next = prev\n        prev, head = head, nxt\n    return prev")
        r = self._check(self.NO_CLASS_Q, answer, ref)
        assert r.status == "UNVERIFIABLE", r.failure_reason
        assert any("expects node fields the question does not define" in (e.get("reason") or "") for e in r.evidence)

    def test_a_bug_in_the_answers_own_node_class_still_fails(self):
        answer = ("class Node:\n    def __init__(self, value, next_node=None):\n        self.value = value\n"
                  "        self.next_node = next_node\n\ndef reverse_tasks(head):\n    prev = None\n    while head:\n"
                  "        nxt = head.next\n        head.next = prev\n        prev, head = head, nxt\n    return prev")
        ref = ("def reverse_tasks(head):\n    prev = None\n    while head:\n        nxt = head.next\n"
               "        head.next = prev\n        prev, head = head, nxt\n    return prev")
        r = self._check(self.NO_CLASS_Q, answer, ref)
        assert r.status == "FAIL" and "AttributeError" in r.failure_reason

    def test_an_undefined_listnode_without_a_contract_still_fails(self):
        answer = ("def reverse_tasks(head):\n    new = None\n    while head:\n"
                  "        new = ListNode(head.val, new)\n        head = head.next\n    return new")
        ref = ("def reverse_tasks(head):\n    prev = None\n    while head:\n        nxt = head.next\n"
               "        head.next = prev\n        prev, head = head, nxt\n    return prev")
        r = self._check(self.NO_CLASS_Q, answer, ref)
        assert r.status == "FAIL" and "`ListNode`" in r.failure_reason

    def test_a_question_class_that_cannot_be_read_is_unverifiable_not_a_load_failure(self):
        q = BY_ID["r2-q_c6e5806c04"]["question"]          # "represented by a class `Email`", no constructor
        assert input_format.node_contract(q) is None
        answer = "def reverse_emails(head: Email) -> Email:\n    return head"
        r = self._check(q, answer, "def reverse_emails(head):\n    return head")
        assert r.status == "UNVERIFIABLE" and "`Email`" in r.failure_reason

    # ---- the real E7a texts ------------------------------------------------------
    @pytest.mark.parametrize("qid", ["r2-q_e9de53dc5d", "r2-q_bed1d7f109"])
    def test_the_e7a_spurious_fails_are_not_failed(self, qid):
        case = REPLAY[qid]
        assert case["label"] == "correct"
        r = validator.validate_python(_cand(case["question"], case["answer_key"]), StubReference(case["reference"]))
        assert r.status != "FAIL", r.failure_reason
        assert r.status == "PASS", r.failure_reason

    def test_the_e7a_in_place_answer_to_a_preserve_question_fails_on_the_requirement(self):
        case = REPLAY["r2-q_f99ed1735b"]
        assert case["reason_group"] == "mutation"
        r = validator.validate_python(_cand(case["question"], case["answer_key"]), StubReference(case["reference"]))
        assert r.status == "FAIL" and "the input to stay unchanged" in r.failure_reason
