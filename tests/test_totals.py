"""Tests for the reference consumer (openalr/tools/totals.py) and the
validator's record-set check: each review shape yields ONE total."""

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

OPENALR_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = OPENALR_ROOT / "examples"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, OPENALR_ROOT / "tools" / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


totals = _load("openalr_totals", "totals.py")
validate = _load("openalr_validate_set", "validate.py")

T0 = "2026-09-01T10:00:00Z"
T1 = "2026-09-01T11:00:00Z"
T2 = "2026-09-01T12:00:00Z"
T3 = "2026-09-01T13:00:00Z"


def rec(alr_id, request_id="R", cost=1.0, basis="metered", emitted_at=T0, agent_id="x", **extra):
    record = {
        "alr_id": alr_id,
        "alr_schema": "alr/0.1",
        "request_id": request_id,
        "agent_id": agent_id,
        "outcome": "ok",
        "emitted_at": emitted_at,
        "finished_at": emitted_at,
        "tokens": {},
        "cost_usd": cost,
        "cost_is_partial": False,
        "pricing_source": "computed",
        "synthetic": False,
        "cost_basis": basis,
    }
    record.update(extra)
    return record


def corr(cid, cost, occurred_at, request_id="R", **extra):
    event = {
        "alr_schema": "alr-cost/0.1",
        "correction_id": cid,
        "request_id": request_id,
        "cost_usd": cost,
        "reason": "reprice",
        "occurred_at": occurred_at,
    }
    event.update(extra)
    return event


def figures(result, request_id="R"):
    return {
        basis: (pytest.approx(b.cost_usd), b.complete)
        for basis, b in result.by_request.get(request_id, {}).items()
    }


# --- R1 (F1): a correction names what it corrects ----------------------------


def test_r1_request_scoped_correction_spares_later_records():
    # Review shape F1: X (no alr_id) at T1 corrects A only; B emitted at T2 adds on top.
    records = [rec("a", attempt=1, cost=1.00, emitted_at=T0),
               rec("b", attempt=2, cost=2.00, emitted_at=T2)]
    result = totals.effective_costs(records, [corr("x", 1.20, T1, reason="repriced attempt 1")])
    assert figures(result) == {"metered": (pytest.approx(3.20), True)}
    assert result.applied == ["x"]


def test_r1_targeted_correction_replaces_one_record():
    records = [rec("a", cost=1.00, emitted_at=T0), rec("b", cost=2.00, emitted_at=T2)]
    result = totals.effective_costs(records, [corr("x", 1.20, T3, alr_id="a")])
    assert figures(result) == {"metered": (pytest.approx(3.20), True)}


def test_r1_latest_correction_per_record_wins():
    records = [rec("a", cost=1.00), rec("b", cost=2.00)]
    corrections = [corr("x1", 5.00, T1, alr_id="a"), corr("x2", 1.50, T2, alr_id="a")]
    assert figures(totals.effective_costs(records, corrections)) == {
        "metered": (pytest.approx(3.50), True)}


def test_r1_partly_overridden_request_correction_is_ambiguous():
    # X (request-scoped) covers a+b; a later targeted Y replaces a alone. X
    # cannot be split, so it is not applied: a -> Y, b keeps its own figure.
    records = [rec("a", cost=1.00), rec("b", cost=2.00)]
    corrections = [corr("x", 10.00, T1), corr("y", 4.00, T2, alr_id="a")]
    result = totals.effective_costs(records, corrections)
    assert figures(result) == {"metered": (pytest.approx(6.00), True)}
    assert result.ambiguous == {"x": "partially-overridden"}


def test_r1_correction_naming_superseded_or_unknown_record_changes_nothing():
    records = [rec("a", cost=1.00), rec("b", cost=2.00, emitted_at=T1, supersedes="a")]
    corrections = [corr("x", 9.00, T2, alr_id="a"), corr("y", 9.00, T2, alr_id="zz")]
    assert figures(totals.effective_costs(records, corrections)) == {
        "metered": (pytest.approx(2.00), True)}


# --- R2 (F2): totals are per cost_basis, always ------------------------------


def test_r2_mixed_bases_never_summed():
    records = [rec("a", cost=1.00, basis="metered"),
               rec("b", cost=5.00, basis="api-equivalent")]
    assert figures(totals.effective_costs(records)) == {
        "metered": (pytest.approx(1.00), True),
        "api-equivalent": (pytest.approx(5.00), True),
    }


def test_r2_mixed_basis_correction_without_basis_is_ambiguous():
    # Review shape F2: X (4.00, no cost_basis) over A metered + B api-equivalent.
    records = [rec("a", cost=1.00, basis="metered"),
               rec("b", cost=5.00, basis="api-equivalent")]
    result = totals.effective_costs(records, [corr("x", 4.00, T1)])
    assert figures(result) == {
        "metered": (pytest.approx(1.00), True),
        "api-equivalent": (pytest.approx(5.00), True),
    }
    assert result.ambiguous == {"x": "mixed-basis"}
    assert result.applied == []


def test_r2_correction_with_basis_books_under_its_basis():
    records = [rec("a", cost=1.00, basis="metered"),
               rec("b", cost=5.00, basis="api-equivalent")]
    result = totals.effective_costs(records, [corr("x", 4.00, T1, cost_basis="api-equivalent")])
    assert figures(result) == {"api-equivalent": (pytest.approx(4.00), True)}


def test_r2_correction_without_basis_takes_its_target_basis():
    records = [rec("a", cost=1.00, basis="api-equivalent"), rec("b", cost=2.00, basis="metered")]
    result = totals.effective_costs(records, [corr("x", 3.00, T1, alr_id="a")])
    assert figures(result) == {
        "api-equivalent": (pytest.approx(3.00), True),
        "metered": (pytest.approx(2.00), True),
    }


def test_r2_unstated_basis_and_null_cost():
    records = [rec("a", cost=None, basis=None), rec("b", cost=2.00, basis=None)]
    assert figures(totals.effective_costs(records)) == {None: (pytest.approx(2.00), False)}


# --- R3 (F3): self- and cyclic supersession are ignored ----------------------


def test_r3_cycle_keeps_every_record_current():
    # Review shape F3: A supersedes B, B supersedes A -> both counted, not 0, not 1.
    records = [rec("a", cost=1.00, supersedes="b"), rec("b", cost=2.00, supersedes="a")]
    result = totals.effective_costs(records)
    assert figures(result) == {"metered": (pytest.approx(3.00), True)}
    assert result.current == {"a", "b"}
    assert result.ignored_links == {"a": "cycle", "b": "cycle"}


