"""Schema tests for alr-plan/0.1 and alr-acceptance/0.1 (SPEC section 9, A8)."""

import copy
import importlib.util
import io
import json
from pathlib import Path

import pytest

OPENALR_ROOT = Path(__file__).resolve().parent.parent

_spec = importlib.util.spec_from_file_location(
    "openalr_validate", OPENALR_ROOT / "tools" / "validate.py"
)
validate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(validate)


@pytest.fixture(scope="module")
def validators():
    return validate.load_validators(OPENALR_ROOT / "schema")


def _check(doc, validators):
    out = io.StringIO()
    valid, invalid = validate.validate_stream([json.dumps(doc)], validators, out=out)
    return valid == 1 and invalid == 0, out.getvalue()


PLAN = {
    "alr_schema": "alr-plan/0.1",
    "project": "P-1",
    "cost_basis": "api-equivalent",
    "plan_version": 1,
    "issued_at": "2026-10-22T09:00:00Z",
    "issued_by": "owner-1",
    "tasks": [
        {
            "task": "P-1:design",
            "budget_usd": 6.0,
            "planned_start": "2026-10-23",
            "planned_finish": "2026-10-24T17:00:00+02:00",
            "human_baseline": [{"role": "engineer", "hours": 8, "rate_usd": 150}],
            "baseline_method": "estimate",
        },
        {"task": "P-1:build", "budget_usd": 20.0},
    ],
}

ACCEPTANCE = {
    "alr_schema": "alr-acceptance/0.1",
    "project": "P-1",
    "task": "P-1:design",
    "seq": 1,
    "accepted_at": "2026-10-24T18:00:00Z",
    "accepted_by": "reviewer-1",
    "withdrawn": False,
    "grade": 4,
}


def plan(**overrides):
    doc = copy.deepcopy(PLAN)
    doc.update(overrides)
    return doc


def plan_task(index=0, **overrides):
    doc = copy.deepcopy(PLAN)
    doc["tasks"][index].update(overrides)
    for key, value in overrides.items():
        if value is ...:
            del doc["tasks"][index][key]
    return doc


def acceptance(**overrides):
    doc = copy.deepcopy(ACCEPTANCE)
    doc.update(overrides)
    return doc


def test_reference_documents_valid(validators):
    assert _check(PLAN, validators)[0]
    assert _check(ACCEPTANCE, validators)[0]


@pytest.mark.parametrize(
    "doc",
    [
        plan(cost_basis="api_equivalent"),  # the record enum spells it with a hyphen
        plan(cost_basis=None),  # part of the identity, never null
        plan(plan_version=0),
        plan(tasks=[]),
        plan(project="project:P-1 "),
        plan(issued_at="2026-10-22T09:00:00"),  # no offset
        plan_task(budget_usd=-1),
        plan_task(planned_finish=...),  # start without finish
        plan_task(planned_start=..., planned_finish="2026-10-24"),  # finish without start
        plan_task(planned_start="23 Oct 2026"),
        plan_task(planned_start="2026-13-01"),
        plan_task(planned_start="2026-10-32"),
        plan_task(planned_start="2026-10-23T09:00:00"),  # date-time without offset
        plan_task(baseline_method=...),  # baseline without a method
        plan_task(baseline_method=None),
        plan_task(baseline_method="guess"),
        plan_task(human_baseline=[]),  # empty list without a note
        plan_task(human_baseline=[], baseline_note=None),
        plan_task(human_baseline=[], baseline_note=""),
        plan_task(human_baseline=[], baseline_note="  "),
        plan_task(human_baseline=[], baseline_method=None, baseline_note="counted in P-1:build"),
        plan_task(human_baseline=[], baseline_method=..., baseline_note="counted in P-1:build"),
        plan_task(human_baseline=[{"role": "engineer", "hours": 8}]),
        plan_task(human_baseline={"role": "engineer", "hours": 8, "rate_usd": 150}),
        plan_task(change="scope"),  # change on version 1 means nothing
        plan(dropped_tasks=[{"task": "P-1:docs", "change": "scope"}]),  # version 1
        plan(plan_version=2, dropped_tasks=[{"task": "P-1:docs", "change": "schedule"}]),
        plan(plan_version=2, dropped_tasks=[{"task": "P-1:docs"}]),
    ],
    ids=lambda d: json.dumps(d, sort_keys=True)[-80:],
)
def test_invalid_plans_rejected(validators, doc):
    ok, output = _check(doc, validators)
    assert not ok, output


@pytest.mark.parametrize(
    "doc",
    [
        plan_task(change="schedule", **{}) | {"plan_version": 2},
        plan(plan_version=2, dropped_tasks=[{"task": "P-1:docs", "change": "scope"}]),
        plan(cost_basis="metered", reason=None, dropped_tasks=None),
        plan_task(human_baseline=None, baseline_method=None),
        plan_task(human_baseline=..., baseline_method=...),  # omission: not stated
        plan_task(human_baseline=[], baseline_note="counted in P-1:build"),  # stated no human effort
        plan_task(planned_start=None, planned_finish=None),
        plan_task(planned_start="2026-10-23", planned_finish="2026-10-23"),
    ],
)
def test_valid_plans_accepted(validators, doc):
    ok, output = _check(doc, validators)
    assert ok, output


