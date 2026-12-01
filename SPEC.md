# OpenALR v0.1 — Agent Labor Record

**Status:** v0.1 (frozen 2026-11-06; errata window to 2026-12-01)
**Schemas:** [`schema/alr-0.1.schema.json`](schema/alr-0.1.schema.json),
[`schema/alr-grade-0.1.schema.json`](schema/alr-grade-0.1.schema.json),
[`schema/alr-cost-0.1.schema.json`](schema/alr-cost-0.1.schema.json),
[`schema/alr-tag-0.1.schema.json`](schema/alr-tag-0.1.schema.json),
[`schema/alr-session-0.1.schema.json`](schema/alr-session-0.1.schema.json),
[`schema/alr-plan-0.1.schema.json`](schema/alr-plan-0.1.schema.json),
[`schema/alr-acceptance-0.1.schema.json`](schema/alr-acceptance-0.1.schema.json)

The key words MUST, MUST NOT, SHOULD, SHOULD NOT, and MAY in this document
are to be interpreted as described in RFC 2119.

## 1. What an ALR is

An **Agent Labor Record (ALR)** is one metadata-only record per executed
agent request or task: who worked, what it consumed, what it cost, what it
was worth, and how it ended. It is the unit of account for agent labor —
the line item on the phone bill, not the transcript of the call.

An ALR describes work; it never contains the work. A record MUST NOT
include prompt content, response content, tool inputs/outputs, or any
other payload of the task itself. Everything in an ALR is metadata:
identifiers, timestamps, counters, and money.

ALRs are runtime-neutral. Any harness, gateway, orchestrator, or agent
framework that executes a request on behalf of a principal can emit one.
The format assumes nothing about how the work was performed — only that
it started, consumed resources, and ended.

## 2. The record (`alr/0.1`)

One JSON object per executed request/task. The `alr_schema` field pins the
schema version and MUST be exactly `"alr/0.1"`.

**Timestamps.** Every timestamp field in this spec — on records and on
the amendment and session events of §3 — MUST be an RFC 3339 `date-time` WITH a UTC
offset: `Z` or `±hh:mm` (e.g. `2026-08-13T01:07:20.785Z`,
`2026-08-13T03:07:20+02:00`). A timestamp without an offset, or one that
is not RFC 3339, makes the record or event invalid. Consumers compare
timestamps as instants, never as strings.

**Record sets.** `alr_id` is unique: a set of records holding two
records with the same `alr_id` is invalid, whether or not the two are
identical. Consumers MUST NOT silently pick one of them.

**Currency.** Every money figure in this spec (`cost_usd` on records and
cost corrections, `notional_value_usd`) is in US dollars by definition.
Converting a figure to another currency is the consumer's job, with an
exchange rate the consumer supplies; a consumer MUST NOT infer a currency
or a rate from a record.

### 2.1 Required fields

These fields form the minimal third-party-compliant core. A record missing
any of them is invalid.