def test_r3_longer_cycle_with_tail():
    # c -> b -> a -> c is a cycle; d supersedes a from outside it, validly.
    records = [rec("a", cost=1.0, supersedes="c"), rec("b", cost=2.0, supersedes="a"),
               rec("c", cost=4.0, supersedes="b"), rec("d", cost=8.0, supersedes="a",
                                                       emitted_at=T1)]
    result = totals.effective_costs(records)
    assert result.current == {"b", "c", "d"}
    assert figures(result) == {"metered": (pytest.approx(14.0), True)}


def test_r3_self_supersession_counted_and_rejected():
    records = [rec("a", cost=1.00, supersedes="a")]
    result = totals.effective_costs(records)
    assert figures(result) == {"metered": (pytest.approx(1.00), True)}
    assert result.ignored_links == {"a": "self"}
    out = io.StringIO()
    valid, invalid = validate.validate_stream(
        [json.dumps(records[0])], validate.load_validators(OPENALR_ROOT / "schema"), out=out)
    assert (valid, invalid) == (0, 1)
    assert "names the record itself" in out.getvalue()


# --- R4 (F4): forks resolve by time ------------------------------------------


def test_r4_fork_last_by_emitted_at_is_current():
    # Review shape F4: B and C both supersede A, each restating it in full.
    records = [rec("a", cost=1.00, emitted_at=T0),
               rec("b", cost=3.00, emitted_at=T1, supersedes="a"),
               rec("c", cost=3.50, emitted_at=T2, supersedes="a")]
    result = totals.effective_costs(records)
    assert result.current == {"c"}
    assert figures(result) == {"metered": (pytest.approx(3.50), True)}


def test_r4_fork_tie_breaks_by_alr_id():
    records = [rec("a", cost=1.00), rec("c", cost=3.50, emitted_at=T1, supersedes="a"),
               rec("b", cost=3.00, emitted_at=T1, supersedes="a")]
    assert totals.effective_costs(records).current == {"c"}


def test_r4_instants_not_strings():
    # Same instant spelled two ways; the later one is later as an instant only.
    records = [rec("a", cost=1.0),
               rec("z", cost=2.0, emitted_at="2026-09-01T12:00:00+02:00", supersedes="a"),
               rec("b", cost=3.0, emitted_at="2026-09-01T11:00:00Z", supersedes="a")]
    assert totals.effective_costs(records).current == {"b"}


def test_r4_forked_example_counts_once():
    records = json.loads((EXAMPLES / "forked-lineage.json").read_text(encoding="utf-8"))
    result = totals.effective_costs(records)
    assert result.current == {records[2]["alr_id"]}
    assert figures(result, records[0]["request_id"]) == {"metered": (pytest.approx(1.1036), True)}


def test_chain_and_examples_resolve_as_described():
    chain = [rec("a", cost=1.0), rec("b", cost=2.0, emitted_at=T1, supersedes="a"),
             rec("c", cost=3.0, emitted_at=T2, supersedes="b")]
    assert totals.effective_costs(chain).current == {"c"}
    superseded = json.loads((EXAMPLES / "superseded-lineage.json").read_text(encoding="utf-8"))
    assert totals.effective_costs(superseded).current == {superseded[1]["alr_id"]}
    summed = json.loads((EXAMPLES / "attempts-summed.json").read_text(encoding="utf-8"))
    assert figures(totals.effective_costs(summed), summed[0]["request_id"]) == {
        "metered": (pytest.approx(0.0999), True)}
    corrected = json.loads((EXAMPLES / "cost-corrected-lineage.json").read_text(encoding="utf-8"))
    record, correction = corrected
    result = totals.effective_costs([record], [correction])
    assert figures(result, record["request_id"]) == {None: (pytest.approx(0.0198805), True)}


# --- R5 (F5): supersession never crosses requests -----------------------------


def test_r5_cross_request_link_ignored():
    # Review shape F5: C (R2, agent y) names A (R1, agent x).
    records = [rec("a", request_id="R1", agent_id="x", cost=3.0),
               rec("c", request_id="R2", agent_id="y", cost=3.0, supersedes="a")]
    result = totals.effective_costs(records)
    assert figures(result, "R1") == {"metered": (pytest.approx(3.0), True)}
    assert figures(result, "R2") == {"metered": (pytest.approx(3.0), True)}
    assert result.ignored_links == {"c": "cross-request"}


def test_r5_cross_agent_link_ignored():
    records = [rec("a", agent_id="x", cost=3.0), rec("c", agent_id="y", cost=4.0,
                                                    supersedes="a")]
    result = totals.effective_costs(records)
    assert figures(result) == {"metered": (pytest.approx(7.0), True)}
    assert result.ignored_links == {"c": "cross-agent"}


def test_r5_cross_request_correction_ignored():
    records = [rec("a", request_id="R1", cost=1.0), rec("b", request_id="R2", cost=2.0)]
    result = totals.effective_costs(records, [corr("x", 9.0, T1, request_id="R2", alr_id="a")])
    assert figures(result, "R1") == {"metered": (pytest.approx(1.0), True)}
    assert figures(result, "R2") == {"metered": (pytest.approx(2.0), True)}
    assert result.ignored_corrections == {"x": "cross-request"}


# --- the validator's record-set check -------------------------------------------


def _validate_file(tmp_path, docs):
    path = tmp_path / "set.jsonl"
    path.write_text("".join(json.dumps(d) + "\n" for d in docs))
    out = io.StringIO()
    rc = validate.main([str(path)], out=out)
    return rc, out.getvalue().splitlines()


def test_record_set_check_flags_cycle_and_cross_links(tmp_path):
    docs = [rec("a", supersedes="b"), rec("b", supersedes="a"),
            rec("p", request_id="R1"), rec("q", request_id="R2", supersedes="p"),
            rec("s", agent_id="x"), rec("t", agent_id="y", supersedes="s"),
            corr("x", 1.0, T1, request_id="R2", alr_id="p")]
    rc, lines = _validate_file(tmp_path, docs)
    assert rc == 1
    assert lines[-1] == "7 valid, 0 invalid, 5 lineage flags"
    flagged = "\n".join(lines)
    assert flagged.count("part of a cycle") == 2
    assert "another request_id; consumers ignore it" in flagged
    assert "another agent_id" in flagged
    assert ":7: lineage: alr_id names a record of another request_id" in flagged


def test_record_set_check_spans_files(tmp_path):
    a = tmp_path / "records.jsonl"
    a.write_text(json.dumps(rec("a", request_id="R1")) + "\n")
    b = tmp_path / "costs.jsonl"
    b.write_text(json.dumps(corr("x", 1.0, T1, request_id="R2", alr_id="a")) + "\n")
    out = io.StringIO()
    assert validate.main([str(a), str(b)], out=out) == 1
    assert out.getvalue().splitlines()[-1] == "2 valid, 0 invalid, 1 lineage flag"


