"""Checks that .github/workflows/tests.yml stays consistent with tests/."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"


def _load():
    assert WORKFLOW.is_file(), f"missing {WORKFLOW}"
    return yaml.safe_load(WORKFLOW.read_text())


def _steps(doc):
    jobs = doc.get("jobs") or {}
    assert "test" in jobs, "workflow has no 'test' job"
    return jobs["test"].get("steps") or []


def _run_step(doc):
    for step in _steps(doc):
        if "test_*.py" in (step.get("run") or ""):
            return step["run"]
    raise AssertionError("no step runs tests/test_*.py")


def test_triggers():
    doc = _load()
    on = doc.get("on", doc.get(True))
    assert on is not None, "workflow has no triggers"
    assert "pull_request" in on
    assert "push" in on
    assert on["push"]["branches"] == ["master"]


def test_runs_each_file_and_fails_at_end():
    run = _run_step(_load())
    assert re.search(r"for\s+\w+\s+in\s+tests/test_\*\.py", run)
    assert "python -m pytest" in run
    assert "exit 1" in run or "exit $fail" in run or 'exit "$fail"' in run
    assert "set -e" not in run


def test_script_style_files_are_listed():
    run = _run_step(_load())
    m = re.search(r'SCRIPT_STYLE="([^"]*)"', run)
    assert m, "no SCRIPT_STYLE= line in the run step"
    listed = set(m.group(1).split())
    actual = {
        f"tests/{p.name}"
        for p in (ROOT / "tests").glob("test_*.py")
        if "def test_" not in p.read_text()
    }
    assert listed == actual
    assert actual == {"tests/test_nutrition.py", "tests/test_translation_e2e.py"}


def test_no_secrets():
    _load()
    text = WORKFLOW.read_text()
    assert "secrets." not in text
    assert not re.search(r"(?im)^\s*\w*(key|token|secret|password)\w*\s*:", text)


def test_installs_dependencies():
    steps = _steps(_load())
    assert any("actions/setup-python" in (s.get("uses") or "") for s in steps)
    pips = [s["run"] for s in steps if "pip install" in (s.get("run") or "")]
    assert any("requirements.txt" in r and "pytest" in r for r in pips)
