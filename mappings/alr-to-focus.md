# ALR to FOCUS 1.4 mapping (informative)

Status: informative. This document adds no requirement to the OpenALR
spec ([SPEC.md](../SPEC.md)); where it disagrees with SPEC.md, SPEC.md
wins.

- **Source format:** `alr/0.1` records, with cost corrections applied
  (SPEC §3.2.1).
- **Target:** the FinOps Open Cost and Usage Specification (FOCUS), version
  1.4 (tag `v1.4`, released 2026-06-04 per the research), Cost and Usage
  dataset (65 columns, 21 of them Mandatory). The other datasets (Billing
  Period, Contract Commitment, Invoice Detail) were not read.
- **Sources read:** <https://focus.finops.org/docs/specification/v1-4/>
  (columns, the Cost and Usage dataset, the changelog, custom column
  handling, key-value format), and
  <https://github.com/FinOps-Open-Cost-and-Usage-Spec/FOCUS_Spec/releases/tag/v1.4>,
  read 2026-10-26. Column pages live under
  `https://focus.finops.org/docs/specification/v1-4/columns/cost-and-usage/<slug>/`.

## 1. One row per ALR

A FOCUS row is a charge. The projector emits one Cost and Usage row per
current ALR (after supersession, SPEC §4.1), and applies the parent rules
of section 8 first. FOCUS's four mandatory cost columns are non-null; an
ALR whose `cost_usd` is `null` therefore has no honest row (section 2).

## 2. The four mandatory cost columns, and `cost_basis`

FOCUS defines, as the research read them: `BilledCost`, the cost as
invoiced in a billing period (0 when fully covered); `EffectiveCost`, the
cost of what was recognized in the charge period; `ListCost`, the list unit price times the pricing quantity;
`ContractedCost`, the contracted unit price times the pricing quantity
(defaulting to `ListCost`). All four are Decimal, Mandatory and not
nullable.

`cost_basis` (SPEC §2.2) decides how an ALR's figure is placed. An
`api-equivalent` figure is a valuation at list price with no money
charged; it NEVER becomes `BilledCost` (SPEC §7). The cost used is the
effective cost of the record after corrections (SPEC §3.2.1), `E` below.

| `cost_basis` | `BilledCost` | `EffectiveCost` | `ListCost` | `ContractedCost` |
|---|---|---|---|---|
| `metered` | `E` | `E` | see note 1 | see note 1 |
| `api-equivalent` | `0` | `0` | `E` | `E` (the FOCUS default is `ListCost`) |
| absent | the row is not written to a billed-cost dataset; a projector that must write it treats the basis as unknown and reports it | | | |

- **Note 1.** ALR records what was charged, not a list or contract price.
  A projector with a price book (`pricing_version`) MAY fill `ListCost`
  and `ContractedCost` from it. Otherwise FOCUS offers no honest value
  and the columns are mandatory; the lean is `ListCost` and
  `ContractedCost` equal to `E` with the assumption stated in the
  data-source documentation (no discount is known). This is a judgment.
- **`EffectiveCost` for `metered`** equals `E` because ALR records no
  commitment amortization. A deployment that amortizes commitments
  computes its own.
- The `api-equivalent` zeros are a judgment: they keep the valuation out
  of every billed-cost and effective-cost total while the figure stays on
  the row in `ListCost`. A deployment SHOULD keep `api-equivalent` rows in
  a dataset apart from `metered` rows, so that no total over a FOCUS file
  adds a valuation to a charge. In a mixed file, mark each row with the
  custom column `x_AlrCostBasis` (section 7).
- **`cost_usd: null`:** no row is written. Unknown is never zero (SPEC
  §2.1) and the four columns cannot be null. The projector reports the
  skipped record. `cost_is_partial: true` with a number is a lower bound;
  carry it in `x_AlrCostIsPartial`.
- **Currency:** `BillingCurrency` is `USD`, an ISO 4217 code, which fits
  the research reading that it is a national currency matching the
  invoice. SPEC §2 defines every ALR figure as US dollars. A deployment
  that converts to another currency does so with a rate it supplies; a
  projector never infers a rate from a record.

## 3. Time

| FOCUS column | ALR source | Note |
|---|---|---|
| `ChargePeriodStart` | `started_at`; without it, `finished_at` minus `wall_ms` when `wall_ms` is present | Inclusive start. When neither exists, the period is not established by ALR (research gap); the projector uses `finished_at` and states it. |
| `ChargePeriodEnd` | `finished_at` | FOCUS makes the end exclusive; the projector MAY add the smallest representable step so the instant `finished_at` falls inside the period. |
| `BillingPeriodStart`, `BillingPeriodEnd` | none | Mandatory in FOCUS; ALR has no billing period. The projector supplies the invoice period the charge period falls in. |

