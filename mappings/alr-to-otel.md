# ALR to OpenTelemetry GenAI mapping (informative)

Status: informative. This document adds no requirement to the OpenALR
spec ([SPEC.md](../SPEC.md)); where it disagrees with SPEC.md, SPEC.md
wins.

- **Source format:** `alr/0.1` records (events resolved first, SPEC §3,
  §4).
- **Target:** the OpenTelemetry GenAI semantic conventions, whose
  stability is **Development** for every attribute. The conventions have
  moved out of the core semantic-conventions repository to
  `open-telemetry/semantic-conventions-genai`; the opentelemetry.io GenAI
  page now carries a redirect notice. **There is no tagged release of
  the GenAI conventions.** Names can change without a version bump (one
  already did, below), so a published mapping must pin a commit.
- **Pinned state.** The research read the repository's `main` branch on
  2026-10-26: manifest schema `gen-ai-dev/1.42.0-dev`, depending on core
  semantic conventions v1.44.0. The research did NOT establish a commit
  SHA for it ("not established (research gap)"). The publisher records the
  SHA of the commit they verify against here before publication:
  `PIN: <commit SHA of semantic-conventions-genai verified on the
  publication date>` (verification item 1).
- **Sources read:**
  OpenTelemetry GenAI semantic conventions (the
  open-telemetry/semantic-conventions-genai repository,
  model/gen-ai/registry.yaml),
  `.../main/model/manifest.yaml` (same repository),
  <https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/>,
  <https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/>,
  read 2026-10-26. Only the attribute registry was checked for a cost
  attribute; the metrics definitions were not.

## 1. Field table

| ALR field | OTel attribute | Type | Transform |
|---|---|---|---|
| `provider` | `gen_ai.provider.name` | string (well-known values) | Copy. ALR already uses the well-known values where one applies (SPEC §2.2). The attribute replaces the deprecated `gen_ai.system`. |
| `model` | `gen_ai.request.model` | string | Copy. |
| (none) | `gen_ai.response.model` | string | Not in ALR; the response model is not recorded separately. |
| `tokens.*` | `gen_ai.usage.*` | int | Arithmetic in section 2. |
| `conversation_id`, else `session_id` | `gen_ai.conversation.id` | string | Copy `conversation_id`; without one, `session_id` (SPEC §7). Never invent a value (a fresh UUID, trace id or hash): with neither field, omit the attribute. |
| `agent_id` | `gen_ai.agent.id` | string | Copy. OTel describes it as a stable identifier of a hosted agent (for example a Bedrock agent ARN), not an in-memory id; an ALR `agent_id` is a stable identifier of the performing agent (SPEC §2.1), which fits. |
| (none) | `gen_ai.agent.name` | string | Not in ALR. |
| (none) | `gen_ai.operation.name` | string enum | Not in ALR as a field. An ALR is one request, so a span for it is an agent invocation (`invoke_agent`); the individual model calls (`chat`, `generate_content`, ...) are not recorded (`llm_calls` is a count only). A projector MAY set `invoke_agent` on the span it builds. |
| (none) | `gen_ai.response.id` | string | Not in ALR. |
| `started_at`, `finished_at` | span start and end time | | Span timestamps are not attributes. `started_at` is the start (without it, `finished_at` minus `wall_ms`, if present) and `finished_at` the end. The research did not cover the span fields, so this is a lean, not an established rule. |
| `parent_request_id` | span parent | | Not established (research gap); section 5. |
| `cost_usd` | none | | Section 3. |
| `outcome` | none established | | The research did not cover an OTel error or status attribute. |
| every other ALR field | none | | See section 6. |

## 2. Token arithmetic

OTel and ALR count differently. OTel says `gen_ai.usage.input_tokens`
SHOULD include all kinds of input tokens, cached ones included, and that
the cache-read and cache-write counts SHOULD likewise be included
in it. The input-side counters are therefore subsets of the total.

ALR (SPEC §2.1): `reasoning` is a breakdown of `output`, already counted in
it, and consumers MUST NOT add it to `output`. It is the ONLY breakdown:
`input`, `cache_read` and `cache_write` are disjoint and additive, and
`tokens.input` excludes cached input tokens. A projector therefore SUMS
the input side and does not touch the output side:

| OTel attribute | Value |
|---|---|
| `gen_ai.usage.input_tokens` | `input + cache_read + cache_write` |
| `gen_ai.usage.output_tokens` | `output` (reasoning is already inside it; do NOT add `reasoning`) |
| `gen_ai.usage.cache_read.input_tokens` | `cache_read` |
| `gen_ai.usage.cache_write.input_tokens` (see below) | `cache_write` |
| `gen_ai.usage.reasoning.output_tokens` | `reasoning` |

Worked example: `input: 1200`, `cache_read: 5000`, `cache_write: 300`,
`output: 900`, `reasoning: 400` project to `input_tokens = 6500`,
`output_tokens = 900`, `cache_read.input_tokens = 5000`,
`cache_write.input_tokens = 300` and `reasoning.output_tokens = 400`.

- The sum is always correct for a conforming ALR, because SPEC §2.1
  makes `tokens.input` exclude cached tokens. Reducing an inclusive
  provider total is the producer's duty, never the projector's.
- OTel states the input rule as SHOULD; a consumer of the span data must
  not assume it holds for every instrumentation. Where OTel gives both a
  billed count and a consumed count, it asks for the billed count.
