"""Tests for the OpenALR JSONL validator (openalr/tools/validate.py)."""

import importlib.util
import io
import json
from pathlib import Path

import jsonschema
import pytest

OPENALR_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = OPENALR_ROOT / "tests" / "fixtures"

_spec = importlib.util.spec_from_file_location(
    "openalr_validate", OPENALR_ROOT / "tools" / "validate.py"
)
validate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(validate)


@pytest.fixture(scope="module")
def validators():
    return validate.load_validators(OPENALR_ROOT / "schema")


def _run_records(records, validators):
    lines = [json.dumps(r) for r in records]
    out = io.StringIO()
    valid, invalid = validate.validate_stream(lines, validators, out=out)
    return valid, invalid, out.getvalue()


def minimal_record(**overrides):
    record = {
        "alr_id": "r1",
        "alr_schema": "alr/0.1",
        "request_id": "q1",
        "agent_id": "a1",
        "outcome": "ok",
        "emitted_at": "2026-08-13T00:00:00Z",
        "finished_at": "2026-08-13T00:00:00Z",
        "tokens": {},
        "cost_usd": None,
        "cost_is_partial": False,
        "pricing_source": "computed",
        "synthetic": False,
    }
    record.update(overrides)
    return record


def grade_event(**overrides):
    event = {
        "alr_schema": "alr-grade/0.1",
        "grade_id": "g1",
        "request_id": "q1",
        "grade": 3,
        "grader": "h1",
        "comment": None,
        "graded_at": "2026-08-13T00:00:00Z",
    }
    event.update(overrides)
    return event


# --- acceptance: every fixture record validates -------------------------


@pytest.mark.parametrize(
    ("fixture", "expected_valid"),
    [
        ("alr_records.jsonl", 51),
        ("grade_events.jsonl", 16),
        ("cost_corrections.jsonl", 1),
    ],
)
def test_fixture_file_fully_valid(validators, fixture, expected_valid):
    with open(FIXTURES / fixture, encoding="utf-8") as f:
        out = io.StringIO()
        valid, invalid = validate.validate_stream(f, validators, filename=fixture, out=out)
    assert invalid == 0, out.getvalue()
    assert valid == expected_valid


# --- negative cases ------------------------------------------------------


def test_missing_required_field_rejected(validators):
    record = minimal_record()
    del record["agent_id"]
    valid, invalid, output = _run_records([record], validators)
    assert (valid, invalid) == (0, 1)
    assert "agent_id" in output


def test_bad_outcome_enum_rejected(validators):
    valid, invalid, _ = _run_records([minimal_record(outcome="success")], validators)
    assert (valid, invalid) == (0, 1)


def test_wrong_alr_schema_rejected(validators):
    valid, invalid, output = _run_records([minimal_record(alr_schema="alr/9.9")], validators)
    assert (valid, invalid) == (0, 1)
    assert "alr/9.9" in output


def test_missing_alr_schema_rejected(validators):
    record = minimal_record()
    del record["alr_schema"]
    valid, invalid, output = _run_records([record], validators)
    assert (valid, invalid) == (0, 1)
    assert "alr_schema" in output


def test_negative_token_count_rejected(validators):
    valid, invalid, _ = _run_records([minimal_record(tokens={"input": -1})], validators)
    assert (valid, invalid) == (0, 1)


def test_cost_usd_string_rejected(validators):
    valid, invalid, _ = _run_records([minimal_record(cost_usd="0.05")], validators)
    assert (valid, invalid) == (0, 1)


@pytest.mark.parametrize("bad_grade", [0, 6])
def test_out_of_range_grade_rejected(validators, bad_grade):
    valid, invalid, _ = _run_records([grade_event(grade=bad_grade)], validators)
    assert (valid, invalid) == (0, 1)


# --- positive edges -------------------------------------------------------


def test_required_only_record_validates(validators):
    valid, invalid, output = _run_records([minimal_record()], validators)
    assert (valid, invalid) == (1, 0), output


def test_unknown_extension_fields_validate(validators):
    record = minimal_record(segment_index=2, x_vendor={"anything": ["goes"]})
    valid, invalid, output = _run_records([record], validators)
    assert (valid, invalid) == (1, 0), output


def test_pricing_source_unknown_validates(validators):
    valid, invalid, output = _run_records(
        [minimal_record(pricing_source="unknown")], validators
    )
    assert (valid, invalid) == (1, 0), output


def test_grade_without_comment_validates(validators):
    event = grade_event()
    del event["comment"]
    valid, invalid, output = _run_records([event], validators)
    assert (valid, invalid) == (1, 0), output


