# ALR to AUDR mapping (informative)

Status: informative. This document adds no requirement to the OpenALR
spec ([SPEC.md](../SPEC.md)); where it disagrees with SPEC.md, SPEC.md
wins.

- **Source format:** `alr/0.1` records, with the `alr-tag/0.1`,
  `alr-cost/0.1` and `alr-session/0.1` events resolved first (SPEC §3,
  §4).
- **Target format:** the Agent Usage Detail Record, AUDR 1.1.0 (released
  2026-10-12; JSON Schema 2020-12; its `$id` is the published v1.1.0
  schema).
- **Sources read:** AUDR specification v1.1.0 (the openaudr/audr
  repository: spec/audr.schema.json, spec/SPEC.md, spec/CHANGELOG.md),
  read 2026-10-26. Last AUDR spec commit seen:
  `1d6ec2479bac5e2b81b79278e7369681723a3877`.

## 1. Shape of the two formats

An ALR is one record per executed request or turn: an aggregate. An AUDR
record is one record per operation (one span of a run). Projecting ALR to
AUDR therefore produces one AUDR record per ALR, carrying the sums the ALR
holds. An ALR cannot be split back into the model calls it covers, because
it records `llm_calls` as a count only. Going the other way, a consumer
that folds many AUDR records into one ALR sums their counters.

AUDR's top level is closed (it admits no unknown top-level member), so
ALR-only fields cannot ride along as extension members; they either map to
`attribution.labels` or they are dropped (section 9).

## 2. Field table

"AUDR req" is the AUDR side's required-ness as the research read it. A
required AUDR field with no ALR source is a gap the projector fills from
its own configuration; where an ALR field is itself optional, the AUDR
record cannot be produced without a value from somewhere.

| ALR field | AUDR field | Type | AUDR req | Transform |
|---|---|---|---|---|
| `alr_id` | `record_id` | string, 8 to 64 chars | yes | Copy. If an ALR id is outside 8 to 64 characters, the projector derives a stable id and keeps the ALR id as a label (section 8). |
| `supersedes` | `corrects` | string, 8 to 64 chars | no | When the superseded record was already projected, emit the superseding record with a fresh `record_id` and `corrects` set to the earlier projection's `record_id`. See section 7. |
| `harness` | `emitter.name` | string | yes | Copy. If absent, the projector names itself or its configured emitter. |
| `harness_version` | `emitter.version` | string | yes | Copy. If absent, the projector's own version. |
| (none) | `emitter.component` | enum `harness`, `router`, `provider` | yes | Constant `harness` (an ALR is written by the thing that ran the agent). |
| `finished_at` | `timing.event_time` | RFC 3339 date-time | yes | Copy. AUDR's own text is inconsistent about whether this is the invocation time or the completion time (stream termination for streams); `finished_at` is the nearer reading. |
| `wall_ms` | `timing.duration_ms` | integer >= 0 | no | Copy. |
| `started_at`, `assigned_at`, `emitted_at` | none | | | Not mapped. `timing.received_time` is set by the AUDR sink and is never filled by a projector. |
| `provider` | `resource.provider` | string, pattern `^[a-z0-9-]+$` | yes | Slug translation, section 3. A record with no `provider` cannot be projected unless the projector is configured with a default. |
| (none) | `resource.type` | enum `model`, `tool` | yes | Constant `model`. |
| (none) | `resource.operation` | enum | yes | Constant `generation`. |
| (none) | `resource.modality` | enum `text`, `image`, `audio`, `multimodal` | yes when type is `model` | Not established by ALR. A projector states its assumption (commonly `text`); ALR does not record modality. |
| `model` | `resource.name` | string, at least 1 char | yes | Copy verbatim; AUDR says the model id is not normalized. Absent `model`: no value, and the record cannot be projected without one. |
| `models` | none | | | Not mapped. An ALR with several models has one combined `tokens` object and no per-model split, so only the primary `model` is projected and the others are lost. |
| `credential.label` | `resource.key_name` | string | no | Copy; both are labels, never key material. `credential.id` and `credential.kind` have no AUDR field. |
| `request_id`, `parent_request_id`, `session_id` | `run.run_id`, `run.span_id`, `run.parent_span_id` | strings | `run_id` and `span_id` yes | Section 6. |
| `agent_id` | `run.name` | string | no | Nearest field; AUDR has no agent identity (section 5). |
| `outcome` | `run.outcome`, `run.error_code` | enums | no | Section 5. |
| `tokens.*` | `usage.llm.*_tokens` | integers >= 0 | at least one counter | Section 4. |
| `llm_calls` | `usage.llm.requests` | integer | no | Copy. |
| `cost_usd` | `cost.total_cost` | number >= 0 | yes inside `cost` | Section 4.1. |
| (none) | `cost.currency` | string, pattern `^[A-Z]{3}$` | yes inside `cost` | Constant `USD` (SPEC §2: every ALR money figure is US dollars). |
| (none) | `attribution.environment` | enum `production`, `staging`, `development`, `test`, `evaluation` | required by AUDR prose | Not in ALR. Projector configuration supplies it; `synthetic: true` SHOULD NOT be projected as `production` (suggested: `test` or `evaluation`). AUDR ignores a missing value in rating; whether its schema requires it was not confirmed. |
| (none) | `attribution.account_id` | string | yes when environment is `production` | Not in ALR. Projector configuration supplies it. |
| `tags` (effective) | `attribution.labels` | object | no | Section 8. |
| `session_id`, `conversation_id`, `chain_id`, `task_class`, `origin_kind` | `attribution.labels` | object | no | Optional labels, section 8. |
| (none) | `spec_version` | string, pattern `^1\.\d+\.\d+$` | yes | Constant `1.1.0`. |

