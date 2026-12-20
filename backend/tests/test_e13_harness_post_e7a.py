"""Post-E7a regression check for the frozen E1.3 harness (scripts/e13_eval.py).

The frozen S4 test `test_harness_runs_in_tests_touch_neither_frozen_inputs_nor_the_repo_runs_dir`
asserts that docs/e13_eval/runs does not exist - true before E7a, false ever since E7a created it.
That frozen test is kept unchanged (see docs/e13_eval/LABEL_CORRECTIONS.md). This test checks the
property that still matters after E7a: a harness run inside the tests leaves the frozen inputs AND
every file of the real runs directory exactly as they were.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest

from .conftest import REPO_ROOT

HARNESS = REPO_ROOT / "scripts" / "e13_eval.py"
pytestmark = pytest.mark.skipif(not HARNESS.exists(), reason="E1.3 harness not present in this checkout")


def _load():
    spec = importlib.util.spec_from_file_location("e13_eval_post_e7a", HARNESS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tree(root: Path) -> dict[str, str]:
    """Relative path -> sha256 of every file under root (empty if root is absent)."""
    if not root.exists():
        return {}
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_harness_test_runs_leave_frozen_inputs_and_the_real_runs_dir_untouched(tmp_path):
    H = _load()
    inputs_before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in H.E.glob("*.json")}
    runs_before = _tree(H.E / "runs")

    def verify(item):
        return {"status": "UNVERIFIABLE", "answer_validation": {"status": "UNVERIFIABLE", "evidence": [{"input": "x"}]}}

    run_dir = H.run_set("E7a", "r1_report", verify=verify, runs_root=tmp_path)

    assert Path(run_dir).is_relative_to(tmp_path)                       # written only under tmp_path
    assert inputs_before == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in H.E.glob("*.json")}
    assert runs_before == _tree(H.E / "runs")                            # no file added, removed or changed