def test_cost_correction_without_source_validates(validators):
    event = {
        "alr_schema": "alr-cost/0.1",
        "correction_id": "c1",
        "request_id": "q1",
        "cost_usd": 0.01,
        "reason": "reprice",
        "occurred_at": "2026-08-13T00:00:00Z",
    }
    valid, invalid, output = _run_records([event], validators)
    assert (valid, invalid) == (1, 0), output


# --- CLI behavior ----------------------------------------------------------


def test_cli_exit_zero_and_summary_on_valid_file(tmp_path):
    path = tmp_path / "good.jsonl"
    path.write_text(json.dumps(minimal_record()) + "\n" + json.dumps(grade_event()) + "\n")
    out = io.StringIO()
    rc = validate.main([str(path)], out=out)
    assert rc == 0
    assert out.getvalue().splitlines()[-1] == "2 valid, 0 invalid"


def test_cli_exit_one_and_summary_on_invalid_file(tmp_path):
    path = tmp_path / "mixed.jsonl"
    path.write_text(
        json.dumps(minimal_record())
        + "\n"
        + json.dumps(minimal_record(outcome="nope"))
        + "\n"
    )
    out = io.StringIO()
    rc = validate.main([str(path)], out=out)
    assert rc == 1
    lines = out.getvalue().splitlines()
    assert lines[-1] == "1 valid, 1 invalid"
    assert lines[0].startswith(f"{path}:2: ")


# --- pre-publication amendment: cost_basis, attempt, supersedes ----------


EXAMPLES = OPENALR_ROOT / "examples"