| field | type | semantics |
|---|---|---|
| `alr_id` | string | Unique id of this record. |
| `alr_schema` | `"alr/0.1"` | Schema version pin (constant). |
| `request_id` | string | Unique id of the executed request/task. |
| `agent_id` | string | Stable identifier of the performing agent. |
| `outcome` | enum | `ok` \| `error` \| `timeout` \| `blocked` \| `hitl_escalated` \| `interrupted`. Escalation to a human is a first-class terminal outcome, not an error. `interrupted`: the operator stopped the work before it finished, after it had consumed resources; the record's figures are what was consumed up to the stop, and they count like any other record's. An `interrupted` turn is never left without a record, even when the harness reported no usage for it: the producer emits the record with `cost_usd: null` and `cost_is_partial: true` (§2.1, `cost_is_partial`), and the `tokens` it carries are a lower bound. |
| `emitted_at` | RFC 3339 timestamp | When this record was emitted. |
| `finished_at` | RFC 3339 timestamp | When the work ended. |
| `tokens` | object | Keys `input`, `output`, `cache_read`, `cache_write`, `reasoning` — each an integer ≥ 0, each optional with a default of 0. An absent key means 0, not unknown. `input`, `cache_read` and `cache_write` are DISJOINT and ADDITIVE: `input` excludes cached input tokens, and the three sum to the prompt-side total. A producer whose provider reports an inclusive prompt total (one that counts cached tokens) MUST subtract the cache counts to get `input`. `reasoning` is the ONLY breakdown, and it is a breakdown of `output`: the reasoning tokens are already counted in `output`, so consumers MUST NOT add `reasoning` to `output` (or to any sum that already includes `output`). |
| `cost_usd` | number or null | Cost of the work in USD. `null` means honestly unknown — a cost is NEVER invented. |
| `cost_is_partial` | boolean | `true` when the cost of the work is known to be incompletely captured (e.g. some calls priced, others not). With a number, `cost_usd` is a lower bound. With `cost_usd: null`, the cost is unknown AND the producer knows the captured usage is incomplete (e.g. the harness reported that part of the work's usage could not be applied): this is never a zero cost, and the record's `tokens` are a lower bound. An `interrupted` turn whose harness reported no usage is this case: `cost_usd: null` with `cost_is_partial: true`, and tokens that are absent or zero are a lower bound, not a measured zero. |
| `pricing_source` | enum | `harness_reported` \| `computed` \| `unknown`. How the cost figure was obtained: reported by the execution harness itself, computed by the emitter from token counts and a price book, or honestly unknown — the provenance partner of `cost_usd: null` when an emitter cannot say where a figure would come from. |
| `synthetic` | boolean | `true` marks benchmark, test, or drill work so it can be kept out of economic aggregates. |

### 2.2 Optional fields

Optional fields have defined semantics but may be omitted freely. A field
present with the value `null` is equivalent to the field being omitted:
emitters that serialize a fixed column set MAY write explicit nulls, and
consumers MUST treat the two forms identically. This applies to enum-typed
optional fields too — the schemas admit `null` alongside the listed enum
values (e.g. `origin_kind` accepts `human`, `agent`, `system`, or `null`;
`cost_basis` accepts `metered`, `api-equivalent`, or `null`).

| field | type | semantics |
|---|---|---|
| `runtime` | string | Free-form runtime class of the performing agent (deliberately NOT an enum — new runtimes appear faster than spec versions). |
| `model` | string | Primary model used for the work. |
| `models` | string array | Full list of models used, when more than one. |
| `chain_id` | string | Correlation convenience: id of a multi-hop chain this request belongs to. |
| `conversation_id` | string | Correlation convenience: id of the broader conversation/thread. |
| `harness` | string | Execution harness that ran the work (e.g. a CLI, a gateway, an SDK loop). |
| `harness_version` | string | Harness version; lets economics be scoped to a specific harness release. |
| `provider` | string | The service that served and billed the model calls, e.g. `anthropic`, `openai`, `x_ai`, `aws.bedrock`, `gcp.vertex_ai`. Producers SHOULD use a well-known value of the OpenTelemetry `gen_ai.provider.name` attribute when one applies (§7, [R1]), and MAY use another identifier otherwise. It names the bill the cost sits on: Claude models served through AWS Bedrock are `aws.bedrock`, not `anthropic`. Distinct from `harness` (what ran the agent) and `model` (whose weights). It MUST NOT be an empty string. |
| `assigned_at` | RFC 3339 timestamp | When the request was assigned/queued. |
| `started_at` | RFC 3339 timestamp | When work actually began. |
| `wall_ms` | integer ≥ 0 | Wall-clock duration of the work in milliseconds. |
| `llm_calls` | integer ≥ 0 | Number of model API calls consumed. |
| `turns` | integer ≥ 0 | Number of agentic turns consumed. |
| `tool_call_count` | integer ≥ 0 | Total tool invocations — a useful tool-thrash signal alongside cost. |
| `tool_calls` | array | Per-tool detail; the element shape is emitter-defined in v0.1. |
| `session_id` | string | Harness session correlation id. |
| `notional_value_usd` | number | The shadow price of the work — what the completed task was worth, as distinct from what it cost. This is the spec's flagship extension: cost without value is half a ledger. |
| `task_class` | string | Task classification label; pattern `^[a-z0-9][a-z0-9._:-]{0,63}$`. |
| `tags` | string array | Originator-supplied analysis labels; each item matches `^[A-Za-z0-9:_.-]{1,128}$`. Tags compare byte-wise and are case-sensitive: `Draft` and `draft` are two tags. Tags may be amended after emission by `alr-tag/0.1` events (§3.3). Five tag keys are reserved for allocating cost (§2.3). |
| `origin_kind` | enum | `human` \| `agent` \| `system` — who originated the request. |
| `cost_basis` | enum | `metered` \| `api-equivalent` — what the `cost_usd` figure IS. `metered`: money charged for this work. `api-equivalent`: a valuation of the work at API list prices; no money changed hands for this work. This is the NORMATIVE field for aggregation: consumers summing spend MUST keep `metered` and `api-equivalent` figures separate and MUST NOT add one to the other. Absent means the basis is not stated; such figures SHOULD NOT be folded into either total silently. |
| `billing_basis` | string | INFORMATIVE free text describing the commercial arrangement the work ran under, e.g. `api-key`, `subscription-cli-api-equivalent`. It is a description, not an aggregation key: consumers MUST NOT infer from it whether `cost_usd` was charged — that is what `cost_basis` says. |
| `pricing_version` | string | Opaque reference to the price book used when `pricing_source` is `computed`. When that price book is an edition of a published `alr-prices/0.1` price-book series, producers SHOULD write the edition's dated path together with its sha256 digest, so that equal references name byte-identical price books. Either way, consumers compare it for equality only, never parse it (§7). |
| `cost_allocation` | string or null | Present (non-null) when this record's `cost_usd` is its SHARE of a cost figure obtained for a larger unit of work, not a figure obtained for this record alone: for example a harness that reports only a cumulative session total, split over the session's turns. The value names the allocation method, e.g. `token-weighted`; it is opaque, and consumers compare it for equality only, never parse it. Absent or null means the cost is not an allocation. `pricing_source` still says where the allocated TOTAL came from (`harness_reported` or `computed`). The records that share one allocated total sum exactly to it, so totals over them are exact; a consumer MUST NOT present a single allocated record's `cost_usd` as measured for that record, and SHOULD label it allocated or estimated. On a `cost_in_parent` child, `cost_allocation` qualifies `cost_share_usd` instead (see that row): it names how the share was obtained. Producers MUST NOT emit a non-null `cost_allocation` with neither a `cost_usd` nor a `cost_share_usd`. The field changes no aggregation rule (§3.2.1, §4). A non-null value MUST NOT be an empty string. |
| `cost_share_usd` | number >= 0 or null | Meaningful only when `parent_inclusion` is `cost_in_parent`: this child's share of its parent's cost, in the parent's `cost_basis`. It is a breakdown of a cost the parent already carries and is NEVER added to any total (§3.2.1, §4 are unchanged), so a consumer that sums `cost_usd` gets the right total. Producers MUST NOT emit it on a record whose `parent_inclusion` is not `cost_in_parent`; consumers ignore it there and SHOULD report it. Consumers MAY use the shares to break the parent's cost down by the children's own dimensions (tags, model, turn). A `cost_in_parent` child's share INCLUDES the cost of its own `cost_in_parent` descendants, exactly as a parent's cost includes its children's: when the parent is itself a `cost_in_parent` child, its cost here is its own share, and a grandchild's share is a breakdown of that share, never added beside it. Otherwise the parent's cost here is the parent request's EFFECTIVE cost in that basis (§3.2.1), not one of its records' `cost_usd`; the remainder is that cost minus the sum of its `cost_in_parent` children's shares in the same basis. The remainder stays with the parent's own dimensions and is never spread over the children. A consumer that breaks the cost down SHOULD report a non-zero remainder, and SHOULD report a negative one (shares that exceed the parent's cost) explicitly as such. A non-null `cost_allocation` on the child names how the share was obtained; absent or null means the share was measured for that child. On a child that carries a share, its `cost_basis` and `cost_is_partial` describe the share, and its `pricing_source` says where the parent's figure that the share was measured against or allocated from came from (as for `cost_allocation`, whose `pricing_source` names the source of the allocated total). Absent or null `cost_share_usd` means no share is stated. |
| `attempt` | integer ≥ 1 | The 1-based ordinal of this record among the records its emitter produced for the same `request_id`. FIXED at emission: a published record never changes it, and an emitter MUST NOT re-number records it has already emitted. It counts records, not executions: a re-run of the work and a superseding restatement (§4) each take the next ordinal. Informational only — it orders records; it never implies that one supersedes another (§4). |
| `supersedes` | string | The `alr_id` of the record this one replaces (§4). An emitter sets it ONLY when this record restates and replaces a record it emitted earlier, with the same `request_id` and `agent_id`. It MUST NOT name the record's own `alr_id`, and it MUST NOT be an empty string. |
| `turn_index` | integer ≥ 1 | The 1-based ordinal of this record's turn within its `session_id` for one `agent_id`. FIXED at emission: a superseding restatement of a turn (§4) keeps the `turn_index` of the record it replaces. Informational only — it orders turns; it never implies supersession, and consumers still sum every current record (§4). A record with a `turn_index` SHOULD carry `session_id`. |
| `turn_index_space` | string | How `turn_index` was assigned: the record's turn numbering space. It describes `turn_index` and says nothing without it. `eager`: assigned at turn start, 1-based, in one numbering per `session_id` × `agent_id` that the record's session events (§3.4) share: their `effective_from_turn` counts in the same space. In the `eager` space, numbering keeps advancing through turns that were not metered (§3.4.2): stopping metering does not stop numbering. Other values are producer-defined spaces, compared byte-wise; the value MUST NOT be an empty string. Absent: the space is unspecified (e.g. turn numbers mined from transcripts, where numbering may restart per segment). Consumers MUST NOT join or compare `turn_index` across records whose `turn_index_space` differs (an absent space differs from every stated one), and only `eager` records join session events by turn. |
| `parent_request_id` | string | The `request_id` of the work that spawned this record's work (a subagent, a delegated task). It is a request id, not an `alr_id`: a parent's turn records may be restated (§4), and the request id survives the restatement. For a subagent or delegated record it SHOULD name the `request_id` of the turn that spawned the work (the turn's record, not the session that holds the turn). It MUST be the `request_id` of a record the producer emits or could emit: a producer MUST NOT put any other id there, such as a bare `session_id` (a session has no record of its own), and a producer that cannot name the spawning turn's `request_id` omits the field. It MUST NOT be an empty string. A consumer that finds no record with the named `request_id` reads the child as `separate` whatever its `parent_inclusion` says (§4), and SHOULD surface the unresolved link. |
| `parent_inclusion` | enum | `separate` \| `cost_in_parent` \| `included_in_parent` — how this record's figures relate to its parent's (§4). `separate`: the record's tokens and cost are its own and are both added. `cost_in_parent`: the record's tokens are its own and are added, but its cost is already inside the parent's `cost_usd` and is NEVER added; on such a record producers MUST write `cost_usd: null` (its share of the parent's cost, if known, goes in `cost_share_usd`), and a consumer MUST still never add a number it finds there and SHOULD report it, so files written before this rule stay readable. `included_in_parent`: the parent's tokens and cost already cover this record; neither is added, and the record is detail of the parent's figures. Absent (or null) with a `parent_request_id` means `separate`. Producers MUST NOT emit `parent_inclusion` without `parent_request_id`; a consumer IGNORES the flag on a record with no `parent_request_id` and reads the record as `separate`, so a child with no parent link never vanishes from totals. |
| `credential` | object | Which billing credential the provider charged the work to: an API key, a subscription or a workspace, named but never held (§2.4). |

### 2.3 Reserved tag keys

A tag's **key** is the text before its first `:`, and its **value** is
the text after that `:`. A tag with no `:` is a free tag and has no key.
Keys compare byte-wise, like tags (§2.2): `Project:X` does not carry a
reserved key. Five keys are reserved, named in the words a business
already uses to allocate cost:

| key | value | example |
|---|---|---|
| `project:` | The project code: the job, contract or charge number the work is billed or allocated to. | `project:ACME-2026-14` |
| `task:` | The task under that project: a work-breakdown item, phase or milestone. | `task:ACME-2026-14:design` |
| `client:` | The customer the work is for. | `client:acme` |
| `cost_center:` | The cost center that bears the cost. | `cost_center:engineering` |
| `work_type:` | The kind of work (plan, build, test, review, ...), across tasks; in activity-based costing terms, the activity. | `work_type:review` |

- **One value per reserved key.** A record MUST NOT carry two tags with
  the same reserved key, and neither may the `tags` of a session event's
  state (§3.4). A consumer that finds two tags with the same reserved key
  among a record's effective tags (§3.3.1) MUST treat that key as
  ambiguous for the record, and MUST NOT allocate the record to either
  value silently. An `alr-tag/0.1` event that adds a tag with a reserved
  key REPLACES the record's value for that key (§3.3.1, step 4), so
  re-tagging a record never makes it ambiguous.
- **Required-ness is organization policy.** This spec defines what the
  reserved keys mean, not which of them a record must carry: an
  organization may require `project:` and `task:` on every record, while
  a solo developer may use none. A record without a reserved key is
  valid.
- **Required keys are emitter configuration.** Emitters SHOULD support a
  configured list of required keys, named `required_tags` in the
  emitter's configuration, and SHOULD warn at emission when a record is
  about to be emitted without one of them. In `alr/0.1` this is warn
  only: an emitter MUST NOT refuse to emit, or drop, a record because a
  required key is missing. `required_tags` is configuration, never a
  record field; which keys are required stays the organization's
  policy.
- **An ambiguous required key is present, and reported.** A required
  key is ambiguous when its value cannot be resolved to one value: the
  record carries two or more tags with that key (for a reserved key,
  the ambiguity of the first item above). Ambiguous and missing are
  judged on the record's effective tags (after tag events, §3.3.1), not
  on the tags as first emitted; a required key that is not reserved and
  has more than one value is ambiguous. An ambiguous required key
  SATISFIES `required_tags`: the key is present, and it MUST NOT be
  reported as missing. Its ambiguity MUST still be reported, separately
  from any missing-key warning and naming the key, by whatever checks
  `required_tags` (an emitter at emission, or a consumer that applies
  the list to effective tags); it is never passed silently. Both halves
  always hold together: the key counts as present AND the ambiguity is
  reported. A required key is missing only when the record carries no
  effective tag with that key. Reporting the ambiguity does not refuse
  or drop the record, exactly as a missing key does not.
- **Reporting cost by a reserved key.** A consumer that reports cost by
  a reserved key (per project, task, client, cost center or work type) books each
  current record (§4.1) under the record's own value of that key, read
  from its effective tags (§3.3.1); a record ambiguous for the key is
  booked under neither value (first item above), and a record without
  the key under no value. Where `cost_in_parent` children state a
  `cost_share_usd` (§2.2), the consumer SHOULD break their parent's cost
  down by the key with the arithmetic §2.2 gives for the children's own
  dimensions: each child's share is booked under the CHILD's own value
  of the key (or as ambiguous, or under no value, by the child's own
  effective tags), and the parent's remainder (its cost as §2.2 defines
  it (its effective cost, or its own share when it is itself a
  `cost_in_parent` child) minus its children's shares in the same
  basis) is booked under the PARENT's own value. A share is in its parent's
  `cost_basis` and is booked only in that basis. A parent none of whose
  children states a share is booked whole. The shares and the remainder
  add up to the parent's cost, so the per-value figures add up to the
  total exactly as they do without shares; a negative remainder (shares
  above the parent's cost) is booked as it is, never clamped to zero,
  and the consumer SHOULD report it as such. A figure that holds a share
  with a non-null `cost_allocation` holds an allocation, not a
  measurement, and the consumer SHOULD say so (§2.2). No total changes:
  a share is never added to one (§3.2.1, §4).
- **Names are not on records.** A record carries codes, never names. A
  project's or client's human-readable name, its owner and the like live
  in the consumer's lookup (an account mapping, a project list), keyed by
  the code: records never change once written, but names do.
- **`task:` is interpreted within `project:`.** A `task:` value names a
  task of the record's `project:`, so one `task:` value under two
  projects names two tasks. Producers MAY prefix the value with the
  project code (`task:<project>:<name>`, as in the example above), which
  makes it unambiguous on its own. A `task:` tag names a work item, the
  piece of work the record is for; `task_class` (§2.2) classifies the
  kind of work, whatever it is for. The two are independent, and
  consumers SHOULD label them distinctly.
- **`work_type:` is the kind of work, across tasks.** `project:` and
  `task:` say what the work was for; `work_type:` says what kind of work
  it was, whichever task it served, so one record may carry all three.
  In activity-based costing terms it is the activity; `activity` is a
  synonym for the key, never a second reserved key. Its values are free
  text, with a starter list for producers to offer: `plan`, `build`,
  `test`, `review`, `docs`, `support` and `research`. A record carries
  at most one `work_type:` value, as for `task:` (first item above).
  Whether a record must carry it is organization policy
  (`required_tags`, above). It is distinct from the OpenTelemetry
  `gen_ai.operation.name` attribute (§7), which names the kind of model
  API operation (such as `chat`), not the kind of work a record served.
- **Values are producer policy.** This spec defines no grammar for
  values beyond the tag grammar (§2.2).

### 2.4 The `credential` object

`credential` names the billing credential that `provider` charged the
work to, so that a consumer can reconcile records against the provider's
bill, which groups usage by key and workspace.

| member | type | semantics |
|---|---|---|
| `kind` | enum or null | `api_key` \| `subscription` \| `workspace` \| `other`. Null or absent: the producer does not state it. |
| `id` | string or null | The provider-issued, non-secret identifier of the key, workspace or plan, where the provider exposes one. It is meaningful within the record's `provider`. |
| `label` | string or null | An alias the operator chose for the credential, e.g. `team-a-prod`. |

A `credential` object MUST carry at least one of `id` and `label`
(non-null); one with neither is invalid.

- **Never secret.** `credential` names a credential; it never holds or
  fingerprints one. It MUST NOT carry key material, or any value derived
  from key material such as a hash, a prefix or a suffix of a key, in any
  member, extension members included.
- **How a producer learns it: passively only.** Producers SHOULD take
  `label` from their own configuration and `id` only from what the
  harness already exposes. A producer MUST NOT make a network call to
  learn an `id`, and MUST NOT open or read a credential store (a key
  file, a keychain, a secrets manager) to learn one.
- **Account-identifying ids are opt-in.** An `id` can identify an account:
  a subscription's or a workspace's often does. Producers MUST NOT emit
  such an `id` unless the operator has chosen to; it is never a default.
  `label` alone is always an acceptable credential reference (§6).

## 3. Amendment events

The record is immutable. Cost corrections, quality grades and tag changes are
append-only **amendment events**, joined to the record by `request_id` (a
cost correction may also name the one record it corrects, §3.2; a tag
event may name the one lineage it applies to, §3.3).
This is phone-bill style accounting: the bill is never edited; adjustments
are new line items.

A **session event** (§3.4) travels beside the records but amends none of
them: it records a change of a session's state, joined to the session's
records by `session_id`, `agent_id` and turn.

### 3.1 `alr-grade/0.1` — quality grade

A grade event attaches a 1–5 quality judgment to a request's work. All
fields are required except `comment`, which is nullable and may be omitted
(the null ≡ omitted rule of §2.2 applies).

| field | type | semantics |
|---|---|---|
| `alr_schema` | `"alr-grade/0.1"` | Schema version pin (constant). |
| `grade_id` | string | Unique id of this grade event. |
| `request_id` | string | The request being graded. |
| `grade` | integer 1–5 | Quality grade, 1 (worst) to 5 (best). |
| `grader` | string | Identifier of the grading principal (human or agent). |
| `comment` | string or null | Free-text rationale. Free text supplied by a grader — see the privacy note (§6) before publishing. |
| `graded_at` | RFC 3339 timestamp | When the grade was issued. |

Multiple grades for the same `request_id` are allowed; consumers SHOULD
take the latest by `graded_at` as current, keeping earlier grades as
history.

### 3.2 `alr-cost/0.1` — cost correction

A cost correction replaces the cost figure of one record, or of the
records a request had when the correction was issued. All fields are
required except `source`, `alr_id` and `cost_basis`, which are nullable
and may be omitted (the null ≡ omitted rule of §2.2 applies). `cost_usd`
is a number and MUST NOT be null — a correction always knows its figure
(if you do not know the cost, you have nothing to correct with).

| field | type | semantics |
|---|---|---|
| `alr_schema` | `"alr-cost/0.1"` | Schema version pin (constant). |
| `correction_id` | string | Unique id of this correction event. |
| `request_id` | string | The request whose cost is corrected. |
| `cost_usd` | number | The corrected cost in USD (required, never null). |
| `reason` | string | Why the correction was issued. |
| `source` | string or null | Where the corrected figure came from. |
| `occurred_at` | RFC 3339 timestamp | When the correction was issued. |
| `alr_id` | string or null | The `alr_id` of the ONE record this correction replaces the cost of. It MUST name a record of the same `request_id`. Absent: the correction is request-scoped (below). New emitters SHOULD set it. |
| `cost_basis` | enum or null | `metered` \| `api-equivalent` — the basis of the corrected figure (§2.2). Absent: the figure takes the basis of the record(s) it corrects. |

#### 3.2.1 Effective cost

A request's effective cost is computed **per `cost_basis`** and is never
summed across bases (§2.2, §7). Records whose `cost_basis` is absent form
their own group, "unstated". A consumer computes it from the final set
of records and corrections it holds, in these steps:

1. **Current records.** Resolve supersession (§4.1). Only the
   request's current records take part below.
2. **Targets.** Each correction of the request has a target set:
   - with `alr_id`: that one record, if it is a current record of the
     request. If `alr_id` names a record that is superseded, or that the
     consumer has not seen, the target set is empty. If it names a record
     of a different `request_id`, the correction is ignored.
   - without `alr_id` (request-scoped): every current record of the
     request whose `emitted_at` is at or before the correction's
     `occurred_at`. Records emitted later are not corrected by it.

   A current record whose `parent_inclusion` is `cost_in_parent` or
   `included_in_parent` is excluded from every correction's target set,
   because its cost is inside its parent's (a record whose parent is
   unresolved reads as `separate`, §4, and is not excluded); to change it,
   correct the parent. A correction whose targets are all such records has an empty
   target set, so it is ignored like any other correction with an empty
   target set, and consumers SHOULD report it. (`tools/totals.py` reports a
   correction emptied this way as `targets-inside-parent`; other
   empty-target corrections it ignores silently.)
3. **Basis.** A correction's basis is its own `cost_basis` when present.
   Otherwise it is the basis of its targets ("unstated" if theirs is
   absent). If its targets carry more than one basis and it has no
   `cost_basis`, the correction is unresolvable: consumers ignore it and
   SHOULD report it as ambiguous.
4. **Latest wins, per record.** Take the corrections that have a
   non-empty target set and a basis, from latest to earliest `occurred_at`
   (ties: the greater `correction_id`, compared byte by byte, counts as
   later). A correction none of whose targets is already taken by a later
   correction is **applied** and takes all of its targets. A correction
   all of whose targets are already taken is overridden. A correction some
   (but not all) of whose targets are already taken cannot be split:
   consumers do not apply it and SHOULD report it as ambiguous; its
   remaining targets stay available to earlier corrections.
5. **Totals.** For each basis, the effective cost is the sum of the
   `cost_usd` of every applied correction of that basis, plus the
   `cost_usd` of every current record that no applied correction took,
   added to its own record's basis. A current record whose
   `parent_inclusion` is `cost_in_parent` or `included_in_parent` adds no
   cost of its own (§4): its figure is inside its parent's, and a `null`
   `cost_usd` on it does not make the total unknown. (This does not apply
   to a record whose parent is unresolved: it reads as `separate`, §4.) A corrected record leaves its own
   basis total; the correction's figure is booked under the correction's
   basis.

A `null` `cost_usd` on an untaken record that adds cost means that basis total is not
fully known — it is never read as zero. Timestamps are compared as
instants (§2). [`tools/totals.py`](tools/totals.py) is a reference
implementation of these steps.

### 3.3 `alr-tag/0.1` — tag amendment

Tags reach records by two mechanisms. A session's tag state, set by
commands given in the harness or by configuration and recorded by
`alr-session/0.1` events (§3.4), decides the `tags` that the session's
FUTURE records carry when they are emitted. An `alr-tag/0.1` event
amends records ALREADY emitted. Neither reaches the other's side: a
session event never changes an emitted record, and a tag event never
changes what later records are emitted with.

A tag event adds or removes ONE tag on the records of a request, or on
one record's lineage. All fields are required except `alr_id` and
`reason`, which are nullable and may be omitted (the null ≡ omitted rule
of §2.2 applies).

| field | type | semantics |
|---|---|---|
| `alr_schema` | `"alr-tag/0.1"` | Schema version pin (constant). |
| `tag_id` | string | Unique id of this tag event. |
| `tag` | string | ONE tag; same grammar as the `tags` items of §2.2 (`^[A-Za-z0-9:_.-]{1,128}$`), compared byte-wise and case-sensitively. |
| `action` | enum | `add` \| `remove`. |
| `request_id` | string | The request whose records the event applies to (required join, as for grades and cost corrections). |
| `alr_id` | string or null | Optional: restrict the event to the lineage (§4.1) of this record. It MUST name a record of the same `request_id`. Absent: every record of `request_id`. |
| `tagged_by` | string | Identifier of the tagging principal. |
| `tagged_at` | RFC 3339 timestamp | When the tag event was issued. |
| `reason` | string or null | Free text. Free text supplied by a tagger — see the privacy note (§6) before publishing. |

#### 3.3.1 Effective tags

A consumer computes a record's effective tags from the final set of
records and tag events it holds, in these steps:

1. **Targets.** An event applies to every record it targets: with
   `alr_id`, every record of that record's lineage (§4.1), superseded
   records included; without, every record of its `request_id`,
   superseded records included.
2. **Baseline.** A record starts with its own `tags`, as emitted. The
   baseline is only what holds when no event names the tag.
3. **Latest wins, per tag.** For each tag of a record, the events that
   target the record and name that tag are ordered by `tagged_at`,
   compared as instants (§2); ties go to the greater `tag_id`, compared
   byte by byte. The latest event decides: `add` makes the tag present,
   `remove` makes it absent. A tag no event names keeps its baseline. An
   event applies whatever its `tagged_at` is relative to the targeted
   record's `emitted_at`: a tag may precede the record it labels, so a
   `remove` dated before `emitted_at` still removes a tag the record was
   emitted with.
4. **A reserved key holds one value.** An `add` event whose `tag` has a
   reserved key (§2.3) REPLACES the value the record has for that key:
   for every OTHER tag with the same key, from the record's baseline or
   from another event, the `add` also counts as a `remove` of that tag,
   with the `add`'s own `tagged_at` and `tag_id`, and takes part in step
   3 for that tag like any other event. So adding `project:B` to a record
   emitted with `project:A` leaves `project:B` alone; a later `remove` of
   `project:B` leaves the record with no `project:` tag and never
   restores `project:A`; and adding `project:A` after that replaces
   `project:B` in turn. Only a record emitted with two values of one
   reserved key, and targeted by no `add` for that key, can still hold
   two after this step; it is ambiguous for that key (§2.3).
5. **Unmatched events.** An event whose `request_id` matches no held
   record, whose `alr_id` names no held record, or whose `alr_id` names a
   record of another `request_id`, matches nothing. Consumers MUST keep
   such an event and SHOULD surface it as unmatched; they MUST NOT
   silently drop it. The record may not have arrived yet, or may live in
   another ledger. A tool that applies a tag on a user's behalf SHOULD
   refuse when its event would match nothing.

Tag events are append-only: nothing is edited, and a removal is a new
event. Which principals may tag, and which tags a producer admits, are
producer policy, not wire format. [`tools/totals.py`](tools/totals.py)
(`effective_tags`) is a reference implementation of these steps.

### 3.4 `alr-session/0.1` — session event

A session event records one change of a harness session's state: the
tags and `task_class` that the session's future records carry, and
whether the session's turns are metered at all. It is not an amendment
event: it records a change of state, and no consumer applies it to any
record (§3.4.2). Producers send
session events on the same stream as the session's records. All fields
are required except `changed_by` and `reason`, which are nullable and
may be omitted (the null ≡ omitted rule of §2.2 applies).

| field | type | semantics |
|---|---|---|
| `alr_schema` | `"alr-session/0.1"` | Schema version pin (constant). |
| `session_id` | string | The session the event belongs to: the `session_id` of the session's records (§2.2). |
| `agent_id` | string | The agent whose turns the event governs. It is needed because `turn_index` counts per `session_id` × `agent_id` (§2.2). |
| `harness` | string | The harness that ran the session (§2.2). |
| `seq` | integer ≥ 1 | The event's place in the session's event order. `(session_id, seq)` is the event's idempotency key (§3.4.1). |
| `prev_seq` | integer ≥ 1 or null | The `seq` of the session event this one follows. `null` only on the session's first event. It MUST be less than `seq`. |
| `effective_from_turn` | integer ≥ 1 | The first turn the new state applies to, counted in the `eager` space (§2.2, `turn_index_space`). |
| `from` | object | The session state before the change (a state, below). |
| `to` | object | The session state from `effective_from_turn` on (a state, below). |
| `cause` | string | What made the change: `command` (a command given inside the harness, such as a tag or metering command), `door_verb` (a verb of a service outside the harness that the producer calls on the session's behalf, such as a tagging API), or `config` (a configuration layer changed). Producer-extensible: producers MAY use other values, and consumers MUST read an unknown value as an unspecified cause, never reject the event for it. |
| `changed_by` | string or null | Identifier of the principal that made the change. A sink that knows the principal SHOULD stamp it, rather than trust a value typed in the session. |
| `changed_at` | RFC 3339 timestamp | When the change was made. |
| `reason` | string or null | Free text. Free text supplied by a principal — see the privacy note (§6) before publishing. |

A **state** (`from`, `to`) is an object with these members:

| member | type | semantics |
|---|---|---|
| `tags` | string array | Required. The WHOLE tag set in force, not a delta. Each item uses the grammar of the record's `tags` (§2.2), and no item repeats. |
| `task_class` | string or null | The `task_class` in force (§2.2). Null or absent: none. |
| `emitting` | boolean | Required. Whether the session's turns are metered: `true`, records are emitted for them; `false`, they are not. |

#### 3.4.1 Order, idempotency and sequence gaps

A session's events are ordered by `seq`, never by `changed_at`. A
consumer that receives an event whose `(session_id, seq)` it already
holds, with the same content, treats it as a resend and keeps one copy.
Producers MUST NOT send two different events with the same
`(session_id, seq)`; a consumer that holds two different events under
one key MUST NOT silently pick one, treats that `seq` as missing, and
SHOULD surface the conflict.

An event whose `prev_seq` names a `seq` the consumer does not hold marks
a **sequence gap**: an event may be missing. A sequence gap is surfaced,
never refused: consumers MUST NOT reject or drop an event because of
one, and the events after it still apply. Consumers SHOULD surface each
sequence gap. A missing event may have stopped or restarted metering, so
consumers SHOULD show sequence gaps beside a session's totals.

#### 3.4.2 Consumer semantics

1. **Session events do not change records.** Records already carry the
   tags and `task_class` in force at the start of their turn. A consumer
   computing effective cost (§3.2.1) or effective tags (§3.3.1) does not
   need session events, and MUST NOT apply them to records: they are the
   audit trail of the session's state. `alr-tag/0.1` (§3.3) stays the
   only way to change the tags of records already emitted.
2. **Unmetered turns.** For one `session_id` and `agent_id`, take the
   events in `seq` order. The turns from an event whose `to.emitting` is
   `false` up to the next event whose `to.emitting` is `true` are
   **unmetered**: they ran, and no records were emitted for them. An
   event whose `to.emitting` is `false` inside such a span (a tag change
   while metering is stopped, say) neither opens nor closes one. The
   unmetered turns start at the stopping event's `effective_from_turn`
   and end before the restarting event's, so their count is the difference of the two
   `effective_from_turn` values (a stop effective from turn 12 and a
   start effective from turn 16 leave turns 12–15 unmetered, four turns).
   With no later event whose `to.emitting` is `true`, the span is open:
   it runs to the end of the session, and its count is unknown. Turn
   numbering keeps advancing through an unmetered span (§2.2,
   `turn_index_space`). A consumer reporting totals for a session that
   has an unmetered span MUST mark those totals as lower bounds, and
   SHOULD show each span's turns and the `reason` of the event that
   opened it.

3. **Sessions with no turns.** A producer SHOULD NOT write a
   session-level record (a record for the session as a whole, rather than
   for one of its turns) for a session in which no turn ran; the default is
   that such a session yields no record. If a producer writes one anyway,
   its cost MUST be KNOWN to be zero: `cost_usd: 0` with zero tokens and
   `cost_is_partial: false`, and it MUST NOT carry a `null` cost. A `null`
   cost there would make every total that includes it a lower bound for
   work that did not happen. A consumer reads such a record as the zero it
   states.

[`tools/totals.py`](tools/totals.py) (`session_gaps`) is a reference
implementation of §3.4.1 and §3.4.2 item 2.

## 4. Supersede semantics

Records are immutable. A record supersedes another ONLY when it names that
record's `alr_id` in its `supersedes` field. Supersession is explicit;
it is never inferred from a shared `request_id`, from `emitted_at`, or
from `attempt`.

Records that share a `request_id` and do not supersede one another are
distinct units of work — for example, the same request run again after a
redelivery, or several turns of one session metered under one request
id. Each spent real resources, and consumers MUST sum them; reading only
the latest record per `request_id` under-counts.

A record with a `parent_request_id` is the work of a child, summed with
its parent's by the same rule, except as its `parent_inclusion` says:

1. `separate`, or `parent_inclusion` absent: the child's tokens and
   cost are added to the total, like any other record. A record with a
   `parent_inclusion` but no `parent_request_id` also reads as
   `separate`: the flag is ignored without the link, and producers MUST
   NOT emit it that way.
2. `cost_in_parent`: the child's tokens are added; its cost is NEVER
   added, because the parent's `cost_usd` already covers it. The child's
   `cost_share_usd` (§2.2) breaks that cost down and is never added
   either.
3. `included_in_parent`: the child is NEVER added — neither tokens nor
   cost — because the parent's figures already include it.

**Unresolved parent.** If no record in the consumer's set has the
`request_id` a record names as `parent_request_id` (the parent was never
emitted, or the id is not a request id at all, such as a session id), the
parent's figures cannot include the child's. The consumer reads the child
as `separate`, ignoring `parent_inclusion`, so the child never vanishes from
totals, and SHOULD surface the unresolved link. A `cost_usd: null` on such a
child stays unknown; it is not made zero. Producers SHOULD name the
spawning turn's `request_id` (§2.2) so the link resolves.

Whatever the flag says, a child whose figures are included in its
parent's is never added to them a second time. The flag decides only
what is added; it never implies supersession, and the child stays a
current record of its own request.

An emitter MAY supersede a record it emitted by emitting a new record with
a fresh `alr_id` and `supersedes` set to the replaced record's `alr_id`.
The new record restates the work in full; it is not a delta. Superseded
records remain part of the ledger as history — nothing is deleted or
edited in place.

### 4.1 Resolving supersession

A consumer resolves supersession over the final set of records it holds
(a valid set: no repeated `alr_id`, §2):

1. **Links.** Each record with a `supersedes` value has one link naming
   an `alr_id`.
   - A link naming the record itself is IGNORED (such a record is
     invalid, §2.2): the record is read as if it had no `supersedes`.
   - A link that is part of a cycle (A supersedes B, B supersedes A, or
     any longer loop) is IGNORED: every link of the cycle is, so no
     record of the cycle is superseded by another record of the cycle.
   - A link naming a record with a different `request_id` or a
     different `agent_id` does NOT supersede that record — supersession
     never crosses requests or emitters, and the named record's totals
     do not change.
   - A link naming an `alr_id` the consumer has not seen is kept, not
     dropped: the replaced record may not have arrived yet, or may live
     in another ledger.
2. **Lineages.** Records join into lineages:
   - a record joins the record its link supersedes (same `request_id`
     and `agent_id`, held, not ignored);
   - records with the same `request_id` and `agent_id` whose (not
     ignored) links name the same `alr_id` join one another — whether
     or not the named record is held, and whether or not their link
     supersedes it. They restate the same work, so they are one chain.

   Every record in a lineage restates the same work.
3. **One current record per lineage.** Of a lineage's records that no
   other record supersedes, the one with the latest `emitted_at` is
   current (ties: the greater `alr_id`, compared byte by byte). Every
   other record of the lineage is superseded.

So a chain (C supersedes B, B supersedes A) resolves to its last link:
only C is current. A **fork** (B and C both supersede A) is one chain
ordered by `emitted_at`: if C was emitted after B, only C is current —
whether or not A is held, so two emits that race to supersede the same
record are never both counted, and the total does not change when A
arrives. A record that neither supersedes nor is superseded is its own
lineage and is current.

## 5. Open-world extension

All seven schemas set `additionalProperties: true`. Producers MAY attach
extension fields to any record or event; consumers MUST ignore unknown
fields rather than rejecting them. The `alr_` name prefix is reserved for
future versions of this spec — extension fields MUST NOT use it.

## 6. Privacy note

`tags`, `task_class`, grade `comment`, the tag event's `tag` and
`reason`, and the session event's `reason` and the `tags` of its states
are free-ish text supplied by originators, graders and taggers.
They can and do leak project names, internal identifiers, and other
context. Emitters SHOULD treat these fields as potentially sensitive and
redact them before publishing records outside their organization.

`credential` (§2.4) never carries a secret, but its `id` can identify an
account, and its `label` is operator text. An account-identifying `id` is
emitted only when the operator opts in, and a `credential` with `label`
alone is always acceptable; publishers SHOULD treat both members as
potentially sensitive, like the fields above.

Timestamps can reveal when people work: their time of day. A publisher
that must not reveal time of day MAY coarsen every timestamp in a
published set of records, events, plans and acceptances (§9) to its UTC
date, keeping only the
order of the instants within each UTC day, in the fractional seconds:
for example `YYYY-MM-DDT00:00:00.NNNNNNZ`, where `NNNNNN` is the rank of
the true instant among all of that day's timestamps in the set, across
all fields. The rank MUST be zero-padded to ONE fixed width for the
whole set, with at least as many digits as the largest rank needs (a
publisher that always writes six digits conforms while no day has a
rank above 999999): fractional seconds compare
as numbers, so `.9` is later than `.10`, and a width that varies breaks
the order. Equal instants MUST keep equal values. An instant exactly at
midnight UTC MUST keep the value `YYYY-MM-DDT00:00:00Z` (rank 0); every
other instant of the day takes a rank of 1 or more, so a comparison with
a midnight instant keeps its answer, equality included. The rank MUST
be computed over the whole published set, so that order holds between
documents of every kind and between fields of one document.

Such a set still validates (§2). Every ordering rule that compares two
timestamps of the set gives the same answer on it as on the true
timestamps, because the date and the order within each day are kept:
latest wins in §3.3.1 and §3.2.1, the current record in §4.1, the
version in force and the acceptance state in §9.1 and §9.2. A
comparison with an instant T from outside the set (the as-of instant of
§9.1 to §9.3) keeps its answer only when T is a date boundary (midnight
UTC) or is coarsened with the set. A difference of two instants is NOT
preserved: a quantity computed from one, such as the fraction of a
task's span elapsed at T in the planned value (§9.3, step 4), is
guaranteed to keep its value when T is a date boundary and the task's
`planned_start` and `planned_finish` are `full-date` values. That
condition is sufficient, not necessary: the value can also survive in
other cases, but outside the condition it is not guaranteed and can
change (for example, with a same-day date-time `planned_start` after an
uncoarsened T, the coarsened start can move before T). Coarsened timestamps are not
clock readings: consumers MUST NOT derive a time of day or a duration
from them
(`wall_ms` still carries a record's duration). A publisher that
coarsens SHOULD say so alongside the published set; this spec defines
no field for it.

## 7. Projection notes

ALR field names map cleanly onto existing telemetry and cost conventions.
This section is informative.

- **OpenTelemetry `gen_ai.*`** (names as published in [R1], whose
  conventions are at Development stability with no tagged release, so
  [`mappings/alr-to-otel.md`](mappings/alr-to-otel.md) records the pin):
  `provider` → `gen_ai.provider.name`; `model` → `gen_ai.request.model`;
  `tokens.input` → `gen_ai.usage.input_tokens`; `tokens.output` →
  `gen_ai.usage.output_tokens`; `tokens.cache_read` →
  `gen_ai.usage.cache_read.input_tokens`; `tokens.cache_write` →
  `gen_ai.usage.cache_write.input_tokens` (the name on the GenAI
  conventions repository's main branch; the earlier name was
  `gen_ai.usage.cache_creation.input_tokens`, and both exist in
  published text, [R1]); `tokens.reasoning` →
  `gen_ai.usage.reasoning.output_tokens`; `conversation_id` (or, without
  one, `session_id`) → `gen_ai.conversation.id`; `agent_id` →
  `gen_ai.agent.id`. OTel and this spec agree that reasoning tokens are
  part of the output count. OTel says `gen_ai.usage.input_tokens` SHOULD
  include cached input tokens, whereas §2.1 makes `tokens.input`
  exclude them (`input`, `cache_read` and `cache_write` are disjoint); a
  projector adds `cache_read` and `cache_write` into that attribute.
  An ALR can be projected into a span's attributes without
  renaming gymnastics.
- **FOCUS cost rows** ([R2]): `cost_usd` and the timestamps project onto
  FOCUS billing-record columns, with `cost_basis` choosing the column:
  a `metered` figure is a billed cost; an `api-equivalent` figure is a
  list-price valuation with no billed cost behind it, and never enters a
  billed-cost total. `provider` projects onto `ServiceProviderName`, the
  entity that provides the service used or bought, through a lookup from
  the identifier to the provider's name. An ALR does not record the
  underlying infrastructure, so it gives no `HostProviderName`; FOCUS
  1.4 makes that column equal `ServiceProviderName` when the host is not
  exposed.
  `billing_basis` is descriptive text (a charge description), never an
  aggregation key. `agent_id` projects onto `ResourceId` and
  `task_class` onto a `Tags` entry.
- **AUDR**: the informative mappings from ALR are published in this
  repository: [`mappings/alr-to-audr.md`](mappings/alr-to-audr.md) for the
  Agent Usage Detail Record ([R3]), with
  [`mappings/alr-to-otel.md`](mappings/alr-to-otel.md) and
  [`mappings/alr-to-focus.md`](mappings/alr-to-focus.md) beside it
  ([R5]); they add no requirement to this spec. The AUDR mapping carries a
  provider translation table, because AUDR's `resource.provider` slug
  pattern `^[a-z0-9-]+$` rejects `provider` values written with the
  OpenTelemetry well-known names, such as `aws.bedrock` and `x_ai`.
- **Aggregating spend**: compute each request's effective cost per
  `cost_basis` (§3.2.1) and sum those per basis; never sum across bases.
- `pricing_version` is an opaque price-book reference: consumers compare
  it for equality, never parse it.

## 8. Transports

A record or event is the same JSON object whatever carries it: a line of
a JSONL file, a syslog message, an OpenTelemetry log record. The
transport adds nothing to its meaning, and a consumer reads it by the
rules of this spec alone. When records travel as syslog ([R4]), the MSG
part of each message is exactly one record or event, and producers
SHOULD use a stream transport (TCP, or TLS) rather than UDP, because a
record can exceed datagram size limits and RFC 5424 lets a receiver
truncate an over-long message. A message whose MSG is not one complete
JSON object is not a record.

## 9. Plans and acceptances (earned value)

Records say what agent work cost. A **plan** says what it was budgeted
to cost, and an **acceptance** says that a piece of it is done. With
both, a consumer can answer whether the work was worth it against plan:
earned value, read from the records alone. Plans and acceptances are
documents of their own, beside the records. They change no record, and
records need nothing from them. A plan or acceptance names its work by
the reserved tag keys of §2.3: a plan covers one `project:` value, and
each of its tasks is one `task:` value of that project. So that the
whole tag fits the 128-character tag grammar (§2.2), a `project` value
in a plan or an acceptance is at most 120 characters, and a `task`
value at most 123, each in the tag alphabet `[A-Za-z0-9:_.-]`.

`alr-plan/0.1` and `alr-acceptance/0.1` follow the rules every record
and event follows: timestamps (§2), open-world extension (§5), and
transports (§8). An optional member that is present with the value
`null` is equivalent to the member being omitted, as in §2.2. Every
money figure here (`budget_usd`, `rate_usd`) is in US dollars, like
every money figure in this spec (§2).

### 9.1 `alr-plan/0.1` — plan

A plan is the budget for one project, stated in one cost basis. All
fields are required except `reason` and `dropped_tasks`, which are
nullable and may be omitted.

| field | type | semantics |
|---|---|---|
| `alr_schema` | `"alr-plan/0.1"` | Schema version pin (constant). |
| `project` | string | The project the plan covers: the VALUE of its `project:` tag (§2.3), without the key, e.g. `ACME-2026-14` for `project:ACME-2026-14`. |
| `cost_basis` | enum | `metered` \| `api-equivalent`: the basis the budget is stated in, with the meanings of §2.2. A plan is compared only with record cost of the same basis (§9.3). |
| `plan_version` | integer ≥ 1 | The plan's version within (`project`, `cost_basis`). The first plan is version 1; each re-plan takes the next version. |
| `issued_at` | RFC 3339 timestamp | When this version was issued. |
| `issued_by` | string | Identifier of the principal that issued it. |
| `tasks` | array | The plan's tasks, at least one (a task, below). The plan's budget at completion is the sum of their `budget_usd`. |
| `dropped_tasks` | array or null | On `plan_version` > 1: the tasks of the previous version that this version no longer holds, each `{task, change}` (§9.1.2). |
| `reason` | string or null | Free text: why this version was issued. |

A **task** is an object with these members. `task` and `budget_usd`
are required; the rest are nullable and may be omitted.

| member | type | semantics |
|---|---|---|
| `task` | string | The task: the VALUE of its `task:` tag (§2.3), without the key. It is interpreted within the plan's `project` (§2.3). No two tasks of one plan carry the same `task`. |
| `budget_usd` | number ≥ 0 | What the task is budgeted to cost, in the plan's `cost_basis`. |
| `planned_start` | date or timestamp | When the task is planned to start: an RFC 3339 `full-date` (`2026-10-23`) or a timestamp (§2). A task carries both `planned_start` and `planned_finish`, or neither (§9.3). |
| `planned_finish` | date or timestamp | When the task is planned to finish, in the same forms. It MUST NOT be before `planned_start`. |
| `human_baseline` | array or null | What the task would cost done by people: one entry per role, each `{role, hours, rate_usd}` (§9.1.1), or the empty list, which states that the task has no human effort of its own (§9.1.1). A task whose baseline is not stated omits the member. |
| `baseline_method` | enum or null | How `human_baseline` was arrived at: `estimate` \| `historical` \| `quote` \| `measured`. REQUIRED (non-null) when the task carries a `human_baseline`. |
| `baseline_note` | string or null | Free text about the baseline: its source, assumptions, rates. REQUIRED (non-empty) when `human_baseline` is the empty list. |
| `change` | enum or null | On `plan_version` > 1: why this task differs from the previous version (§9.1.2). `scope` \| `re_estimate` \| `basis` \| `schedule`. |

**Identity.** A plan is identified by (`project`, `cost_basis`,
`plan_version`). A project may have one plan per cost basis, each with
its own versions: a producer that budgets a project in both bases issues
two plans, and nothing ever sums them (§2.2). A consumer that receives
a plan whose key it already holds, with the same content, treats it as a
resend and keeps one copy. Producers MUST NOT issue two different plans
under one key; a consumer that holds two different plans under one key
MUST NOT silently pick one, treats that version as missing, and SHOULD
surface the conflict. A plan that repeats a `task`, or a task whose
`planned_finish` is before its `planned_start`, is invalid.

**The version in force.** The versions of a plan are ordered by
`plan_version`, never by `issued_at`. A later version replaces earlier
ones from its `issued_at` on, and the earlier ones are kept as history.
The version in force at an instant T is the version with the greatest
`plan_version` whose `issued_at` is at or before T. A gap in
`plan_version` (version 3 held, version 2 not) is surfaced, never
refused, as for session events (§3.4.1). Before version 1's
`issued_at`, no version is in force, and a consumer reports the plan as
not yet issued as of T.

**Who may issue a plan.** Which principals may issue plans is the
consumer's policy, not wire format. A consumer MAY be configured with
the principals whose plans it trusts, and then ignores a plan from any
other `issued_by` and SHOULD report it. Unconfigured, a consumer accepts
every plan it holds and SHOULD show each plan's `issued_by`.

#### 9.1.1 The human baseline

`human_baseline` states what a task would have cost done by people,
which is the figure that says whether agent work was worth doing. It is a
list because a task often needs more than one role (an engineer and a
reviewer, say):

| member | type | semantics |
|---|---|---|
| `role` | string | The role, in the producer's words (e.g. `senior engineer`). |
| `hours` | number ≥ 0 | Hours of that role the task would take. |
| `rate_usd` | number ≥ 0 | The hourly rate for that role. |

A task's **baseline value** is the sum, over its entries, of `hours` ×
`rate_usd`. `baseline_method` says how the list was arrived at:
`estimate` (judged in advance), `historical` (taken from comparable past
work), `quote` (a price someone offered for the work) or `measured`
(recorded from people actually doing it). Producers SHOULD use
`baseline_note` to say where rates and hours came from. A baseline is a
claim about counterfactual work, never a measurement of the agent work:
§9.3 says how consumers keep the two apart.

**No human effort.** `human_baseline: []` (the empty list) is valid and
means *stated: this task has no human effort of its own*, as for
orchestration, or a reserve whose human effort is counted in other
tasks. Its baseline value is 0. It is a statement, and differs from
omitting the member (or `null`), which means the baseline is *not
stated*. Like any present baseline it REQUIRES a non-null
`baseline_method`, and it also REQUIRES a non-empty `baseline_note`
saying why, for example where the effort is counted. A publisher that
redacts free text may replace this note with a fixed string (§9.4); it
stays non-empty.

#### 9.1.2 Re-plans

A re-plan is a new version, never an edit. Each task of version N + 1
(N ≥ 1) that differs from the same task in version N carries a `change`
saying why. A task differs when it is new in version N + 1, or when its
`budget_usd`, `planned_start`, `planned_finish`, `human_baseline` or
`baseline_method` differs. Each task of version N that version N + 1
does not hold is listed in `dropped_tasks`, with its `change`, which is
never `schedule`: a drop moves money. A task listed in `dropped_tasks`
is not also one of the version's `tasks`.

| `change` | meaning |
|---|---|
| `scope` | The work itself changed: the task is new, its content grew or shrank, or it was dropped. |
| `re_estimate` | The same work, estimated again: the budget or the baseline moved because the estimate of the work moved. |
| `basis` | The same work and the same estimate, priced on another basis: rates, a price book or the kind of worker that will do it changed. A plan's own `cost_basis` never changes: a plan in the other basis is another plan (Identity, above). |
| `schedule` | No money moved: only the task's dates moved, or it stated its first baseline (below), or both. A `schedule` change moves no money: a task whose `budget_usd` differs from version N, or whose existing `human_baseline` differs from version N, or whose `baseline_method` differs from one version N already carried (with or without a baseline), or that states a baseline where version N carried only a `baseline_method`, MUST NOT carry `schedule`. Stating a first baseline moves no money (below), so it does not bar `schedule`. |

When a task changed for more than one reason, `change` names the one
that moved money, and that change covers any date move with it.

**A first baseline.** A baseline that did not exist cannot move. A task
that version N states no baseline and no `baseline_method` for
(`human_baseline` and `baseline_method` absent or `null`) and that
version N + 1 states one for (a value, with its `baseline_method`) moves no money by that statement alone. The task still differs from
version N, so it needs a `change`, and that change SHOULD be `schedule`
whether or not its dates moved: the test is that no money moved, not
that a date did. A consumer does not flag a first baseline statement
carried as `re_estimate`. A change of an
existing baseline's value (its entries, `hours` or `rate_usd`) or of a
`baseline_method` that version N already carried, with or without a baseline, a baseline stated where version N carried only a
`baseline_method`, and any change of `budget_usd`, still MUST NOT carry
`schedule`. A baseline stated as no human effort (`[]`, §9.1.1) is a
stated baseline for this purpose, and going from it to entries or back
is a change of an existing baseline.
A version-1 plan has no version to differ from: a version-1 plan whose
tasks carry a `change`, or that lists `dropped_tasks`, is invalid. On a
later version, a `change` on a task that does not differ from version N
means nothing: producers MUST NOT write it, and consumers ignore it. A
consumer that finds a differing task without a `change`, or
a `schedule` change that moved money (a changed `budget_usd`, a
changed existing baseline, a changed `baseline_method` that version N
already carried, or a baseline stated where version N carried only a
`baseline_method`; not a first baseline statement), SHOULD report it as an unexplained change; it still computes with the version as issued. A changed
baseline needs a reason exactly as a changed budget does: a baseline
that only rises after the fact flatters every comparison made with it.

### 9.2 `alr-acceptance/0.1` — acceptance

An acceptance records that a task of a project is done, or, as a
withdrawal, that an earlier acceptance no longer holds. All fields are
required except `grade`, `evidence` and `reason`, which are nullable and
may be omitted.

| field | type | semantics |
|---|---|---|
| `alr_schema` | `"alr-acceptance/0.1"` | Schema version pin (constant). |
| `project` | string | The project: the value of its `project:` tag, as in a plan (§9.1). |
| `task` | string | The task accepted: the value of its `task:` tag, as in a plan. |
| `seq` | integer ≥ 1 | The acceptance's place in the order of acceptances of (`project`, `task`). (`project`, `task`, `seq`) is its idempotency key. |
| `accepted_at` | RFC 3339 timestamp | When the task was accepted, or the acceptance withdrawn. |
| `accepted_by` | string | Identifier of the accepting principal. |
| `withdrawn` | boolean | `false`: the task is accepted. `true`: a withdrawal; the task is no longer accepted (it went back for rework, say). |
| `grade` | integer 1–5 or null | The accepting principal's grade of the task, on the scale of §3.1. Null or absent on a withdrawal. |
| `evidence` | string or null | Where the accepted work can be found or checked: a URI, a commit, a document reference. |
| `reason` | string or null | Free text: why the task was accepted or withdrawn. |

**Order.** The acceptances of one (`project`, `task`) are ordered by
`seq`, never by `accepted_at`, so a withdrawal keeps its meaning across
clock skew. A resend (same key, same content) is kept once; two
different acceptances under one key are a conflict, handled as for plans
(§9.1, Identity): that `seq` is treated as missing, and the conflict
surfaced. A task's state is decided by its acceptance with the greatest
`seq`: accepted when that acceptance has `withdrawn: false`, not accepted
otherwise. Its state as of an instant T is decided the same way, among
only the acceptances whose `accepted_at` is at or before T.

**Who accepts.** `accepted_by` SHOULD be a principal other than the one
that did the work (the `agent_id` of the task's records, or whoever
directed it). This spec does not require it, because a solo operator
accepts their own work. A consumer SHOULD show `accepted_by` beside each
accepted task.

**The grade.** An acceptance's `grade` is the accepting principal's
judgment of the task as a whole, on the scale of §3.1. It grades no
request, and a consumer MUST NOT treat it as an `alr-grade/0.1` event
or fold it into a request's grades. It is never the doer grading its own
work by default: an acceptance says who accepted, not who did the work.
Where a consumer can tell that the accepting principal also did the
work (above), it SHOULD show the grade as self-assessed.

### 9.3 Earned value: consumer semantics

A consumer computes earned value per plan, that is, per (`project`,
`cost_basis`), from the final set of records, events, plans and
acceptances it holds, as of an instant T (now, unless it reports an
earlier instant). It uses the plan's version in force at T (§9.1).

1. **Budget at completion (BAC).** The sum of the `budget_usd` of the
   tasks of the version in force.
2. **Earned value (EV), the 0/100 rule.** A task earns its whole
   `budget_usd` when it is accepted (§9.2) and nothing before. EV is the
   sum of the `budget_usd` of the tasks of the version in force that are
   accepted as of T. Partial credit is not defined in `alr/0.1`. A
   re-plan changes EV with it: an accepted task earns the budget its
   task has in the version in force, and a task the version in force
   does not hold earns nothing, whether or not it was accepted. An
   acceptance for a task the version in force does not hold earns
   nothing, and a consumer SHOULD report it as an unplanned acceptance.
3. **Actual cost (AC).** The plan's AC is the effective cost (§3.2.1),
   in the plan's `cost_basis`, booked under `project:<project>` (§2.3,
   reporting cost by a reserved key) from the current records (§4.1)
   emitted at or before T: a record whose effective tags (§3.3.1) carry
   `project:<project>` contributes its effective cost, except that a
   parent whose `cost_in_parent` children state shares (§2.2)
   contributes only its remainder (its cost as §2.2 defines it (its
   effective cost, or its own share when it is itself a `cost_in_parent`
   child) minus its children's shares), and each such child contributes its
   share to the AC of the child's own `project:` value. A child's share
   counts only when its parent is also a current record emitted at or
   before T: before that, there is no cost held to break down.
   Records from before the plan's `issued_at` count: work done before a
   plan was written was still spent on the project. Records whose
   `cost_basis` is the other basis, or is not stated (§2.2), and records
   marked `synthetic` (§2.1) are not part of it; a consumer SHOULD
   report the unstated ones beside the AC, as it does for spend totals.
   A null cost (§3.2.1), a cost marked `cost_is_partial` (§2.1), or a
   share whose child is `cost_is_partial`, makes the AC a lower bound,
   and the consumer MUST mark it so. A
   task's AC is the part of the plan's AC booked under `task:<task>` the
   same way: a child's share under the child's own `task:` value, and
   its parent's remainder under the parent's. So a session whose turns
   worked on two tasks charges each task its own turns' shares, and the
   remainder to the session's own task. The rest of the plan's AC stays
   in the plan's AC, and a consumer SHOULD report it by why it belongs
   to no task:
   - **unassigned**: the record (for a remainder, the parent; for a
     share, the child) carries no `task:` tag;
   - **unplanned**: its `task:` names no task of the version in force
     (a dropped task's spend is reported here, with the `change` of its
     drop);
   - **ambiguous**: it carries two `task:` values (§2.3).

   A record that carries two `project:` values is ambiguous for the
   project key (§2.3): it is part of no plan's AC, and a consumer
   SHOULD report it. A record with no `project:` tag is part of no
   plan's AC, and a consumer SHOULD report it as unplanned spend; the
   same holds for a child's share by the child's own tags and for a
   parent's remainder by the parent's. A remainder below zero (shares
   above the parent's cost) stays in the AC it falls in, never clamped,
   and a consumer SHOULD report it as such. An AC that holds a share
   with a non-null `cost_allocation` holds an allocation, not a
   measurement (§2.2), and a consumer SHOULD say so beside it.
4. **Planned value (PV).** A task with planned dates spreads its
   `budget_usd` linearly over its planned span: its PV at T is its
   budget times the fraction of the span elapsed at T, 0 before the span
   and the whole budget after it. A `full-date` `planned_start` begins
   at the start of that day, and a `full-date` `planned_finish` ends at
   the end of that day (both bounds inclusive), in UTC. When a task's
   `planned_start` equals its `planned_finish` (the same `full-date`,
   or the same timestamp), its whole budget is planned at its finish:
   for a `full-date`, at the end of that day. A plan's PV is the sum of its tasks' PV. A plan whose
   version in force holds a task without planned dates has no PV: a
   consumer MUST NOT report a plan-level PV or SPI for it, and reports
   them as unavailable. Its BAC, EV, AC and CPI are unaffected.
5. **Ratios.** Cost performance CPI = EV / AC and schedule performance
   SPI = EV / PV. Consumers compute them; no document stores them. A
   ratio whose divisor is zero is undefined, never infinite, and is
   reported as such. A CPI over a lower-bound AC is an upper bound, and
   is marked so.
6. **Against the first plan.** A consumer MAY also report EV and CPI
   computed with version 1's budgets, beside those of the version in
   force, showing the `change` of each task that moved. A re-plan then
   cannot hide an overrun.
7. **Worth it.** For each accepted task that carries a
   `human_baseline`, a consumer reports its baseline value (§9.1.1)
   beside the task's AC. A task whose `human_baseline` is the empty
   list is a stated zero: its baseline value is 0, it counts as 0 in the
   sums below, and where a consumer computes a ratio against a task's
   own baseline it reports that task as stated no human effort and never
   divides by it. A task that omits the member, or carries it as `null`, has no baseline, which is
   not a zero, and claims nothing. Per plan, it reports the sum of those baseline
   values (stated zeros included, as 0) beside the sum of those tasks' AC. Unaccepted tasks claim
   nothing: a baseline counts only once its task is accepted. The two
   cost bases are kept apart here as everywhere: a comparison is made
   within one plan, and the figures of a project's two plans are never
   added. The `baseline_method` is always shown with a baseline figure:
   an `estimate` is labelled an estimate and never presented as
   measured. The ratio of baseline value to AC (leverage) is computed by
   consumers and never stored, like CPI and SPI.

### 9.4 Privacy

A plan's `reason`, `baseline_note` and `role` text, and an acceptance's
`reason` and `evidence`, are free text supplied by principals and can
leak project names and internal identifiers, like the fields of §6.
Rates and baselines can be commercially sensitive. Publishers SHOULD
treat all of these as potentially sensitive, and redact them before
publishing plans or acceptances outside their organization.

A publisher that redacts free text MAY replace a `baseline_note` that
§9.1.1 requires (with `human_baseline: []`) by a fixed vocabulary string:
one sentence that names no principal, project or identifier and is the
same for every task. The note then stays non-empty, and a validator does
not distinguish the two forms.

## References

Web sources were read on 2026-10-22; [R1] and [R2] were read again on
2026-10-26. The OpenTelemetry GenAI conventions
are at Development stability and may change; the names this spec quotes
are as published on the date read.

- **[R1]** OpenTelemetry GenAI semantic conventions, now maintained in
  <https://github.com/open-telemetry/semantic-conventions-genai>
  (status Development, no tagged release), with the earlier attribute
  registry page at
  <https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/>.
  The well-known `gen_ai.provider.name` values, including those this
  spec's `provider` examples use, are listed there and have changed
  between pages (for example the Mistral value); `gen_ai.system` is
  deprecated in favour of `gen_ai.provider.name`. The cache-write token
  attribute has two names across these pages (`cache_write` and
  `cache_creation`). The commit pin is recorded in
  [`mappings/alr-to-otel.md`](mappings/alr-to-otel.md).
- **[R2]** FOCUS Specification 1.4 (<https://focus.finops.org/docs/specification/v1-4/>),
  Cost and Usage columns *ServiceProviderName* (the replacement, since 1.3,
  for the deprecated `ProviderName`) and *HostProviderName*, under
  `https://focus.finops.org/docs/specification/v1-4/columns/cost-and-usage/<slug>/`.
- **[R3]** AUDR, Agent Usage Detail Record:
  <https://github.com/openaudr/audr>.
- **[R4]** RFC 5424, The Syslog Protocol:
  <https://www.rfc-editor.org/rfc/rfc5424>.
- **[R5]** ALR mappings (informative), published in this repository:
  [`mappings/alr-to-audr.md`](mappings/alr-to-audr.md),
  [`mappings/alr-to-otel.md`](mappings/alr-to-otel.md) and
  [`mappings/alr-to-focus.md`](mappings/alr-to-focus.md).