## 3. Provider slug translation

ALR `provider` follows the OpenTelemetry `gen_ai.provider.name`
well-known values where one applies (SPEC §2.2). Those values use dots and
underscores. AUDR's `resource.provider` pattern `^[a-z0-9-]+$` allows only
lower-case letters, digits and hyphens, so a value such as `aws.bedrock`
is rejected as written.

The research did not establish AUDR's canonical slug for any particular
provider ("not established (research gap)"). The table below applies one
mechanical rule, and the slug column is DERIVED by that rule, not read
from AUDR:

> Lower-case the OTel value, replace every `.` and `_` with `-`, then
> check the result against `^[a-z0-9-]+$`.

| ALR `provider` (OTel well-known value) | Derived AUDR slug |
|---|---|
| `openai` | `openai` |
| `anthropic` | `anthropic` |
| `cohere` | `cohere` |
| `perplexity` | `perplexity` |
| `deepseek` | `deepseek` |
| `groq` | `groq` |
| `mistral` (main branch) / `mistral_ai` (older page) | `mistral` / `mistral-ai` |
| `moonshot_ai` | `moonshot-ai` |
| `x_ai` | `x-ai` |
| `aws.bedrock` | `aws-bedrock` |
| `gcp.vertex_ai` | `gcp-vertex-ai` |
| `gcp.gen_ai` | `gcp-gen-ai` |
| `gcp.gemini` | `gcp-gemini` |
| `azure.ai.inference` | `azure-ai-inference` |
| `azure.ai.openai` | `azure-ai-openai` |
| `ibm.watsonx.ai` | `ibm-watsonx-ai` |

Rules around the table:

- A provider value outside the OTel list is run through the same rule. If
  the result still fails the pattern, the projector omits the record or
  uses a configured override; it never writes a value the pattern rejects.
- If AUDR publishes canonical slugs that differ from the derived ones, the
  published slug wins and this table is corrected (verification item 3).
- `self-hosted` is an AUDR value for host-executed tools; an ALR model
  record never maps to it.
- Reverse direction (AUDR to ALR): carry the AUDR slug in `provider`
  unless a reverse lookup to an OTel well-known value is configured. The
  mechanical rule is not reversible (`x-ai` could have been `x_ai` or
  `x.ai`), so the reverse needs a lookup table, not the rule.

## 4. Token semantics

AUDR counters are disjoint: `input_tokens` is uncached input only (it
excludes cache reads), and `output_tokens` excludes reasoning when
`reasoning_tokens` is present. OTel and ALR count differently, so the
arithmetic is explicit.

ALR (SPEC §2.1): `reasoning` is a breakdown of `output`, already counted
inside it. `input`, `cache_read` and `cache_write` are disjoint and
additive: `tokens.input` excludes cached input tokens, and a producer whose
provider reports an inclusive prompt total subtracts the cache counts
before it writes `input`. ALR's input side therefore already has AUDR's
shape, and the counters map one to one.

| AUDR field | Value |
|---|---|
| `usage.llm.input_tokens` | `input` |
| `usage.llm.output_tokens` | `output - reasoning` (never below 0) |
| `usage.llm.reasoning_tokens` | `reasoning` (omit when the ALR has none) |
| `usage.llm.cache_read_tokens` | `cache_read` |
| `usage.llm.cache_write_tokens` | `cache_write` |