def _example_documents(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else [data]


@pytest.mark.parametrize(
    "example", sorted(p.name for p in EXAMPLES.glob("*.json")), ids=str
)
def test_every_example_validates(validators, example):
    documents = _example_documents(EXAMPLES / example)
    valid, invalid, output = _run_records(documents, validators)
    assert (valid, invalid) == (len(documents), 0), output


def _record_schema():
    with open(OPENALR_ROOT / "schema" / "alr-0.1.schema.json", encoding="utf-8") as f:
        return json.load(f)


def test_permission_denials_removed_from_schema():
    assert "permission_denials" not in _record_schema()["properties"]


def test_permission_denials_absent_from_examples_and_fixtures():
    for path in [*EXAMPLES.glob("*.json"), FIXTURES / "alr_records.jsonl"]:
        assert "permission_denials" not in path.read_text(encoding="utf-8"), path.name


def test_permission_denials_still_legal_as_extension_field(validators):
    # Removed from the named set; any producer may still attach it (§5),
    # and the schema no longer constrains its type.
    for value in (0, 3, "n/a"):
        valid, invalid, output = _run_records(
            [minimal_record(permission_denials=value)], validators
        )
        assert (valid, invalid) == (1, 0), output


@pytest.mark.parametrize("value", ["metered", "api-equivalent", None])
def test_cost_basis_accepted_values(validators, value):
    valid, invalid, output = _run_records([minimal_record(cost_basis=value)], validators)
    assert (valid, invalid) == (1, 0), output


@pytest.mark.parametrize("value", ["api-key", "METERED", "", 1, True])
def test_cost_basis_rejects_other_values(validators, value):
    valid, invalid, output = _run_records([minimal_record(cost_basis=value)], validators)
    assert (valid, invalid) == (0, 1)
    assert "cost_basis" in output


def test_billing_basis_is_free_text(validators):
    valid, invalid, output = _run_records(
        [minimal_record(billing_basis="any arrangement text", cost_basis="metered")],
        validators,
    )
    assert (valid, invalid) == (1, 0), output
    valid, invalid, _ = _run_records([minimal_record(billing_basis=7)], validators)
    assert (valid, invalid) == (0, 1)


@pytest.mark.parametrize("value", [1, 2, 40, None])
def test_attempt_accepted_values(validators, value):
    valid, invalid, output = _run_records([minimal_record(attempt=value)], validators)
    assert (valid, invalid) == (1, 0), output


@pytest.mark.parametrize("value", [0, -1, 1.5, "1", True])
def test_attempt_rejects_other_values(validators, value):
    valid, invalid, output = _run_records([minimal_record(attempt=value)], validators)
    assert (valid, invalid) == (0, 1)
    assert "attempt" in output


@pytest.mark.parametrize("value", ["r0", None])
def test_supersedes_accepted_values(validators, value):
    valid, invalid, output = _run_records([minimal_record(supersedes=value)], validators)
    assert (valid, invalid) == (1, 0), output


@pytest.mark.parametrize("value", [123, ["r0"], True])
def test_supersedes_rejects_non_string(validators, value):
    valid, invalid, output = _run_records([minimal_record(supersedes=value)], validators)
    assert (valid, invalid) == (0, 1)
    assert "supersedes" in output


def test_null_equals_omitted_for_new_fields(validators):
    explicit = minimal_record(cost_basis=None, attempt=None, supersedes=None)
    valid, invalid, output = _run_records([explicit, minimal_record()], validators)
    assert (valid, invalid) == (2, 0), output


def test_superseded_example_links_explicitly():
    first, second = _example_documents(EXAMPLES / "superseded-lineage.json")
    assert first["request_id"] == second["request_id"]
    assert "supersedes" not in first
    assert second["supersedes"] == first["alr_id"]


def test_attempts_example_is_two_counted_records():
    records = _example_documents(EXAMPLES / "attempts-summed.json")
    assert len({r["request_id"] for r in records}) == 1
    assert [r["attempt"] for r in records] == [1, 2]
    assert all(r.get("supersedes") is None for r in records)
    assert sum(r["cost_usd"] for r in records) == pytest.approx(0.0999)


# --- amendment: turn_index, parent link, widened tags, alr-tag/0.1 ---


def tag_event(**overrides):
    event = {
        "alr_schema": "alr-tag/0.1",
        "tag_id": "t1",
        "tag": "effort:ACME-26-C-0001",
        "action": "add",
        "request_id": "q1",
        "alr_id": None,
        "tagged_by": "h1",
        "tagged_at": "2026-08-13T00:00:00Z",
        "reason": None,
    }
    event.update(overrides)
    return event


@pytest.mark.parametrize(
    "name", ["turn-chain", "child-included", "child-cost-in-parent", "tag-amendments"]
)
def test_examples_are_valid(validators, name):
    docs = json.loads((OPENALR_ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    valid, invalid, out = _run_records(docs, validators)
    assert (invalid, valid) == (0, len(docs)), out


def test_tag_example_holds_every_tag_event_shape():
    docs = json.loads((OPENALR_ROOT / "examples" / "tag-amendments.json").read_text(encoding="utf-8"))
    events = [d for d in docs if d["alr_schema"] == "alr-tag/0.1"]
    assert [e["action"] for e in events].count("add") >= 3
    assert any(e["action"] == "remove" for e in events)
    assert any(e.get("alr_id") for e in events)


@pytest.mark.parametrize("tag", ["effort:ACME-26-C-0001", "phase:ACME-26-C-0001.1:x", "a_b-c", "x" * 128])
def test_d_b_widened_tag_pattern_accepts(validators, tag):
    valid, invalid, out = _run_records([minimal_record(tags=[tag]), tag_event(tag=tag)], validators)
    assert (valid, invalid) == (2, 0), out


@pytest.mark.parametrize("tag", ["has space", "a/b", "", "x" * 129, "café"])
def test_d_b_widened_tag_pattern_rejects(validators, tag):
    valid, invalid, out = _run_records([minimal_record(tags=[tag]), tag_event(tag=tag)], validators)
    assert (valid, invalid) == (0, 2), out


def test_new_record_fields_accepted_and_nullable(validators):
    fields = dict(turn_index=2, parent_request_id="q0", parent_inclusion="cost_in_parent")
    nulls = dict(turn_index=None, parent_request_id=None, parent_inclusion=None)
    for value in (1, 7):
        assert _run_records([minimal_record(turn_index=value)], validators)[:2] == (1, 0)
    for extra in (fields, nulls):
        assert _run_records([minimal_record(**extra)], validators)[:2] == (1, 0)
    for value in ("separate", "included_in_parent", "cost_in_parent"):
        assert _run_records([minimal_record(parent_inclusion=value)], validators)[:2] == (1, 0)


@pytest.mark.parametrize(
    "bad",
    [
        {"turn_index": 0},
        {"turn_index": "1"},
        {"turn_index": 1.5},
        {"parent_request_id": ""},
        {"parent_request_id": 3},
        {"parent_inclusion": "included"},
        {"parent_inclusion": ""},
    ],
)
def test_new_record_fields_rejected(validators, bad):
    assert _run_records([minimal_record(**bad)], validators)[:2] == (0, 1)


@pytest.mark.parametrize(
    "bad",
    [
        {"action": "toggle"},
        {"action": None},
        {"tag_id": None},
        {"tagged_by": None},
        {"tagged_at": "2026-08-13T00:00:00"},
        {"alr_id": ""},
    ],
)
def test_alr_tag_rejects(validators, bad):
    assert _run_records([tag_event(**bad)], validators)[:2] == (0, 1)


@pytest.mark.parametrize("missing", ["tag_id", "tag", "action", "request_id", "tagged_by", "tagged_at"])
def test_alr_tag_requires(validators, missing):
    event = tag_event()
    del event[missing]
    assert _run_records([event], validators)[:2] == (0, 1)


def test_alr_tag_optional_fields_and_open_world(validators):
    event = tag_event(reason="late audit", alr_id="r1", extra_field=1)
    del event["alr_id"]
    assert _run_records([event, tag_event(reason="x", alr_id="r1", other=2)], validators)[:2] == (2, 0)


def test_alr_tag_unmatched_events_are_not_errors(tmp_path):
    path = tmp_path / "in.jsonl"
    docs = [minimal_record(), tag_event(request_id="never-seen"),
            tag_event(tag_id="t2", alr_id="never-seen-either")]
    path.write_text("\n".join(json.dumps(d) for d in docs) + "\n")
    out = io.StringIO()
    assert validate.main([str(path)], out=out) == 0, out.getvalue()
    assert out.getvalue().splitlines()[-1] == "3 valid, 0 invalid"


# --- third amendment (A1-A7) -------------------------------------------------


@pytest.mark.parametrize("value", ["anthropic", "aws.bedrock", "x_ai", "gcp.vertex_ai", "my-gateway", None])
def test_a1_provider_accepted(validators, value):
    assert _run_records([minimal_record(provider=value)], validators)[:2] == (1, 0)


@pytest.mark.parametrize("value", ["", 3, ["anthropic"], True])
def test_a1_provider_rejected(validators, value):
    valid, invalid, out = _run_records([minimal_record(provider=value)], validators)
    assert (valid, invalid) == (0, 1) and "provider" in out


@pytest.mark.parametrize("value", ["eager", "mined-v1", None])
def test_a2_turn_index_space_accepted(validators, value):
    record = minimal_record(turn_index=3, session_id="s1", turn_index_space=value)
    assert _run_records([record], validators)[:2] == (1, 0)


@pytest.mark.parametrize("value", ["", 1, True, ["eager"]])
def test_a2_turn_index_space_rejected(validators, value):
    valid, invalid, out = _run_records([minimal_record(turn_index_space=value)], validators)
    assert (valid, invalid) == (0, 1) and "turn_index_space" in out


def session_event(**overrides):
    event = {
        "alr_schema": "alr-session/0.1",
        "session_id": "s1",
        "agent_id": "a1",
        "harness": "h",
        "seq": 2,
        "prev_seq": 1,
        "effective_from_turn": 3,
        "from": {"tags": ["project:P1"], "task_class": None, "emitting": True},
        "to": {"tags": ["project:P1"], "task_class": None, "emitting": False},
        "cause": "command",
        "changed_by": "h1",
        "changed_at": "2026-10-20T09:06:00Z",
        "reason": None,
    }
    event.update(overrides)
    return event


def test_a3_session_event_validates_with_optional_fields_omitted(validators):
    event = session_event()
    del event["changed_by"], event["reason"]
    first = session_event(seq=1, prev_seq=None, cause="config", extra_field=1)
    assert _run_records([event, first], validators)[:2] == (2, 0)


@pytest.mark.parametrize("cause", ["command", "door_verb", "config", "producer-specific"])
def test_a3_session_cause_is_producer_extensible(validators, cause):
    assert _run_records([session_event(cause=cause)], validators)[:2] == (1, 0)


@pytest.mark.parametrize(
    "missing",
    ["session_id", "agent_id", "harness", "seq", "prev_seq", "effective_from_turn",
     "from", "to", "cause", "changed_at"],
)
def test_a3_session_event_requires(validators, missing):
    event = session_event()
    del event[missing]
    assert _run_records([event], validators)[:2] == (0, 1)


@pytest.mark.parametrize(
    "bad",
    [
        {"seq": 0}, {"seq": "2"}, {"seq": True}, {"prev_seq": 0},
        {"effective_from_turn": 0}, {"effective_from_turn": None},
        {"to": {"tags": ["project:P1"]}},                       # emitting missing
        {"to": {"emitting": True}},                             # tags missing
        {"to": {"tags": ["a", "a"], "emitting": True}},         # repeated tag
        {"to": {"tags": ["has space"], "emitting": True}},
        {"to": {"tags": [], "emitting": "no"}},
        {"to": {"tags": [], "task_class": "Bad Class", "emitting": True}},
        {"cause": ""}, {"cause": None},
        {"changed_at": "2026-10-20T09:06:00"},
        {"session_id": ""}, {"agent_id": ""},
    ],
)
def test_a3_session_event_rejects(validators, bad):
    assert _run_records([session_event(**bad)], validators)[:2] == (0, 1)


@pytest.mark.parametrize("prev", [2, 3])
def test_a3_prev_seq_must_be_below_seq(validators, prev):
    valid, invalid, out = _run_records([session_event(seq=2, prev_seq=prev)], validators)
    assert (valid, invalid) == (0, 1) and "prev_seq" in out


def _write(tmp_path, docs):
    path = tmp_path / "in.jsonl"
    path.write_text("\n".join(json.dumps(d) for d in docs) + "\n")
    return path


def test_a3_resend_and_sequence_gap_are_not_errors(tmp_path):
    # seq 2 sent twice (identical) and seq 5 following a seq 4 that never arrived.
    docs = [session_event(), session_event(), session_event(seq=5, prev_seq=4)]
    out = io.StringIO()
    assert validate.main([str(_write(tmp_path, docs))], out=out) == 0, out.getvalue()
    assert out.getvalue().splitlines()[-1] == "3 valid, 0 invalid"


def test_a3_two_different_events_under_one_key_are_flagged(tmp_path):
    docs = [session_event(), session_event(reason="different content")]
    out = io.StringIO()
    assert validate.main([str(_write(tmp_path, docs))], out=out) == 1
    lines = out.getvalue().splitlines()
    assert ":2: session:" in lines[0] and "(session_id, seq)" in lines[0]
    assert lines[-1] == "2 valid, 0 invalid, 1 lineage flag"


def test_a3_session_example_holds_a_stopped_span():
    docs = _example_documents(EXAMPLES / "session-gap.json")
    events = [d for d in docs if d["alr_schema"] == "alr-session/0.1"]
    assert any(e["to"]["emitting"] is False for e in events)
    assert events[0]["prev_seq"] is None
    records = [d for d in docs if d["alr_schema"] == "alr/0.1"]
    assert {r["turn_index_space"] for r in records} == {"eager"}


@pytest.mark.parametrize(
    "tags",
    [
        ["project:P1", "task:P1:design", "client:acme", "cost_center:eng"],
        ["project:P1", "Project:P2"],          # keys compare byte-wise: Project is free
        ["project:P1", "projects:P2"],          # a different key
        ["project", "project:P1"],              # no ':' -> a free tag
        ["task:P1:a", "phase:x", "phase:y"],    # only reserved keys are single-valued
    ],
)
def test_a4_one_value_per_reserved_key_accepted(validators, tags):
    assert _run_records([minimal_record(tags=tags)], validators)[:2] == (1, 0)


@pytest.mark.parametrize(
    "tags",
    [["project:P1", "project:P2"], ["task:P1:a", "task:P1:b"], ["client:a", "client:b"],
     ["cost_center:a", "cost_center:b", "project:P1"]],
)
def test_a4_two_values_of_a_reserved_key_rejected(validators, tags):
    valid, invalid, out = _run_records([minimal_record(tags=tags)], validators)
    assert (valid, invalid) == (0, 1) and "reserved key" in out and "$.tags" in out


def test_a4_session_state_obeys_the_one_value_rule(validators):
    bad = session_event(to={"tags": ["client:a", "client:b"], "emitting": True})
    valid, invalid, out = _run_records([bad], validators)
    assert (valid, invalid) == (0, 1) and "$.to.tags" in out


_A4_TAG_LISTS = [
    ["project:A", "project:B"],
    ["project:A", "project:A"],             # a repeated tag is still two tags
    ["task:P1:a", "task:P1:b"],
    ["client:a", "client:b"],
    ["cost_center:a", "cost_center:b"],
    ["work_type:build", "work_type:review"],
    ["project:A", "task:A:x", "client:c", "cost_center:d"],
    ["project:A", "task:A:x", "client:c", "cost_center:d", "work_type:build"],
    ["project:A", "Project:B", "projects:C", "project", "phase:x", "phase:y"],
]


@pytest.mark.parametrize("schema_file", ["alr-0.1.schema.json", "alr-session-0.1.schema.json"])
def test_work_type_is_a_reserved_key_in_both_schemas(schema_file):
    schema = _schema_only(schema_file)
    one = ["project:A", "work_type:build"]
    two = ["project:A", "work_type:build", "work_type:review"]
    if schema_file == "alr-0.1.schema.json":
        assert schema.is_valid(minimal_record(tags=one))
        assert not schema.is_valid(minimal_record(tags=two))
    else:
        assert schema.is_valid(session_event(to={"tags": one, "emitting": True}))
        assert not schema.is_valid(session_event(to={"tags": two, "emitting": True}))


def test_work_type_two_values_rejected_by_the_validator(validators):
    tags = ["work_type:build", "work_type:review"]
    valid, invalid, out = _run_records([minimal_record(tags=tags)], validators)
    assert (valid, invalid) == (0, 1) and "reserved key" in out and "work_type" in out


def _schema_only(schema_file):
    """A plain jsonschema validator over one published schema, nothing else."""
    with open(OPENALR_ROOT / "schema" / schema_file, encoding="utf-8") as f:
        schema = json.load(f)
    return jsonschema.Draft202012Validator(schema)


@pytest.mark.parametrize("bad", [["project:A", "project:B"], ["cost_center:a", "cost_center:b"]])
def test_a4_schema_alone_rejects_two_values_of_a_reserved_key(bad):
    record_schema = _schema_only("alr-0.1.schema.json")
    session_schema = _schema_only("alr-session-0.1.schema.json")
    assert record_schema.is_valid(minimal_record(tags=["project:A"]))
    assert not record_schema.is_valid(minimal_record(tags=bad))
    assert session_schema.is_valid(session_event(to={"tags": ["project:A"], "emitting": True}))
    assert not session_schema.is_valid(session_event(to={"tags": bad, "emitting": True}))


@pytest.mark.parametrize("tags", _A4_TAG_LISTS, ids=str)
def test_a4_schema_and_validator_agree_on_the_one_value_rule(validators, tags):
    schema_verdict = _schema_only("alr-0.1.schema.json").is_valid(minimal_record(tags=tags))
    valid, invalid, out = _run_records([minimal_record(tags=tags)], validators)
    assert schema_verdict == (valid == 1), out
    if not schema_verdict:
        assert "reserved key" in out and "Too many" not in out


def test_a4_tag_event_with_a_reserved_key_validates(validators):
    assert _run_records([tag_event(tag="project:P2")], validators)[:2] == (1, 0)


def test_interrupted_turn_example_holds_its_shapes(validators):
    docs = json.loads((EXAMPLES / "interrupted-turn.json").read_text(encoding="utf-8"))
    assert _run_records(docs, validators)[:2] == (len(docs), 0)
    assert {d["outcome"] for d in docs} == {"ok", "interrupted"}
    assert all(any(t.startswith("cost_center:") for t in d["tags"]) for d in docs)
    assert all(d["credential"]["id"] for d in docs)


@pytest.mark.parametrize("outcome", ["ok", "error", "timeout", "blocked", "hitl_escalated", "interrupted"])
def test_a5_outcome_enum(validators, outcome):
    assert _run_records([minimal_record(outcome=outcome)], validators)[:2] == (1, 0)


@pytest.mark.parametrize("outcome", ["cancelled", "Interrupted", "aborted", None])
def test_a5_outcome_rejects_others(validators, outcome):
    assert _run_records([minimal_record(outcome=outcome)], validators)[:2] == (0, 1)


@pytest.mark.parametrize(
    "credential",
    [
        {"kind": "api_key", "id": "key-id-0042"},
        {"kind": "subscription", "label": "team-a-seat"},
        {"label": "team-a-prod"},                      # kind not stated
        {"kind": "workspace", "id": "wrk-1", "label": "eng", "x_extra": 1},
        {"kind": "other", "id": "plan-9", "label": None},
        {"kind": None, "id": None, "label": "only-label"},
        None,
    ],
)
def test_a7_credential_accepted(validators, credential):
    assert _run_records([minimal_record(credential=credential)], validators)[:2] == (1, 0)


@pytest.mark.parametrize(
    "credential",
    [
        {},                                            # neither id nor label
        {"kind": "api_key"},
        {"kind": "api_key", "id": None, "label": None},
        {"kind": "password", "label": "x"},
        {"id": ""}, {"label": ""},
        {"id": 42},
        "team-a-prod",
        ["team-a-prod"],
    ],
)
def test_a7_credential_rejected(validators, credential):
    valid, invalid, out = _run_records([minimal_record(credential=credential)], validators)
    assert (valid, invalid) == (0, 1) and "credential" in out


# fix2 (QA MEDIUM): the reserved-key check runs before schema errors are
# reported, so a malformed session state or tag list must surface as a
# schema error on its own line -- never an exception that aborts the stream.
def _malformed_then_valid(malformed, following, validators):
    lines = [json.dumps(malformed), json.dumps(following)]
    out = io.StringIO()
    valid, invalid = validate.validate_stream(lines, validators, filename="s.jsonl", out=out)
    return valid, invalid, out.getvalue()


@pytest.mark.parametrize(
    "side, value",
    [("from", "bad"), ("to", "bad"), ("to", True), ("to", 1), ("to", ["x"])],
)
def test_fix2_malformed_session_state_is_a_schema_error(validators, side, value):
    valid, invalid, out = _malformed_then_valid(
        session_event(**{side: value}), session_event(seq=3, prev_seq=2), validators
    )
    assert (valid, invalid) == (1, 1)
    assert f"s.jsonl:1: $.{side}: " in out and "is not of type 'object'" in out
    assert "s.jsonl:2:" not in out


@pytest.mark.parametrize(
    "side, tags", [("from", "project:A"), ("to", [1, ["x"], {"k": "v"}, None])]
)
def test_fix2_malformed_session_tags_are_a_schema_error(validators, side, tags):
    state = {"tags": tags, "task_class": None, "emitting": True}
    valid, invalid, out = _malformed_then_valid(
        session_event(**{side: state}), session_event(seq=3, prev_seq=2), validators
    )
    assert (valid, invalid) == (1, 1)
    assert f"s.jsonl:1: $.{side}.tags" in out and "s.jsonl:2:" not in out


@pytest.mark.parametrize("tags", ["project:A", [1, ["x"], {"k": "v"}, None], {"project": "A"}])
def test_fix2_malformed_record_tags_are_a_schema_error(validators, tags):
    valid, invalid, out = _malformed_then_valid(
        minimal_record(tags=tags), minimal_record(alr_id="r2"), validators
    )
    assert (valid, invalid) == (1, 1)
    assert "s.jsonl:1: $.tags" in out and "s.jsonl:2:" not in out


def test_subagent_parent_turn_example_names_a_request_id(validators):
    docs = json.loads((EXAMPLES / "subagent-parent-turn.json").read_text(encoding="utf-8"))
    assert _run_records(docs, validators)[:2] == (len(docs), 0)
    request_ids = {d["request_id"] for d in docs}
    child = next(d for d in docs if "parent_request_id" in d)
    assert child["parent_request_id"] in request_ids
    assert child["parent_request_id"] != child["session_id"]


def test_interrupted_no_usage_example_is_unknown_cost_and_partial(validators):
    doc = json.loads((EXAMPLES / "interrupted-no-usage.json").read_text(encoding="utf-8"))
    assert _run_records([doc], validators)[:2] == (1, 0)
    assert doc["outcome"] == "interrupted"
    assert doc["cost_usd"] is None
    assert doc["cost_is_partial"] is True


def test_empty_session_example_has_a_known_zero_cost(validators):
    doc = json.loads((EXAMPLES / "empty-session.json").read_text(encoding="utf-8"))
    assert _run_records([doc], validators)[:2] == (1, 0)
    assert doc["cost_usd"] == 0
    assert doc["cost_is_partial"] is False
    assert not any(doc["tokens"].values())


# --- A14: cost_allocation -------------------------------------------------


@pytest.mark.parametrize("value", ["token-weighted", None])
def test_a14_cost_allocation_accepted(validators, value):
    record = minimal_record(cost_usd=0.01, cost_allocation=value)
    assert _run_records([record], validators)[:2] == (1, 0)


def test_a14_cost_allocation_absent_accepted(validators):
    assert _run_records([minimal_record(cost_usd=None)], validators)[:2] == (1, 0)


@pytest.mark.parametrize("value", ["", 1, True, ["token-weighted"]])
def test_a14_cost_allocation_rejected(validators, value):
    record = minimal_record(cost_usd=0.01, cost_allocation=value)
    valid, invalid, out = _run_records([record], validators)
    assert (valid, invalid) == (0, 1) and "cost_allocation" in out


def test_a14_cost_allocation_with_null_cost_rejected(validators):
    record = minimal_record(cost_usd=None, cost_allocation="token-weighted")
    valid, invalid, out = _run_records([record], validators)
    assert (valid, invalid) == (0, 1) and "cost_usd" in out


def test_a14_null_allocation_with_null_cost_accepted(validators):
    record = minimal_record(cost_usd=None, cost_allocation=None)
    assert _run_records([record], validators)[:2] == (1, 0)


def test_a14_example_shares_sum_to_the_session_total(validators):
    docs = _example_documents(EXAMPLES / "allocated-turns.json")
    assert len(docs) == 2
    assert all(d["cost_allocation"] == "token-weighted" for d in docs)
    assert round(sum(d["cost_usd"] for d in docs), 10) == 0.06
    assert _run_records(docs, validators)[:2] == (2, 0)


def test_a16_coarsened_timestamps_validate(validators):
    docs = _example_documents(EXAMPLES / "allocated-turns.json")
    ts_keys = ("emitted_at", "started_at", "finished_at")
    instants = sorted({d[k] for d in docs for k in ts_keys if k in d})
    # coarsen: UTC date, order within the day kept as the fractional rank
    rank = {t: f"{t[:10]}T00:00:00.{i:06d}Z" for i, t in enumerate(instants, 1)}
    for d in docs:
        for k in ts_keys:
            if k in d:
                d[k] = rank[d[k]]
    assert _run_records(docs, validators)[:2] == (len(docs), 0)
    # order is preserved as instants, not just as strings
    from datetime import datetime
    def _at(t):
        return datetime.fromisoformat(t.replace("Z", "+00:00"))
    for a in instants:
        for b in instants:
            assert (_at(a) < _at(b)) == (_at(rank[a]) < _at(rank[b]))
    docs[0]["emitted_at"] = "2026-08-13T00:00:00.NNNNNNZ"
    assert _run_records(docs, validators)[0] == len(docs) - 1


def _coarsen(instants):
    # rank within each UTC day over the whole set; exact midnight is rank 0
    from datetime import datetime
    at = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))
    out, n, day = {}, 0, None
    for t in sorted(set(instants), key=at):
        d = at(t).date().isoformat()
        if d != day:
            day, n = d, 0
        if at(t).time() == datetime.min.time():
            out[t] = f"{d}T00:00:00Z"
            continue
        n += 1
        out[t] = f"{d}T00:00:00.{n:06d}Z"
    return out, at


def test_a16_midnight_keeps_inclusive_comparisons():
    times = ["2026-08-13T00:00:00Z", "2026-08-12T23:59:59Z",
             "2026-08-13T00:00:01Z", "2026-08-13T13:45:00Z"]
    rank, at = _coarsen(times)
    assert rank["2026-08-13T00:00:00Z"] == "2026-08-13T00:00:00Z"
    T = at("2026-08-13T00:00:00Z")  # a date-boundary as-of instant
    for t in times:
        assert (at(t) <= T) == (at(rank[t]) <= T)
        assert (at(t) < T) == (at(rank[t]) < T)


def test_a16_rank_width_is_fixed_and_may_exceed_the_minimum():
    # This test DOCUMENTS the rank-width rule; it does not pin behaviour.
    # No tool implements coarsening, and the Decimals are built here, so
    # the test passes whatever the spec text or any tool says.
    # ranks 9 and 10 of one day: the minimum width is 2 digits. Fractional
    # seconds compare as numbers, so compare them as decimals.
    from decimal import Decimal
    def frac(n, width):
        return Decimal("0." + f"{n:0{width}d}")
    for width in (2, 6):  # the minimum, and a publisher that always writes 6
        assert frac(9, width) < frac(10, width)
    # a width that varies across the set breaks the order: .9 is later than .10
    assert frac(9, 1) > frac(10, 2)


# --- A17: cost_share_usd --------------------------------------------------


def _child(**overrides):
    return minimal_record(
        parent_request_id="p1", parent_inclusion="cost_in_parent", **overrides)


@pytest.mark.parametrize("share", [0, 0.024, None])
def test_a17_cost_share_accepted_on_cost_in_parent(validators, share):
    record = _child(cost_usd=None, cost_share_usd=share)
    assert _run_records([record], validators)[:2] == (1, 0)


@pytest.mark.parametrize("value", [-0.01, "0.01", True])
def test_a17_cost_share_bad_value_rejected(validators, value):
    record = _child(cost_usd=None, cost_share_usd=value)
    valid, invalid, out = _run_records([record], validators)
    assert (valid, invalid) == (0, 1) and "cost_share_usd" in out


@pytest.mark.parametrize("inclusion", ["separate", "included_in_parent"])
def test_a17_cost_share_only_with_cost_in_parent(validators, inclusion):
    record = minimal_record(cost_usd=None, parent_request_id="p1",
                            parent_inclusion=inclusion, cost_share_usd=0.01)
    valid, invalid, out = _run_records([record], validators)
    assert (valid, invalid) == (0, 1) and "parent_inclusion" in out


def test_a17_cost_share_without_parent_inclusion_rejected(validators):
    record = minimal_record(cost_usd=None, cost_share_usd=0.01)
    assert _run_records([record], validators)[:2] == (0, 1)


def test_a17_null_cost_share_needs_no_cost_in_parent(validators):
    record = minimal_record(cost_usd=None, cost_share_usd=None)
    assert _run_records([record], validators)[:2] == (1, 0)


def test_a17_old_cost_in_parent_child_with_a_number_still_validates(validators):
    assert _run_records([_child(cost_usd=0.02)], validators)[:2] == (1, 0)


def test_a17_allocation_accepted_with_a_share_and_null_cost(validators):
    record = _child(cost_usd=None, cost_share_usd=0.01, cost_allocation="token-weighted")
    assert _run_records([record], validators)[:2] == (1, 0)


def test_a17_allocation_with_neither_cost_nor_share_rejected(validators):
    record = _child(cost_usd=None, cost_share_usd=None, cost_allocation="token-weighted")
    assert _run_records([record], validators)[:2] == (0, 1)


def test_a17_example_shape(validators):
    docs = _example_documents(EXAMPLES / "turn-shares.json")
    session, *turns = docs
    assert session["cost_usd"] == 0.06 and len(turns) == 2
    assert all(t["cost_usd"] is None and t["parent_inclusion"] == "cost_in_parent"
               and t["parent_request_id"] == session["request_id"] for t in turns)
    assert [t.get("cost_allocation") for t in turns] == [None, "token-weighted"]
    assert round(sum(t["cost_share_usd"] for t in turns), 10) == session["cost_usd"]
    assert _run_records(docs, validators)[:2] == (3, 0)