def test_record_set_check_clean_on_examples_and_fixtures(tmp_path):
    docs = []
    for path in sorted(EXAMPLES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        docs.extend(data if isinstance(data, list) else [data])
    rc, lines = _validate_file(tmp_path, docs)
    assert rc == 0, lines
    fixtures = sorted((OPENALR_ROOT / "tests" / "fixtures").glob("*.jsonl"))
    out = io.StringIO()
    assert validate.main([str(p) for p in fixtures], out=out) == 0, out.getvalue()


# --- schema tightening ----------------------------------------------------------


def test_empty_references_rejected():
    validators = validate.load_validators(OPENALR_ROOT / "schema")
    out = io.StringIO()
    docs = [rec("a", supersedes=""), corr("x", 1.0, T1, alr_id="")]
    valid, invalid = validate.validate_stream([json.dumps(d) for d in docs], validators, out=out)
    assert (valid, invalid) == (0, 2), out.getvalue()


@pytest.mark.parametrize("extra", [{}, {"alr_id": "a"}, {"alr_id": None},
                                   {"cost_basis": "metered"}, {"cost_basis": None}])
def test_cost_correction_optional_fields(extra):
    validators = validate.load_validators(OPENALR_ROOT / "schema")
    valid, invalid = validate.validate_stream(
        [json.dumps(corr("x", 1.0, T1, **extra))], validators, out=io.StringIO())
    assert (valid, invalid) == (1, 0)


def test_cost_correction_bad_basis_rejected():
    validators = validate.load_validators(OPENALR_ROOT / "schema")
    out = io.StringIO()
    valid, invalid = validate.validate_stream(
        [json.dumps(corr("x", 1.0, T1, cost_basis="api-key"))], validators, out=out)
    assert (valid, invalid) == (0, 1)
    assert "cost_basis" in out.getvalue()


def test_cli_prints_per_basis_totals(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text(json.dumps(rec("a", cost=1.0)) + "\n"
                    + json.dumps(rec("b", cost=5.0, basis="api-equivalent")) + "\n")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    report = json.loads(out.getvalue())
    assert report["requests"]["R"] == {
        "api-equivalent": {"complete": True, "cost_usd": 5.0},
        "metered": {"complete": True, "cost_usd": 1.0},
    }


# --- round 2: G1 unseen-root forks, G2 repeated alr_id, G3 timestamps ---------


def test_g1_fork_on_unseen_root_counts_once_and_holds_when_root_arrives():
    # Review shape G1: B and C both supersede z; z is not held.
    fork = [rec("b", cost=3.0, emitted_at=T1, supersedes="z"),
            rec("c", cost=3.0, emitted_at=T2, supersedes="z")]
    absent = totals.effective_costs(fork)
    assert absent.current == {"c"}
    assert figures(absent) == {"metered": (pytest.approx(3.0), True)}
    present = totals.effective_costs([rec("z", cost=1.0, emitted_at=T0), *fork])
    assert present.current == {"c"}
    assert figures(present) == {"metered": (pytest.approx(3.0), True)}


def test_g1_unseen_root_siblings_never_join_across_requests():
    records = [rec("b", request_id="R1", cost=3.0, supersedes="z"),
               rec("c", request_id="R2", cost=3.0, emitted_at=T1, supersedes="z")]
    result = totals.effective_costs(records)
    assert result.current == {"b", "c"}


def test_g1_siblings_of_a_cross_request_link_still_form_one_chain():
    # b and c (R2) both name a, which is in R1: a is untouched, b/c race.
    records = [rec("a", request_id="R1", cost=1.0),
               rec("b", request_id="R2", cost=3.0, emitted_at=T1, supersedes="a"),
               rec("c", request_id="R2", cost=3.0, emitted_at=T2, supersedes="a")]
    result = totals.effective_costs(records)
    assert result.current == {"a", "c"}
    assert figures(result, "R2") == {"metered": (pytest.approx(3.0), True)}


def test_g2_repeated_alr_id_is_refused_in_either_order(tmp_path):
    a1 = rec("a", cost=3.0, emitted_at=T0)
    a2 = rec("a", cost=5.0, emitted_at=T1)
    for records in ([a1, a2], [a2, a1], [a1, dict(a1)]):
        with pytest.raises(totals.DuplicateAlrId):
            totals.effective_costs(records)
    f1, f2 = tmp_path / "f1.jsonl", tmp_path / "f2.jsonl"
    f1.write_text(json.dumps(a1) + "\n")
    f2.write_text(json.dumps(a2) + "\n")
    out = io.StringIO()
    assert totals.main([str(f1), str(f2)], out=out) == 1
    assert out.getvalue() == ""


def test_g2_validator_flags_repeated_alr_id(tmp_path):
    f1, f2 = tmp_path / "f1.jsonl", tmp_path / "f2.jsonl"
    f1.write_text(json.dumps(rec("a", cost=3.0)) + "\n")
    f2.write_text(json.dumps(rec("a", cost=5.0, emitted_at=T1)) + "\n")
    out = io.StringIO()
    assert validate.main([str(f1), str(f2)], out=out) == 1
    lines = out.getvalue().splitlines()
    assert lines[0] == f"{f2}:1: lineage: duplicate alr_id (first at {f1}:1); the record set is invalid (SPEC 2)"
    assert lines[-1] == "2 valid, 0 invalid, 1 lineage flag"


@pytest.mark.parametrize("value", [
    "2026-10-03T10:00:00",            # no offset (review shape G3)
    "2026-10-03 10:00:00Z",           # space separator is not RFC 3339 date-time
    "2026-10-03T10:00Z",              # no seconds
    "2026-10-03",                     # date only
    "2026-02-30T10:00:00Z",           # no such day
    "2026-10-03T24:00:00Z",           # hour out of range
    "2026-10-03T10:00:00+0200",       # offset without colon
    "yesterday",
])
def test_g3_offsetless_or_unparseable_time_is_invalid(value):
    validators = validate.load_validators(OPENALR_ROOT / "schema")
    docs = [rec("a", emitted_at=value), corr("x", 1.0, value),
            {"alr_schema": "alr-grade/0.1", "grade_id": "g", "request_id": "R",
             "grade": 3, "grader": "h", "graded_at": value}]
    out = io.StringIO()
    valid, invalid = validate.validate_stream([json.dumps(d) for d in docs], validators, out=out)
    assert (valid, invalid) == (0, 3), out.getvalue()
    assert not totals.is_rfc3339(value)
    with pytest.raises(ValueError):
        totals.effective_costs([rec("a", emitted_at=value)])
    with pytest.raises(ValueError):
        totals.effective_costs([rec("a")], [corr("x", 1.0, value)])


@pytest.mark.parametrize("value", [
    "2026-10-03T10:00:00Z", "2026-10-03t10:00:00z", "2026-10-03T10:00:00.123456789+02:00",
    "2026-10-03T10:00:00-05:30", "2026-12-31T23:59:60Z",
])
def test_g3_rfc3339_with_offset_is_valid(value):
    validators = validate.load_validators(OPENALR_ROOT / "schema")
    valid, invalid = validate.validate_stream(
        [json.dumps(rec("a", emitted_at=value, finished_at=value))], validators,
        out=io.StringIO())
    assert (valid, invalid) == (1, 0)
    assert totals.instant(value).tzinfo is not None


def test_g3_offsets_compare_as_instants():
    # 10:00+02:00 is 08:00Z: before the 09:30Z correction, so it is targeted.
    records = [rec("a", cost=1.0, emitted_at="2026-10-03T10:00:00+02:00")]
    result = totals.effective_costs(records, [corr("x", 9.0, "2026-10-03T09:30:00Z")])
    assert figures(result) == {"metered": (pytest.approx(9.0), True)}


# --- amendment: parent_inclusion arithmetic, tag resolution ---------------


def _example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def _tok(inp, out):
    return {"input": inp, "output": out}


def _family(inclusion, child_cost):
    parent = rec("p", request_id="P", cost=10.0, tokens=_tok(100, 50))
    extra = {} if inclusion is None else {"parent_inclusion": inclusion}
    child = rec("c", request_id="C", cost=child_cost, tokens=_tok(20, 5),
                parent_request_id="P", **extra)
    return totals.effective_costs([parent, child])


def _grand(result):
    cost = {b: (pytest.approx(t.cost_usd), t.complete) for b, t in result.overall_cost().items()}
    return cost, result.overall_tokens()


@pytest.mark.parametrize("inclusion", ["separate", None])
def test_inclusion_separate_and_absent_add_tokens_and_cost(inclusion):
    cost, tokens = _grand(_family(inclusion, 3.0))
    assert cost == {"metered": (pytest.approx(13.0), True)}
    assert tokens["input"] == 120 and tokens["output"] == 55


def test_inclusion_cost_in_parent_adds_tokens_never_cost():
    cost, tokens = _grand(_family("cost_in_parent", None))
    assert cost == {"metered": (pytest.approx(10.0), True)}  # a null child cost is not "unknown"
    assert tokens["input"] == 120 and tokens["output"] == 55
    cost, _ = _grand(_family("cost_in_parent", 3.0))  # a number is informational
    assert cost == {"metered": (pytest.approx(10.0), True)}


def test_inclusion_included_in_parent_adds_neither():
    cost, tokens = _grand(_family("included_in_parent", 3.0))
    assert cost == {"metered": (pytest.approx(10.0), True)}
    assert tokens["input"] == 100 and tokens["output"] == 50




def test_inclusion_per_request_figures_exclude_what_is_inside_the_parent():
    result = _family("cost_in_parent", None)
    assert figures(result, "P") == {"metered": (pytest.approx(10.0), True)}
    assert "C" not in result.by_request


def test_inclusion_null_parent_cost_still_unknown():
    parent = rec("p", request_id="P", cost=None)
    child = rec("c", request_id="C", cost=2.0, parent_request_id="P",
                 parent_inclusion="cost_in_parent")
    cost = totals.effective_costs([parent, child]).overall_cost()
    assert cost["metered"].complete is False


def test_example_turn_chain():
    docs = _example("turn-chain")
    result = totals.effective_costs(docs)
    superseded = [d for d in docs if d.get("supersedes")]
    assert len(docs) == 4 and len(superseded) == 1
    assert result.current == {d["alr_id"] for d in docs} - {superseded[0]["supersedes"]}
    assert sorted(d["turn_index"] for d in docs) == [1, 2, 2, 3]
    assert superseded[0]["turn_index"] == next(
        d for d in docs if d["alr_id"] == superseded[0]["supersedes"])["turn_index"]
    current_cost = sum(d["cost_usd"] for d in docs if d["alr_id"] in result.current)
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(current_cost)


def test_example_child_included_totals_equal_the_parent_alone():
    docs = _example("child-included")
    parent, child = docs
    assert child["parent_inclusion"] == "included_in_parent"
    assert child["parent_request_id"] == parent["request_id"]
    result = totals.effective_costs(docs)
    alone = totals.effective_costs([parent])
    assert _grand(result) == _grand(alone)
    assert result.overall_tokens()["input"] == parent["tokens"]["input"]


def test_example_child_cost_in_parent_is_the_real_296_shape():
    docs = _example("child-cost-in-parent")
    parent, child = docs
    assert parent["cost_usd"] == pytest.approx(0.0230513)
    assert child["cost_usd"] is None and child["parent_inclusion"] == "cost_in_parent"
    result = totals.effective_costs(docs)
    cost = result.overall_cost()
    assert sum(t.cost_usd for t in cost.values()) == pytest.approx(0.0230513)
    assert all(t.complete for t in cost.values())
    tokens = result.overall_tokens()
    for key in ("input", "output"):
        assert tokens[key] == parent["tokens"].get(key, 0) + child["tokens"].get(key, 0)
    assert (tokens["input"], tokens["output"]) == (6, 145)


def test_cli_output_unchanged_without_new_fields(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text(json.dumps(rec("a", cost=1.0)) + "\n")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    assert set(json.loads(out.getvalue())) == {
        "requests", "applied_corrections", "ambiguous_corrections",
        "ignored_corrections", "ignored_links"}


# --- tag resolution (SPEC 3.3) ---


def tev(tag_id, tag, action, at, request_id="R", **extra):
    event = {"alr_schema": "alr-tag/0.1", "tag_id": tag_id, "tag": tag, "action": action,
             "request_id": request_id, "tagged_by": "h", "tagged_at": at}
    event.update(extra)
    return event


def test_tags_own_tags_are_the_baseline():
    result = totals.effective_tags([rec("a", tags=["x", "y"])], [])
    assert result.tags["a"] == {"x", "y"} and result.unmatched == {}


def test_tags_latest_event_wins_add_remove_readd():
    records = [rec("a", tags=["x"])]
    events = [tev("1", "p", "add", T1), tev("2", "p", "remove", T2), tev("3", "p", "add", T3),
              tev("4", "x", "remove", T1)]
    assert totals.effective_tags(records, events).tags["a"] == {"p"}
    assert totals.effective_tags(records, events[:2]).tags["a"] == {"x"}


def test_tags_events_are_order_independent_and_compare_instants():
    records = [rec("a")]
    events = [tev("1", "p", "add", "2026-09-01T12:00:00+02:00"),  # 10:00Z
              tev("2", "p", "remove", "2026-09-01T10:30:00Z")]
    assert totals.effective_tags(records, events).tags["a"] == set()
    assert totals.effective_tags(records, events[::-1]).tags["a"] == set()


def test_tags_tie_breaks_on_greater_tag_id_bytewise():
    records = [rec("a")]
    add_wins = [tev("b", "p", "add", T1), tev("a", "p", "remove", T1)]
    remove_wins = [tev("a", "p", "add", T1), tev("b", "p", "remove", T1)]
    assert totals.effective_tags(records, add_wins).tags["a"] == {"p"}
    assert totals.effective_tags(records, remove_wins).tags["a"] == set()
    assert totals.effective_tags(records, add_wins[::-1]).tags["a"] == {"p"}
    upper = [tev("B", "p", "add", T1), tev("a", "p", "remove", T1)]  # "a" > "B" byte-wise
    assert totals.effective_tags(records, upper).tags["a"] == set()


def test_tags_are_case_sensitive():
    result = totals.effective_tags([rec("a", tags=["Foo"])], [tev("1", "foo", "add", T1)])
    assert result.tags["a"] == {"Foo", "foo"}


def test_tags_request_scope_reaches_every_record_of_the_request():
    records = [rec("a"), rec("b"), rec("c", request_id="S")]
    tags = totals.effective_tags(records, [tev("1", "p", "add", T1)]).tags
    assert (tags["a"], tags["b"], tags["c"]) == ({"p"}, {"p"}, set())


def test_tags_alr_id_scope_reaches_that_lineage_only():
    records = [rec("a"), rec("b", emitted_at=T1, supersedes="a"), rec("c", emitted_at=T1)]
    result = totals.effective_tags(records, [tev("1", "p", "add", T2, alr_id="b")])
    assert (result.tags["a"], result.tags["b"], result.tags["c"]) == ({"p"}, {"p"}, set())


def test_tags_unmatched_events_are_kept_and_surfaced():
    records = [rec("a"), rec("z", request_id="S")]
    events = [tev("u1", "p", "add", T1, request_id="never"),
              tev("u2", "p", "add", T1, alr_id="never"),
              tev("u3", "p", "add", T1, alr_id="z"),  # names a record of another request
              tev("ok", "p", "add", T1)]
    result = totals.effective_tags(records, events)
    assert set(result.unmatched) == {"u1", "u2", "u3"}
    assert result.tags["a"] == {"p"} and result.tags["z"] == set()


def test_tags_null_alr_id_is_request_scoped():
    result = totals.effective_tags([rec("a")], [tev("1", "p", "add", T1, alr_id=None)])
    assert result.tags["a"] == {"p"}


def test_tags_null_tags_field_is_empty():
    assert totals.effective_tags([rec("a", tags=None)], []).tags["a"] == set()


def test_example_tag_amendments_resolve_as_described():
    docs = _example("tag-amendments")
    records = [d for d in docs if d["alr_schema"] == "alr/0.1"]
    events = [d for d in docs if d["alr_schema"] == "alr-tag/0.1"]
    result = totals.effective_tags(records, events)
    assert len(result.unmatched) == 1
    unmatched = next(e for e in events if e["tag_id"] in result.unmatched)
    assert unmatched["request_id"] not in {r["request_id"] for r in records}
    scoped = next(e for e in events if e.get("alr_id"))
    others = [r for r in records if r["alr_id"] != scoped["alr_id"]]
    assert scoped["tag"] in result.tags[scoped["alr_id"]]
    assert all(scoped["tag"] not in result.tags[r["alr_id"]] for r in others)
    readded = [e for e in events if e["action"] == "remove"][0]["tag"]
    assert all(readded in result.tags[r["alr_id"]] for r in records)


# --- corrections never target a record whose cost is inside its parent's ------


def _cip_family():
    parent = rec("p", request_id="P", cost=10.0)
    child = rec("c", request_id="C", cost=None, parent_request_id="P",
                parent_inclusion="cost_in_parent")
    return [parent, child]


def test_correction_naming_a_cost_in_parent_child_changes_nothing():
    result = totals.effective_costs(_cip_family(), [corr("k", 4.0, T2, request_id="C", alr_id="c")])
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(10.0)
    assert result.applied == []


def test_request_scoped_correction_on_a_cost_in_parent_only_request_changes_nothing():
    result = totals.effective_costs(_cip_family(), [corr("k", 4.0, T2, request_id="C")])
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(10.0)
    assert result.applied == []


def test_correction_naming_an_included_in_parent_child_changes_nothing():
    family = _cip_family()
    family[1]["parent_inclusion"] = "included_in_parent"
    result = totals.effective_costs(family, [corr("k", 4.0, T2, request_id="C", alr_id="c")])
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(10.0)


def test_correction_on_the_parent_request_still_applies():
    result = totals.effective_costs(_cip_family(), [corr("k", 12.0, T2, request_id="P")])
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(12.0)
    assert result.applied == ["k"]


# --- QA r1: A (reported), B (CLI tags), C (event before emission), D (flag without link)


def test_a_correction_emptied_by_the_exclusion_is_reported_ignored():
    result = totals.effective_costs(_cip_family(), [corr("k", 4.0, T2, request_id="C", alr_id="c")])
    assert result.ignored_corrections == {"k": "targets-inside-parent"}


def test_a_pre_existing_empty_target_paths_stay_silent():
    records = [rec("a", cost=1.0)]
    result = totals.effective_costs(records, [corr("k", 4.0, T2, alr_id="unseen"),
                                              corr("j", 4.0, T0, request_id="nobody")])
    assert result.ignored_corrections == {}


def test_a_cli_reports_the_correction_ignored(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in _cip_family()
                              + [corr("k", 4.0, T2, request_id="C", alr_id="c")]) + "\n")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    assert json.loads(out.getvalue())["ignored_corrections"] == {"k": "targets-inside-parent"}


def test_b_cli_adds_effective_tags_and_unmatched_only_with_tag_events(tmp_path):
    path = tmp_path / "in.jsonl"
    docs = [rec("a", tags=["x"]), tev("1", "p", "add", T1), tev("2", "x", "remove", T1),
            tev("3", "q", "add", T1, request_id="never")]
    path.write_text("\n".join(json.dumps(d) for d in docs) + "\n")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    report = json.loads(out.getvalue())
    assert report["effective_tags"] == {"a": ["p"]}
    assert report["unmatched_tag_events"] == {"3": "request_id-unseen"}


def test_b_cli_bytes_identical_without_tag_events(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text(json.dumps(rec("a", cost=1.0, tags=["x"])) + "\n")
    out = io.StringIO()
    totals.main([str(path)], out=out)
    assert set(json.loads(out.getvalue())) == {
        "requests", "applied_corrections", "ambiguous_corrections",
        "ignored_corrections", "ignored_links"}


def test_c_event_dated_before_emission_still_applies():
    records = [rec("a", emitted_at=T2, tags=["X"])]
    assert totals.effective_tags(records, [tev("1", "X", "remove", T0)]).tags["a"] == set()
    assert totals.effective_tags(records, [tev("1", "Y", "add", T0)]).tags["a"] == {"X", "Y"}


def test_d_flag_without_parent_link_is_ignored_and_reads_separate():
    for flag in ("included_in_parent", "cost_in_parent"):
        result = totals.effective_costs([rec("c", cost=3.0, tokens=_tok(20, 5), parent_inclusion=flag)])
        assert result.overall_cost()["metered"].cost_usd == pytest.approx(3.0)
        assert result.overall_tokens()["input"] == 20


def test_d_flag_with_link_still_applies_and_correction_may_target_unlinked():
    result = totals.effective_costs(
        [rec("c", cost=3.0, parent_inclusion="cost_in_parent")], [corr("k", 5.0, T2, alr_id="c")])
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(5.0)


def _orphan(inclusion, cost, parent="GONE"):
    return totals.effective_costs([rec("c", request_id="C", cost=cost, tokens=_tok(20, 5),
                                       parent_request_id=parent, parent_inclusion=inclusion)])


def test_unresolved_parent_included_in_parent_child_is_counted():
    result = _orphan("included_in_parent", 3.0)
    cost, tokens = _grand(result)
    assert cost == {"metered": (pytest.approx(3.0), True)}
    assert tokens["input"] == 20 and tokens["output"] == 5
    assert result.unresolved_parents == {"c": "GONE"}


def test_unresolved_parent_cost_in_parent_child_cost_is_added():
    result = _orphan("cost_in_parent", 3.0)
    cost, tokens = _grand(result)
    assert cost == {"metered": (pytest.approx(3.0), True)}
    assert tokens["input"] == 20
    assert result.unresolved_parents == {"c": "GONE"}
    cost, _ = _grand(_orphan("cost_in_parent", None))  # a null stays unknown
    assert cost == {"metered": (pytest.approx(0.0), False)}


def test_unresolved_parent_is_surfaced_whatever_its_inclusion():
    """SPEC §4: a consumer SHOULD surface every unresolved parent link."""
    for inclusion in ("separate", None):
        result = _orphan(inclusion, 3.0)
        assert _grand(result)[0] == {"metered": (pytest.approx(3.0), True)}
        assert result.unresolved_parents == {"c": "GONE"}

def test_resolved_parent_keeps_inclusion_behaviour():
    result = _family("included_in_parent", 3.0)
    cost, tokens = _grand(result)
    assert cost == {"metered": (pytest.approx(10.0), True)}
    assert tokens["input"] == 100 and tokens["output"] == 50
    assert result.unresolved_parents == {}
    cost, tokens = _grand(_family("cost_in_parent", 3.0))
    assert cost == {"metered": (pytest.approx(10.0), True)} and tokens["input"] == 120


# --- session events (SPEC 3.4) ------------------------------------------------


def sev(seq, prev, turn, emitting, session_id="S", agent_id="x", reason=None, **extra):
    event = {"alr_schema": "alr-session/0.1", "session_id": session_id, "agent_id": agent_id,
             "harness": "h", "seq": seq, "prev_seq": prev, "effective_from_turn": turn,
             "from": {"tags": [], "emitting": not emitting}, "to": {"tags": [], "emitting": emitting},
             "cause": "command", "changed_at": T1, "reason": reason}
    event.update(extra)
    return event


def test_session_stop_and_start_leave_the_difference_unmetered():
    result = totals.session_gaps([sev(1, None, 12, False, reason="client call"), sev(2, 1, 16, True)])
    (span,) = result.unmetered[("S", "x")]
    assert (span.first_turn, span.end_turn, span.count, span.reason) == (12, 16, 4, "client call")
    assert result.lower_bound("S") and not result.lower_bound("other")
    assert result.sequence_gaps == [] and result.conflicts == []


def test_session_open_span_has_unknown_count_and_inner_stops_do_not_reopen():
    events = [sev(1, None, 3, False), sev(2, 1, 5, False, reason="tag change while stopped")]
    (span,) = totals.session_gaps(events).unmetered[("S", "x")]
    assert (span.first_turn, span.end_turn, span.count, span.opened_by) == (3, None, None, 1)


def test_session_without_a_stop_is_not_a_lower_bound():
    result = totals.session_gaps([sev(1, None, 1, True), sev(2, 1, 4, True)])
    assert result.unmetered == {} and not result.lower_bound("S")


def test_session_events_order_by_seq_not_arrival_and_are_per_agent():
    events = [sev(2, 1, 9, True), sev(1, None, 7, False), sev(3, 2, 2, False, agent_id="y")]
    result = totals.session_gaps(events)
    assert [s.count for s in result.unmetered[("S", "x")]] == [2]
    assert result.unmetered[("S", "y")][0].end_turn is None


def test_session_sequence_gap_is_surfaced_never_dropped():
    events = [sev(1, None, 2, False), sev(4, 3, 6, True)]  # seq 3 never arrived
    result = totals.session_gaps(events)
    assert result.sequence_gaps == [("S", 4)]
    assert result.unmetered[("S", "x")][0].count == 4  # the event after the gap still applies


def test_session_resend_kept_once_and_conflict_treated_as_missing():
    resend = totals.session_gaps([sev(1, None, 2, False), sev(1, None, 2, False)])
    assert resend.conflicts == [] and resend.unmetered[("S", "x")][0].end_turn is None
    conflict = totals.session_gaps([sev(1, None, 2, False), sev(1, None, 2, False, reason="other"),
                                    sev(2, 1, 5, True)])
    assert conflict.conflicts == [("S", 1)]
    assert conflict.sequence_gaps == [("S", 2)]  # its prev_seq names the missing seq
    assert conflict.unmetered == {}


def test_session_events_never_change_records_or_their_tags():
    records = [rec("a", tags=["project:P"], session_id="S", turn_index=1)]
    before = totals.effective_tags(records, []).tags
    totals.session_gaps([sev(1, None, 1, False, to={"tags": ["project:Q"], "emitting": False})])
    assert totals.effective_tags(records, []).tags == before == {"a": {"project:P"}}


def test_example_session_gap_resolves_as_described():
    docs = _example("session-gap")
    events = [d for d in docs if d["alr_schema"] == "alr-session/0.1"]
    records = [d for d in docs if d["alr_schema"] == "alr/0.1"]
    result = totals.session_gaps(events)
    (span,) = result.unmetered[("sess-41aa", "agent-g")]
    assert (span.first_turn, span.end_turn, span.count) == (3, 6, 3)
    assert result.lower_bound("sess-41aa")
    assert sorted(r["turn_index"] for r in records) == [1, 2, 6]
    costs = totals.effective_costs(records).overall_cost()
    assert costs["metered"].cost_usd == pytest.approx(0.0522)


def test_cli_adds_sessions_only_with_session_events(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in [rec("a"), sev(1, None, 2, False)]) + "\n")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    report = json.loads(out.getvalue())
    assert report["sessions"]["lower_bound_sessions"] == ["S"]
    assert report["sessions"]["unmetered"]["S x"][0]["count"] is None


# --- reserved tag keys (SPEC 2.3, 3.3.1 step 4) -------------------------------


def test_reserved_key_parsing():
    assert totals.tag_key("task:P1:design") == "task" and totals.tag_key("draft") is None
    assert totals.reserved_key("cost_center:eng") == "cost_center"
    assert totals.reserved_key("Project:X") is None and totals.reserved_key("phase:x") is None
    assert totals.reserved_key("work_type:review") == "work_type"
    assert totals.reserved_key("activity:review") is None   # a synonym, not a second key


def test_work_type_add_replaces_the_emitted_value():
    records = [rec("a", tags=["project:A", "work_type:build"])]
    result = totals.effective_tags(records, [tev("1", "work_type:review", "add", T1)])
    assert result.tags["a"] == {"project:A", "work_type:review"} and result.ambiguous == {}


def test_reserved_add_replaces_the_emitted_value():
    records = [rec("a", tags=["project:A", "draft"])]
    result = totals.effective_tags(records, [tev("1", "project:B", "add", T1)])
    assert result.tags["a"] == {"project:B", "draft"} and result.ambiguous == {}


def test_reserved_remove_of_the_replacement_never_restores_the_old_value():
    records = [rec("a", tags=["project:A"])]
    events = [tev("1", "project:B", "add", T1), tev("2", "project:B", "remove", T2)]
    assert totals.effective_tags(records, events).tags["a"] == set()
    events.append(tev("3", "project:A", "add", T3))
    assert totals.effective_tags(records, events).tags["a"] == {"project:A"}


def test_reserved_later_own_add_beats_an_earlier_replacement():
    records = [rec("a")]
    events = [tev("1", "client:x", "add", T2), tev("2", "client:y", "add", T1)]
    assert totals.effective_tags(records, events).tags["a"] == {"client:x"}
    assert totals.effective_tags(records, events[::-1]).tags["a"] == {"client:x"}


def test_reserved_same_instant_adds_tie_break_on_tag_id():
    records = [rec("a")]
    events = [tev("a", "task:P:one", "add", T1), tev("b", "task:P:two", "add", T1)]
    assert totals.effective_tags(records, events).tags["a"] == {"task:P:two"}


def test_reserved_replacement_respects_targets_and_keys():
    records = [rec("a", tags=["project:A", "client:c"]), rec("b", tags=["project:A"]),
               rec("z", request_id="S", tags=["project:A"])]
    events = [tev("1", "project:B", "add", T1, alr_id="b")]
    tags = totals.effective_tags(records, events).tags
    assert tags["a"] == {"project:A", "client:c"}      # not targeted
    assert tags["b"] == {"project:B"}
    assert tags["z"] == {"project:A"}                  # another request
    free = totals.effective_tags([rec("a", tags=["phase:x"])], [tev("1", "phase:y", "add", T1)])
    assert free.tags["a"] == {"phase:x", "phase:y"}     # free keys stay multi-valued


def test_reserved_replacement_dated_before_emission_still_applies():
    records = [rec("a", emitted_at=T2, tags=["project:A"])]
    assert totals.effective_tags(records, [tev("1", "project:B", "add", T0)]).tags["a"] == {"project:B"}


def test_reserved_remove_does_not_replace():
    records = [rec("a", tags=["project:A"])]
    assert totals.effective_tags(records, [tev("1", "project:B", "remove", T1)]).tags["a"] == {"project:A"}


def test_reserved_emitted_twice_is_ambiguous_until_an_add_resolves_it():
    records = [rec("a", tags=["project:A", "project:B"])]
    result = totals.effective_tags(records, [])
    assert result.ambiguous == {"a": ["project"]}
    fixed = totals.effective_tags(records, [tev("1", "project:C", "add", T1)])
    assert fixed.tags["a"] == {"project:C"} and fixed.ambiguous == {}


def test_cli_reports_ambiguous_reserved_keys_with_tag_events(tmp_path):
    path = tmp_path / "in.jsonl"
    docs = [rec("a", tags=["client:x", "client:y"]), tev("1", "draft", "add", T1)]
    path.write_text("\n".join(json.dumps(d) for d in docs) + "\n")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    assert json.loads(out.getvalue())["ambiguous_reserved_keys"] == {"a": ["client"]}


def test_example_reserved_key_retag_resolves_to_one_value_per_key():
    docs = _example("reserved-key-retag")
    records = [d for d in docs if d["alr_schema"] == "alr/0.1"]
    events = [d for d in docs if d["alr_schema"] == "alr-tag/0.1"]
    result = totals.effective_tags(records, events)
    assert result.tags["retag-rec-1"] == {
        "project:ACME-2026-15", "task:ACME-2026-15:build", "client:acme"}
    assert result.ambiguous == {} and result.unmatched == {}


# --- A17: cost_share_usd ----------------------------------------------------


def _share_family(child_extra, parent_cost=0.06):
    parent = rec("P1", request_id="P", cost=parent_cost)
    child = rec("C1", request_id="C", cost=None, parent_request_id="P", **child_extra)
    return totals.effective_costs([parent, child])


def test_a17_cost_share_is_never_added():
    result = _share_family({"parent_inclusion": "cost_in_parent", "cost_share_usd": 0.05})
    assert figures(result, "P") == {"metered": (pytest.approx(0.06), True)}
    assert "C" not in result.by_request
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(0.06)
    assert result.figure_reports == {}


def test_a17_numeric_cost_usd_on_cost_in_parent_is_reported_not_added():
    parent = rec("P1", request_id="P", cost=0.06)
    child = rec("C1", request_id="C", cost=0.02, parent_request_id="P",
                parent_inclusion="cost_in_parent")
    result = totals.effective_costs([parent, child])
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(0.06)
    assert result.figure_reports == {"C1": "cost-usd-on-cost-in-parent"}


@pytest.mark.parametrize("extra", [
    {"parent_inclusion": "separate"},
    {"parent_inclusion": "included_in_parent"},
    {},
])
def test_a17_cost_share_without_cost_in_parent_is_reported_not_added(extra):
    result = _share_family({"cost_share_usd": 0.01, **extra})
    assert result.figure_reports == {"C1": "cost-share-without-cost-in-parent"}
    # the share is never summed; a null cost_usd stays unknown on a separate child
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(0.06)


def test_a17_cost_share_on_unresolved_parent_is_reported():
    child = rec("C1", request_id="C", cost=None, parent_request_id="gone",
                parent_inclusion="cost_in_parent", cost_share_usd=0.01)
    result = totals.effective_costs([child])
    assert result.figure_reports == {"C1": "cost-share-without-cost-in-parent"}


def test_a17_null_share_is_not_reported():
    result = _share_family({"parent_inclusion": "separate", "cost_share_usd": None})
    assert result.figure_reports == {}


def test_a17_example_totals_equal_the_session_total_once():
    docs = _example("turn-shares")
    result = totals.effective_costs(docs)
    shares = sum(d["cost_share_usd"] for d in docs if d.get("cost_share_usd") is not None)
    assert round(shares, 10) == 0.06
    assert result.overall_cost()["metered"].cost_usd == pytest.approx(0.06)
    assert result.overall_cost()["metered"].complete is True
    assert result.figure_reports == {}
    # SPEC §4 rule 2 adds a cost_in_parent child's tokens, so the session
    # record carries only its own (none here) and each token counts once.
    session, *turns = docs
    assert session["tokens"] == {"input": 0, "output": 0}
    assert result.overall_tokens()["input"] == 6000 + 8000
    assert result.overall_tokens()["output"] == 400 + 1600


def _shares(*children, parent_cost=0.06):
    parent = rec("S1", request_id="S", cost=parent_cost)
    kids = [rec(f"{rid}1", request_id=rid, cost=None, parent_request_id=parent_id,
                parent_inclusion="cost_in_parent", cost_share_usd=share)
            for rid, parent_id, share in children]
    return [parent, *kids]


def test_a17_breakdown_remainder_is_against_the_effective_cost():
    docs = _shares(("T1", "S", 0.02), ("T2", "S", 0.03))
    later = rec("S2", request_id="S", cost=0.04, emitted_at=T1)  # a second attempt
    result = totals.cost_breakdown(docs + [later])
    # effective cost of S is 0.06 + 0.04; the remainder is 0.10 - 0.05
    assert result.own["S"]["metered"] == pytest.approx(0.05)
    assert result.remainders == {"S": {"metered": pytest.approx(0.05)}}
    assert result.over_allocated() == {}


def test_a17_breakdown_remainder_follows_a_correction():
    docs = _shares(("T1", "S", 0.02), ("T2", "S", 0.04), parent_cost=0.05)
    assert totals.cost_breakdown(docs).remainders == {"S": {"metered": pytest.approx(-0.01)}}
    fix = corr("c1", 0.06, T1, request_id="S")  # the parent's cost corrected to 0.06
    assert totals.cost_breakdown(docs, [fix]).remainders == {}


def test_a17_breakdown_reports_a_negative_remainder_explicitly():
    result = totals.cost_breakdown(_shares(("T1", "S", 0.04), ("T2", "S", 0.05)))
    assert result.remainders == {"S": {"metered": pytest.approx(-0.03)}}
    assert result.over_allocated() == {"S": {"metered": pytest.approx(-0.03)}}


def test_a17_breakdown_changes_no_total():
    docs = _shares(("T1", "S", 0.04), ("T2", "S", 0.05))
    assert totals.effective_costs(docs).overall_cost()["metered"].cost_usd == pytest.approx(0.06)


def test_a17_breakdown_counts_a_grandchild_once():
    # session S (0.10) -> turns T1 (0.04), T2 (0.06); subagent A is a
    # cost_in_parent child of T2 with 0.02, a breakdown of T2's share
    docs = _shares(("T1", "S", 0.04), ("T2", "S", 0.06), ("A", "T2", 0.02),
                   parent_cost=0.10)
    result = totals.cost_breakdown(docs)
    own = {r: per["metered"] for r, per in result.own.items()}
    assert own == {"S": pytest.approx(0.0), "T1": pytest.approx(0.04),
                   "T2": pytest.approx(0.04), "A": pytest.approx(0.02)}
    # by turn: T2's line (its own work plus its subagent) is its share, once
    assert own["T2"] + own["A"] == pytest.approx(0.06)
    # every cost counts once: the own parts sum to the session's cost
    assert sum(own.values()) == pytest.approx(0.10)
    # T2's own work is the remainder of its share; the session's is zero
    assert result.remainders == {"T2": {"metered": pytest.approx(0.04)}}
    assert totals.effective_costs(docs).overall_cost()["metered"].cost_usd == pytest.approx(0.10)


def test_a17_breakdown_grandchild_exceeding_its_parent_share_is_negative():
    docs = _shares(("T1", "S", 0.06), ("A", "T1", 0.08))
    assert totals.cost_breakdown(docs).over_allocated() == {
        "T1": {"metered": pytest.approx(-0.02)}}


def test_a17_main_prints_share_remainders(tmp_path):
    path = tmp_path / "in.jsonl"
    docs = _shares(("T1", "S", 0.02))
    path.write_text("\n".join(json.dumps(r) for r in docs), encoding="utf-8")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    report = json.loads(out.getvalue())
    assert report["share_remainders"] == {"S": {"metered": pytest.approx(0.04)}}
    assert report["requests"]["S"]["metered"]["cost_usd"] == pytest.approx(0.06)


def test_a17_example_breakdown_leaves_no_remainder():
    result = totals.cost_breakdown(_example("turn-shares"))
    assert result.remainders == {}
    assert result.own["req-share-turn-2"]["metered"] == pytest.approx(0.036)


def test_a17_main_prints_reported_figures(tmp_path):
    parent = rec("P1", request_id="P", cost=0.06)
    child = rec("C1", request_id="C", cost=None, parent_request_id="P",
                parent_inclusion="separate", cost_share_usd=0.01)
    path = tmp_path / "in.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (parent, child)), encoding="utf-8")
    out = io.StringIO()
    assert totals.main([str(path)], out=out) == 0
    assert json.loads(out.getvalue())["reported_figures"] == {
        "C1": "cost-share-without-cost-in-parent"}