@pytest.mark.parametrize(
    "doc",
    [
        acceptance(seq=0),
        acceptance(withdrawn=None),
        acceptance(grade=0),
        acceptance(grade=6),
        acceptance(withdrawn=True),  # a withdrawal carries no grade
        acceptance(accepted_at="2026-10-24"),
        acceptance(accepted_by=""),
        {k: v for k, v in ACCEPTANCE.items() if k != "withdrawn"},
    ],
    ids=lambda d: json.dumps(d, sort_keys=True)[-60:],
)
def test_invalid_acceptances_rejected(validators, doc):
    ok, output = _check(doc, validators)
    assert not ok, output


def test_withdrawal_without_grade_valid(validators):
    doc = acceptance(withdrawn=True, grade=None, reason="rework")
    assert _check(doc, validators)[0]
    del doc["grade"]
    assert _check(doc, validators)[0]


def _replan_flags(validators, first_task, second_task):
    docs = []
    for version, task in ((1, first_task), (2, second_task)):
        doc = plan(plan_version=version, tasks=[task])
        doc["tasks"][0]["task"] = "P-1:design"
        docs.append(doc)
    out = io.StringIO()
    collected = []
    validate.validate_stream([json.dumps(d) for d in docs], validators, out=out, collect=collected)
    assert out.getvalue() == ""
    flag_out = io.StringIO()
    return validate.check_record_set(collected, out=flag_out), flag_out.getvalue()


BASE = [{"role": "engineer", "hours": 8, "rate_usd": 150}]


def _task(baseline=None, method=None, budget=6.0, **extra):
    task = {"task": "P-1:design", "budget_usd": budget, **extra}
    if baseline is not None:
        task["human_baseline"] = baseline
        task["baseline_method"] = method or "estimate"
    return task


@pytest.mark.parametrize("first_baseline", ["absent", "null"])
def test_first_baseline_under_schedule_is_accepted(validators, first_baseline):
    first = _task(planned_start="2026-10-23", planned_finish="2026-10-24")
    if first_baseline == "null":
        first |= {"human_baseline": None, "baseline_method": None}
    second = _task(BASE, planned_start="2026-10-25", planned_finish="2026-10-26", change="schedule")
    flags, text = _replan_flags(validators, first, second)
    assert flags == 0, text


@pytest.mark.parametrize(
    "second",
    [
        _task([{"role": "engineer", "hours": 9, "rate_usd": 150}], change="schedule"),
        _task([{"role": "engineer", "hours": 8, "rate_usd": 160}], change="schedule"),
        _task(BASE, method="quote", change="schedule"),
        _task(BASE, budget=7.0, change="schedule"),
    ],
    ids=["hours", "rate", "method", "budget"],
)
def test_changed_baseline_or_budget_under_schedule_is_flagged(validators, second):
    flags, text = _replan_flags(validators, _task(BASE), second)
    assert flags == 1 and "replan" in text, text


def test_pure_first_baseline_under_schedule_without_date_move_is_accepted(validators):
    """No money moved, so `schedule` holds even though no date moved."""
    first = _task(planned_start="2026-10-23", planned_finish="2026-10-24")
    second = _task(BASE, planned_start="2026-10-23", planned_finish="2026-10-24",
                   change="schedule")
    flags, text = _replan_flags(validators, first, second)
    assert flags == 0, text


def test_first_baseline_with_re_estimate_and_unchanged_baseline_not_flagged(validators):
    flags, text = _replan_flags(validators, _task(), _task(BASE, change="re_estimate"))
    assert flags == 0, text
    flags, text = _replan_flags(validators, _task(BASE), _task(BASE, change="schedule"))
    assert flags == 0, text


def test_no_human_effort_example_is_valid(validators):
    docs = json.loads((OPENALR_ROOT / "examples" / "plan-no-human-effort.json").read_text())
    for doc in docs:
        assert _check(doc, validators)[0]
    tasks = {t["task"]: t for t in docs[0]["tasks"]}
    assert tasks["ACME-2026-16:orchestration"]["human_baseline"] == []
    assert "human_baseline" not in tasks["ACME-2026-16:docs"]


NOTE = {"baseline_note": "counted in P-1:build"}


@pytest.mark.parametrize("first", ["absent", "null"])
def test_first_statement_as_empty_list_under_schedule_is_accepted(validators, first):
    old = _task()
    if first == "null":
        old |= {"human_baseline": None, "baseline_method": None}
    flags, text = _replan_flags(validators, old, _task([], change="schedule", **NOTE))
    assert flags == 0, text


@pytest.mark.parametrize(
    "first, second",
    [
        (_task([], **NOTE), _task(BASE, change="schedule")),
        (_task(BASE), _task([], change="schedule", **NOTE)),
        (_task([], method="estimate", **NOTE), _task([], method="quote", change="schedule", **NOTE)),
        (_task(baseline_method="estimate"), _task(baseline_method="quote", change="schedule")),
        (_task(baseline_method="estimate"), _task(BASE, method="estimate", change="schedule")),
    ],
    ids=["empty->entries", "entries->empty", "empty-method", "null-baseline-method", "method-then-baseline"],
)
def test_baseline_or_method_moves_around_empty_list_flagged(validators, first, second):
    flags, text = _replan_flags(validators, first, second)
    assert flags == 1 and "replan" in text, text