- Absent ALR keys mean 0 (SPEC §2.1). A projector MAY omit an attribute
  whose count is 0. Counts of an `interrupted` record are lower bounds
  (SPEC §2.1); the attribute does not say so.
- **The cache-write attribute name is in flux.** The conventions
  repository's `main` branch names it `gen_ai.usage.cache_write.input_tokens`;
  the earlier (v1.41-era) page named it
  `gen_ai.usage.cache_creation.input_tokens`. The research did not
  establish the rename history. A projector writes the name of the
  convention version it is pinned to (the pinned commit above), and a
  consumer reading older data accepts both names. SPEC §7 gives the same
  two names.
- Deprecated names not to use: `prompt_tokens` (now `input_tokens`) and
  `completion_tokens` (now `output_tokens`).

## 3. Cost

The OTel GenAI attribute registry defines no cost attribute (the
metrics definitions were not checked). ALR's `cost_usd` therefore has no
standard OTel home. The lean:

- Do not invent a `gen_ai.*` attribute; that namespace belongs to the
  convention. If a deployment needs the figure on the span, it uses a
  custom attribute in its own namespace (for example `alr.cost_usd`
  together with `alr.cost_basis`, which a consumer must read together,
  since the figure is meaningless without its basis, SPEC §2.2). Both
  names are the deployment's choice, not OTel names. The parent rules of
  SPEC §4 apply to this attribute: for a child with `cost_in_parent` or
  `included_in_parent`, the projector MUST NOT write `alr.cost_usd` (omit
  it or set no value), including when the span itself is retained, so a
  consumer summing the custom attribute never counts a parent-covered
  cost twice. The token rules are in section 5.
- Otherwise cost is left out of the telemetry and kept in the ALR, which
  is the system of record for money. Telemetry carries what was consumed,
  ALR what it cost.

## 4. Identity

- `gen_ai.conversation.id` identifies a conversation, session or thread.
  OTel asks that an instrumentation never fabricate the value. ALR's
  `conversation_id` is its broader-thread id; `session_id` is the harness
  session. Using `session_id` when `conversation_id` is absent is the SPEC
  §7 rule.
- `request_id`, `alr_id` and `chain_id` have no GenAI attribute. A
  projector MAY carry them as custom attributes, or as the span id and
  trace id of the span it builds.

## 5. Parent and child

Whether a child span's tokens are included in the parent span's is not
established for the GenAI conventions (research gap). ALR's
`parent_inclusion` (SPEC §4) therefore has no OTel equivalent. To avoid
double counting, apply the ALR rule before projecting, as in the AUDR
mapping: a child with `included_in_parent` is not given token attributes
(or is not projected); a child with `cost_in_parent` carries its tokens;
an unresolved parent reads as `separate` (SPEC §4).

## 6. What does not map

ALR fields with no GenAI attribute: `alr_id`, `request_id`,
`alr_schema`, `emitted_at`, `assigned_at`, `outcome` (section 1),
`cost_usd` (section 3), `cost_is_partial`, `cost_basis`, `billing_basis`,
`pricing_source`, `pricing_version`, `cost_allocation`, `cost_share_usd`, `runtime`, `harness`,
`harness_version`, `models`, `chain_id`, `turns`, `turn_index`,
`turn_index_space`, `llm_calls`, `tool_call_count`, `tool_calls`,
`wall_ms`, `notional_value_usd`, `task_class`, `tags` (including the
reserved `project:`, `task:`, `client:`, `cost_center:` and `work_type:` keys),
`origin_kind`, `attempt`, `supersedes`, `synthetic`, `credential`, and the
amendment events. A projector MAY carry any of them as custom attributes
in its own namespace; they are not part of the convention.

GenAI attributes with no ALR source: `gen_ai.response.model`,
`gen_ai.response.id`, `gen_ai.agent.name`, and the operation detail of
`gen_ai.operation.name`.

## Verification

A human checks these against the raw files of the pinned commit before
publication:

1. The commit SHA of `open-telemetry/semantic-conventions-genai` verified
   against, recorded in the "Pinned state" paragraph above (the research
   gave none). Re-check that no tagged release exists.
2. The manifest schema string `gen-ai-dev/1.42.0-dev` and the dependency
   on core semantic conventions v1.44.0.
3. That every attribute used here is at Development stability.
4. The exact names: `gen_ai.provider.name`, `gen_ai.request.model`,
   `gen_ai.response.model`, `gen_ai.usage.input_tokens`,
   `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`,
   `gen_ai.usage.reasoning.output_tokens`, `gen_ai.conversation.id`,
   `gen_ai.agent.id`, `gen_ai.agent.name`, `gen_ai.operation.name`,
   `gen_ai.response.id`.
5. Which of `gen_ai.usage.cache_write.input_tokens` and
   `gen_ai.usage.cache_creation.input_tokens` the pinned commit uses, and
   the rename history.
6. The wording of the "SHOULD include" rules for `input_tokens`, the
   cache attributes and `reasoning.output_tokens`, and whether they are
   still SHOULD rather than MUST.
7. That no cost attribute exists in the attribute registry or the metrics
   definitions (the metrics were not checked).
8. The `gen_ai.provider.name` well-known values, including whether the
   Mistral value is `mistral` or `mistral_ai` and whether `moonshot_ai`
   is present.
9. The `gen_ai.operation.name` value `invoke_agent`.
10. The deprecation of `gen_ai.system`, `prompt_tokens` and
    `completion_tokens`.
11. Parent-span and error/status conventions, which the research did not
    cover.