`assigned_at` and `emitted_at` have no column. Timestamps are
RFC 3339 instants (SPEC §2); FOCUS DateTime format rules were not read
(verification item 7).

## 4. Charge columns

| FOCUS column | Value |
|---|---|
| `ChargeCategory` | `Usage` (the FOCUS values are `Usage`, `Purchase`, `Tax`, `Credit`, `Adjustment`). An ALR is consumption, never a purchase, tax or credit. |
| `ChargeDescription` | `billing_basis` when present (SPEC §7: descriptive text, never an aggregation key); otherwise a short text such as the model and provider. FOCUS says it should not be null. |
| `ChargeClass` | Mandatory in FOCUS (it is one of the 21). The research read no value list for it, beyond the word `Correction` appearing in the quantity rules. Not established (research gap). A projector leaves the regular value for a normal row and decides the correction rows per the published FOCUS text. |

## 5. Providers

| FOCUS column | Source |
|---|---|
| `ServiceProviderName` | `provider`, through a lookup from the identifier to the provider's name (SPEC §7), for example `anthropic` to `Anthropic`. The identifier is not the name FOCUS expects. This column replaced `ProviderName` in FOCUS 1.3. A record with no `provider` has no value; the column is Mandatory and not nullable, so the projector supplies one from configuration. |
| `HostProviderName` | An ALR records no underlying infrastructure, so there is no source. FOCUS makes it equal to `ServiceProviderName` when the host is not exposed; SPEC §7 says the same. The projector sets it equal to `ServiceProviderName`, unless `provider` itself names the host (`aws.bedrock`, `gcp.vertex_ai`, `azure.ai.openai` name a cloud that hosts the model); then the lookup may give that cloud as the service provider. Not established whether FOCUS wants the model vendor or the cloud as the service provider in those cases (research gap, verification item 5). |
| `InvoiceIssuerName`, `BillingAccountId`, `BillingAccountName` | Mandatory in FOCUS; no ALR source. The projector supplies them. `credential.id` and `credential.label` (SPEC §2.4) name a credential, not a billing account; they MAY inform a lookup, but they are not mapped directly. |

## 6. Quantities, resource, service and SKU

- **Quantities.** An ALR holds token counts but one cost figure, so the
  cost cannot be split by token class and one row has one quantity. The
  lean:
  - `ConsumedQuantity` and `PricingQuantity` = total tokens (`reasoning`
    is inside `output`; do not add it again, SPEC §2.1). `input`,
    `cache_read` and `cache_write` are disjoint and additive (SPEC §2.1),
    so total = `input + output + cache_read + cache_write`. For example
    `input: 1200`, `cache_read: 5000`, `cache_write: 300` and `output: 900`
    give 7400.
  - `ConsumedUnit` and `PricingUnit` = a tokens unit. The unit text
    format FOCUS requires was not read (research gap, verification item
    6).
  - The per-class counts MAY ride in the custom columns of section 7.
  FOCUS requires `PricingQuantity` and `PricingUnit` for Usage rows.
- **Resource.** `ResourceId` and `ResourceName` are conditional and
  nullable; FOCUS defines the id as provider-assigned. SPEC §7 projects
  `agent_id` onto `ResourceId` and `task_class` onto a `Tags` entry. The
  lean: `ResourceId` = `agent_id`, a producer-assigned id rather than a
  provider-assigned one (a judgment); `ResourceName` null.
- **Service.** `ServiceName` (Mandatory, an offering display name that
  maps to exactly one `ServiceCategory`) = the model, or the provider's
  offering name from the lookup; `ServiceCategory` = `AI and Machine
  Learning` (one of the 19 category values the research lists). `task_class`
  is not a service; it goes to `Tags` (section 7).
- **SKU.** `SkuId` is conditional and nullable. An ALR has no SKU:
  leave it null. The model name is not a SKU id.

## 7. Tags and custom columns

`Tags` is a JSON object (FOCUS key-value format): unique keys; values are
numbers, strings, booleans or null; a tag without a value is written as
`true`; provider-defined keys carry a prefix.

- **Reserved keys (SPEC §2.3).** `project:ACME-2026-14` becomes the key
  `project` with the string value `ACME-2026-14`; likewise `task`,
  `client`, `cost_center` and `work_type`. A record with two tags of one reserved key
  is ambiguous (SPEC §2.3), and neither value is written.
- **Other keyed tags** (`<key>:<value>`) follow the same rule; keys must
  stay unique. **Free tags** (no colon) are written with the value `true`.
  Use the effective tags after `alr-tag/0.1` events (SPEC §3.3.1).