Worked example. An ALR carries `input: 1200`, `output: 900`,
`reasoning: 400`, `cache_read: 5000`, `cache_write: 300`. The AUDR record
carries `input_tokens: 1200`, `output_tokens: 500`, `reasoning_tokens:
400`, `cache_read_tokens: 5000`, `cache_write_tokens: 300`. Summing AUDR
back to the ALR convention gives `output = 500 + 400 = 900`.

- If `reasoning` exceeds `output`, the ALR is internally inconsistent; the
  projector reports it and does not write a negative count.
- An absent ALR key means 0 (SPEC §2.1), not unknown. AUDR says an absent
  counter means unreported. The projector writes the counters that are non-zero
  or present. AUDR requires at least one token property, each a
  non-negative integer, so an ALR with all counters zero (an interrupted
  turn with no usage) is projected with one explicit zero counter,
  `input_tokens: 0`. Note that a zero in an interrupted record is a lower
  bound (SPEC §2.1), and that AUDR reads an all-zero `usage` on a record
  with `corrects` as a void (section 7), so a plain zero-usage record is
  not a restatement. Whether AUDR imposes any further restriction on
  all-zero usage is unverified (verification item 13).
- The projector does no input-side arithmetic. Subtracting the cache
  counts from an inclusive provider total is the ALR producer's duty
  (SPEC §2.1); a projector that did it again would undercount `input`.

### 4.1 Cost and currency

- `cost_usd` maps to `cost.total_cost` and `cost.currency` is `USD`. AUDR
  `total_cost` is the net figure after discounts; ALR `cost_usd` is the
  cost of the work as the producer stated it.
- **`cost_usd: null`:** omit the `cost` object entirely. A null is
  unknown, never zero (SPEC §2.1), and AUDR's `cost` is optional.
- **`cost_basis`:** AUDR has no basis field. A `metered` figure maps to
  `cost.total_cost`. An `api-equivalent` figure is a valuation at list
  price with no money charged (SPEC §2.2), so projecting it as AUDR cost
  would present a valuation as a charge; the suggested lean is to omit
  `cost` and let the AUDR rating side price the tokens. A record with an
  absent `cost_basis` SHOULD NOT be folded into either total silently
  (SPEC §2.2), so the same lean applies. This is a judgment call; a
  deployment that wants the figure carried can place it in
  `attribution.labels` (`cost_basis` and `cost_usd` as label entries).
- **Effective cost:** project the cost after the corrections of SPEC
  §3.2.1 have been applied, or restate with `corrects` (section 7).
- `cost_is_partial`, `pricing_source`, `pricing_version`, `billing_basis`,
  `cost_allocation`, `cost_share_usd`: no AUDR field. They are dropped, or carried as
  labels. A projector that drops `cost_allocation` loses the mark that a
  record's cost is a share of a larger figure; carrying it as a label
  keeps that mark.
- AUDR's gross `cost.llm.*` breakdown, `original_cost`, `discount_amount`
  and `discount_percent` have no ALR source and are omitted.
- `notional_value_usd` has no AUDR field.

## 5. Time, identity, session and agent

- **Time:** `finished_at` is `event_time` and `wall_ms` is `duration_ms`
  (table above). `started_at` has no AUDR field. The AUDR record carries no
  end time, so a consumer cannot recover the start from it.
- **There is no session or agent identity field in AUDR.** The nearest are
  `run.run_id`, `run.span_id`, `run.name` and `emitter.*`.
  - `agent_id` maps to `run.name` (a name, not an identity guarantee).
  - `session_id`, `conversation_id` and `chain_id` map to labels
    (section 8), or `session_id` MAY be the `run_id` (section 6). A
    projector picks one rule and applies it throughout.
  - `attribution.user_id` is pseudonymous in AUDR and has no ALR source;
    `origin_kind` has no field and is at most a label.
- **Outcome.** `run.outcome` (`resolved`, `escalated`, `abandoned`,
  `failed`) is for harness emitters. A suggested mapping, which is a
  judgment and not a spec requirement:

  | ALR `outcome` | AUDR `run.outcome` | `run.error_code` (at most 32 chars) |
  |---|---|---|
  | `ok` | `resolved` | none |
  | `hitl_escalated` | `escalated` | none |
  | `interrupted` | `abandoned` | none |
  | `error` | `failed` | `error` |
  | `timeout` | `failed` | `timeout` |
  | `blocked` | `failed` | `blocked` |

  AUDR reports usage even on failure, so a failed ALR is still projected.

