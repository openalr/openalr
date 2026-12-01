# OpenALR

OpenALR is an open schema for **Agent Labor Records (ALRs)** — one
metadata-only record per executed agent task: who worked, what it
consumed, what it cost, what it was worth, and how it ended. It is the
unit of account for agent labor: the line item on the phone bill, not the
transcript of the call. An ALR describes work; it never contains the work
— no prompt content, no response content, no tool inputs or outputs.

OpenALR is maintained by Kochab Agentics LLC.

OpenALR is runtime-neutral and vendor-neutral: any harness, gateway,
orchestrator, or agent framework that executes a request on behalf of a
principal can emit one.

## What's in this repo

- [`SPEC.md`](SPEC.md) — the full v0.1 specification: the record schema,
  its required and optional fields, the append-only amendment events
  (grades, cost corrections, tags), the session event (tag state and
  metering gaps), supersede semantics, and the open-world extension rule.
- [`schema/`](schema) — JSON Schema definitions for the record
  (`alr-0.1.schema.json`), its three amendment events
  (`alr-grade-0.1.schema.json`, `alr-cost-0.1.schema.json`,
  `alr-tag-0.1.schema.json`), the session event
  (`alr-session-0.1.schema.json`), and the plan and acceptance documents
  (`alr-plan-0.1.schema.json`, `alr-acceptance-0.1.schema.json`, SPEC §9).
- [`tools/validate.py`](tools/validate.py) — a reference validator for
  JSONL files of records or amendment events, including a record-set
  check that flags lineage links consumers ignore.
- [`tools/totals.py`](tools/totals.py) — a reference consumer: resolves
  supersession and cost corrections and prints each request's effective
  cost per `cost_basis` (SPEC §3.2.1, §4.1).
- [`examples/`](examples) — real, curated example records and amendment
  lineages, with a short guide to what each one illustrates.
- [`tests/`](tests) — the fixture-backed test suite for the validator and
  schemas.

## Quickstart

Validate your own JSONL file of ALR records:

```bash
python tools/validate.py your-records.jsonl
```

The validator exits non-zero and prints one error per invalid line if any
record fails schema validation.

## Status

v0.1, pre-1.0 — see [VERSIONING.md](VERSIONING.md) for the compatibility
policy.

## License

Apache License 2.0 — see [LICENSE](LICENSE).