- `task_class` MAY be written as a tag named `task_class`.

**Custom columns.** FOCUS requires a custom column to carry the `x_`
prefix; the name after the prefix SHOULD be PascalCase and alphanumeric,
at most 50 characters in all, with an `Id` or `Name` suffix where it fits;
a JSON custom column's schema MUST be documented. ALR-only fields that a
deployment wants to keep on the row use this rule:

| Custom column | ALR source |
|---|---|
| `x_AlrId` | `alr_id` |
| `x_AlrRequestId` | `request_id` |
| `x_AlrAgentId` | `agent_id` (also in `ResourceId` above) |
| `x_AlrSessionId` | `session_id` |
| `x_AlrConversationId` | `conversation_id` |
| `x_AlrModel` | `model` |
| `x_AlrCostBasis` | `cost_basis` |
| `x_AlrCostIsPartial` | `cost_is_partial` |
| `x_AlrOutcome` | `outcome` |
| `x_AlrParentInclusion` | `parent_inclusion` |
| `x_AlrInputTokens`, `x_AlrOutputTokens`, `x_AlrCacheReadTokens`, `x_AlrCacheWriteTokens`, `x_AlrReasoningTokens` | `tokens.*` |
| `x_AlrSynthetic` | `synthetic` |

These names are this document's suggestion, not FOCUS names. The rule is
the one that matters: an ALR-only field has no FOCUS column, and it is
carried, if at all, in an `x_` column, never in a column that FOCUS
defines. `notional_value_usd` is a valuation of the task and not a cost;
it MUST NOT go into any of the four cost columns.

## 8. Parent and child

FOCUS has no inclusion notion (not researched). Apply the ALR rule before
projecting (SPEC §4):

| ALR child | Row |
|---|---|
| `separate`, absent, or unresolved parent | A normal row. |
| `cost_in_parent` | A row with the child's token quantities and zero in all four cost columns, because the parent's `cost_usd` already covers its cost. Mark it with `x_AlrParentInclusion`. |
| `included_in_parent` | No row; the parent's figures already include it. |

The zero in the `cost_in_parent` row is a judgment, taken so a sum over
the file never adds a child's cost twice.

## 9. What does not map

ALR fields with no FOCUS column other than a custom one: everything in
the table of section 7, plus `alr_schema`, `emitted_at`, `assigned_at`,
`runtime`, `harness`, `harness_version`, `models`, `chain_id`, `turns`,
`turn_index`, `turn_index_space`, `llm_calls`, `tool_calls`,
`tool_call_count`, `attempt`, `supersedes`, `pricing_source`,
`pricing_version`, `cost_allocation`, `cost_share_usd`, `credential`, and `notional_value_usd`.

FOCUS columns with no ALR source: the commitment and contract columns,
`BillingAccountId`, `BillingAccountName`, `InvoiceIssuerName`,
`BillingPeriodStart`, `BillingPeriodEnd`, the unit-price columns, and
region and sub-account columns. The projector supplies the mandatory
ones from configuration.

## Verification

A human checks these against the raw FOCUS 1.4 pages before publication:

1. The release tag `v1.4` and its date (the research took the year from an
   API timestamp only), and the dataset and column counts (65 columns,
   21 Mandatory).
2. The four cost columns: names, Mandatory level, not-nullable, and the
   definitions of `BilledCost` (0 when fully covered), `EffectiveCost`,
   `ListCost` and `ContractedCost` (default `ListCost`).
3. `BillingCurrency` (ISO 4217 code).
4. `ChargeCategory` values; `ChargeDescription` nullability; the values
   of `ChargeClass` and how Correction rows are marked.
5. `ServiceProviderName` and `HostProviderName` definitions and the
   equal-when-not-exposed rule; that `ServiceProviderName` replaced
   `ProviderName`; and whom FOCUS names as service provider for a model
   served through a cloud.
6. `ConsumedQuantity`, `ConsumedUnit`, `PricingQuantity`, `PricingUnit`
   rules and the required unit text format.
7. `ChargePeriodStart` and `ChargePeriodEnd` inclusivity and the DateTime
   format.
8. The `ServiceCategory` value `AI and Machine Learning` and the number
   of categories (19).
9. `ResourceId`, `ResourceName`, `SkuId` nullability, and the `Tags`
   key-value format (unique keys, value types, valueless tag as `true`).
10. The custom column rule: `x_` prefix, PascalCase, at most 50
    characters, documented JSON schema.
11. The 21 Mandatory Cost and Usage columns listed in the research.