## 6. Run, span, parent and double counting

AUDR names `run.run_id` as identical across a run, including spawned
agents, `run.span_id` as unique per operation (the pair `(run_id,
span_id)` is the merge key), and `run.parent_span_id` as the link for
nested tools and spawned agents. AUDR states NO rule that says whether a
parent's figures include a child's: a mapper cannot assume a parent record
is a rollup.

Projection rules:

- `run.span_id` = the ALR's `alr_id`. Several ALRs may share a
  `request_id` (turns, re-runs), so the request id is not unique per
  operation; the `alr_id` is (SPEC §2).
- `run.run_id` = the `request_id` of the root of the parent chain: follow
  `parent_request_id` to the record that has none, and use that record's
  `request_id`. A record with no parent is its own root. (A projector that
  prefers one run per session MAY use `session_id` instead; it must do so
  for every record.) AUDR requires `run_id` to be 8 to 64 characters.
- `run.parent_span_id` = the `alr_id` of the parent's record. ALR's
  `parent_request_id` is a request id (SPEC §2.2), AUDR wants a span id, so
  the projector resolves it through the record set. When several current
  records share that `request_id`, the choice is the projector's (the
  latest current record is a reasonable one). When the parent record cannot
  be resolved, omit `parent_span_id`.

**Inclusion.** ALR's `parent_inclusion` has no AUDR equivalent, and AUDR
cannot express "this child's cost is already inside its parent". To keep a
total computed over the AUDR records from double-counting, the projector
applies the ALR rule (SPEC §4) BEFORE emitting, and emits records that are
already additive:

| ALR child | What the projector emits |
|---|---|
| `separate`, absent, or parent unresolved | A normal AUDR record: tokens and cost both present. An unresolved parent reads as `separate` (SPEC §4); `parent_span_id` is omitted. |
| `cost_in_parent` | An AUDR record with the child's `usage` (its tokens are added) and NO `cost` object, because the parent's cost already covers it. A number in the child's `cost_usd`, and its `cost_share_usd`, are informational and are not projected. |
| `included_in_parent` | NO AUDR record. The parent's tokens and cost already cover the child, and AUDR would otherwise add it a second time. The child is detail of the parent's figures. |

Consequence: an AUDR consumer summing the projection gets the same totals
as an ALR consumer, but it cannot see the dropped `included_in_parent`
children. AUDR defines no convention for carrying a child that must not be
added, so this document defines none.

## 7. Supersession and corrections

- A superseded ALR (SPEC §4.1) is not projected. If the superseded record
  was already projected, the projector emits the superseding record with
  `corrects` naming the earlier projection's `record_id`. AUDR's
  `corrects` is a full restatement, with a fresh `record_id` and the same
  `emitter.component`; an all-zero `usage` marks a void.
- A superseding ALR whose tokens are all zero would project as a
  `corrects` record with all-zero `usage`, which AUDR reads as a void.
  When that ALR carries no cost, the void is the right reading. When it
  carries a cost, the projector MUST NOT emit it as a void, which would
  drop the cost: it reports the record as not projectable to AUDR
  (verification item 13).
- An `alr-cost/0.1` correction changes only cost. The projector emits the
  restated record (`corrects`) with the effective cost of SPEC §3.2.1.
- Grade events (`alr-grade/0.1`), plans and acceptances (SPEC §9) have no
  AUDR counterpart.

## 8. Tags and labels

AUDR `attribution.labels` is an object of at most 20 keys; keys match
`^[a-zA-Z0-9_.-]+$` (1 to 64 chars), values are at most 256 characters,
and the content is non-billable metadata that carries no personal data.
ALR tags are strings of `^[A-Za-z0-9:_.-]{1,128}$`, so a tag cannot be a
label key as written (a colon is not allowed in a key).

- **Effective tags.** Project the tags a record has after the `alr-tag/0.1`
  events are applied (SPEC §3.3.1).
- **Reserved keys (SPEC §2.3).** A tag whose key is `project:`, `task:`,
  `client:`, `cost_center:` or `work_type:` becomes a label whose key is the text before
  the colon and whose value is the text after it:

  | ALR tag | AUDR label |
  |---|---|
  | `project:ACME-2026-14` | `project` = `ACME-2026-14` |
  | `task:ACME-2026-14:design` | `task` = `ACME-2026-14:design` |
  | `client:acme` | `client` = `acme` |
  | `cost_center:engineering` | `cost_center` = `engineering` |

  If a record carries two tags with one reserved key, the key is
  ambiguous (SPEC §2.3); the projector writes neither value.
- **Other keyed tags** (`<key>:<value>` with another key) MAY follow the
  same rule when the key matches the label key pattern.
- **Free tags** (no colon) have no key. A projector either drops them or
  writes them as one label `tags` with the tags joined by commas, truncated
  to 256 characters.
- **Optional extra labels.** `task_class`, `session_id`, `conversation_id`,
  `chain_id`, `origin_kind` and `alr_id` MAY be written as labels of the
  same name. The 20-key limit is shared with the tag labels, so a
  projector reserves the budget and drops the least useful first.
- AUDR's `attribution.feature_id` and `attribution.subscription_id` have
  no ALR source. `task_class` is NOT `feature_id`; SPEC §2.3 keeps them
  distinct from `task:`.
- Labels carry no personal data. ALR tags are free text from the
  originator (SPEC §6); a projector applies the same privacy review it
  applies to ALR before publishing.

## 9. What does not map

**ALR fields with no AUDR home** (dropped, or at most a label):
`alr_schema`, `emitted_at`, `started_at`, `assigned_at`, `runtime`,
`models`, `chain_id`, `conversation_id`, `session_id` (labels only),
`turn_index`, `turn_index_space`, `turns`, `tool_call_count`, `tool_calls`,
`notional_value_usd`, `task_class` (label only), `origin_kind` (label
only), `cost_basis`, `billing_basis`, `pricing_source`, `pricing_version`,
`cost_allocation`, `cost_share_usd`, `cost_is_partial`, `synthetic` (at most `environment`), `attempt`,
`parent_inclusion` (applied by the projector, section 6), `credential.id`,
`credential.kind`, and the amendment events other than tags and costs.

**AUDR fields with no ALR source** (left out, or supplied by projector
configuration): `timing.received_time`; `resource.namespace`, `region`,
`deployment`; tool resources and `usage.tool.*` (an ALR has only the
counts `tool_call_count` and `tool_calls`, with no tool operation
records); embedding, reranking and retrieval operations; image and audio
counters; `x_*` extension counters; `run.step`, `trace_id`, `run_type`,
`error_reason`; `attribution.user_id`, `subscription_id`, `feature_id`;
`cost.llm.*`, `original_cost`, `discount_amount`, `discount_percent`.

**Structural loss, both ways.** ALR to AUDR loses the per-call split and
the per-model split. AUDR to ALR folds many operation records into one
and loses the operation type, the modality and any tool detail.

## Verification

Before this document is published, a human checks each of these against
the raw AUDR files (the research read summaries of them):

1. The 1.1.0 release date, the `$id`, and the latest spec commit
   `1d6ec2479bac5e2b81b79278e7369681723a3877`; and whether a git tag
   exists for 1.1.0.
2. The `spec_version` pattern `^1\.\d+\.\d+$` and the closed top level.
3. AUDR's canonical provider slugs: whether `aws-bedrock`,
   `gcp-vertex-ai`, `x-ai` and the others derived in section 3 are the
   slugs AUDR uses; correct the table if AUDR names them differently.
4. The `resource.provider` pattern `^[a-z0-9-]+$` and the `cost.currency`
   pattern `^[A-Z]{3}$`.
5. The enums: `emitter.component`, `resource.type`, `resource.operation`,
   `resource.modality`, `run.run_type`, `run.outcome`,
   `attribution.environment`.
6. That `usage.llm.input_tokens` excludes cache reads, that `output_tokens`
   excludes reasoning when `reasoning_tokens` is present, and the exact
   property names `cache_read_tokens`, `cache_write_tokens` and
   `reasoning_tokens`.
7. The required lists: top level, `emitter`, `resource`, `run`, `cost`,
   `attribution`; and whether `attribution.environment` is in the schema's
   required array.
8. The `record_id`, `run_id` and `span_id` length limits, the 20-key and
   256-character label limits, and the label key pattern.
9. The `corrects` rules (full restatement, fresh `record_id`, same
   `emitter.component`, all-zero usage as a void).
10. That AUDR states no inclusion or rollup rule for `parent_span_id`.
11. Which timestamp `timing.event_time` denotes (invocation or
    completion).
12. That `usage.llm.requests` is the request counter and that the AUDR
    spec still says the top level is closed.
13. Whether AUDR restricts a record whose only counters are explicit zeros,
    and that a non-correction zero record is not read as a void (item 9)
    (the research establishes non-negative integers and at least one
    property, not at least one positive counter).
