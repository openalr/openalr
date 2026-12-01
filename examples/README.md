# OpenALR examples

Curated, real records pulled verbatim from this repo's own test fixtures
(`openalr/tests/fixtures/`), with exceptions: `attempts-summed.json`,
`forked-lineage.json`, `turn-chain.json`, `child-included.json`,
`tag-amendments.json`, `reserved-key-retag.json`, `session-gap.json` and
`interrupted-turn.json`, `allocated-turns.json`, `turn-shares.json`, `interrupted-no-usage.json`, `empty-session.json` and `subagent-parent-turn.json` are constructed illustrations, because the fixture set holds none of those shapes; `child-cost-in-parent.json` is
shaped on a real Claude Code 2.1.296 capture. Each file illustrates one part
of [`SPEC.md`](../SPEC.md).

- **`minimal-record.json`** — the sparsest valid `alr/0.1` record in the
  fixture set: nearly every optional field is `null` or absent. Illustrates
  §2.1, the required core a record must carry to be third-party-compliant.
  Note `cost_usd: null` here: an `error` outcome with no cost figure means
  honestly unknown, never zero.

- **`full-record.json`** — a richly populated record, including
  `notional_value_usd`, the spec's flagship extension (§2.2) for recording
  what a task was worth, distinct from what it cost, and `cost_basis:
  "metered"` — its `cost_usd` is money charged for the work.

- **`graded-lineage.json`** — a record plus its `alr-grade/0.1` amendment
  event (§3.1), same `request_id`. Shows how a quality grade attaches to a
  record after the fact without editing the record itself.

- **`cost-corrected-lineage.json`** — a record plus its `alr-cost/0.1`
  amendment event (§3.2), same `request_id`. The record's own `cost_usd` is
  `null` (unknown at emission time); the correction supplies the only cost
  figure — this is phone-bill-style accounting: adjustments are new line
  items, never edits to the original.

- **`superseded-lineage.json`** — two records sharing one `request_id`
  (§4 supersede semantics). The first record is an incomplete placeholder
  (`cost_usd: null`, zero tokens, a `<synthetic>` model placeholder); the
  second names it in `supersedes` and restates the work with the real,
  completed figures, so only the second is current. The link is what
  makes it a supersede — note the two records even share an
  `emitted_at`. Both remain in the ledger as history — nothing is deleted
  or edited in place. Both carry `cost_basis: "api-equivalent"`: the
  figure is a valuation at API list prices, not money charged, and an
  aggregate of spend keeps it apart from `metered` figures.

- **`attempts-summed.json`** — two records sharing one `request_id`
  WITHOUT `supersedes` (§4): the request timed out on `attempt` 1 and was
  run again as `attempt` 2. They are distinct units of work and both are
  counted — the request's cost is 0.0412 + 0.0587 = 0.0999 USD, not the
  latest record's 0.0587. `attempt` orders the records; it never implies
  supersession. `attempt` counts records, not executions: here the second
  record is a re-run, and a superseding restatement takes the next ordinal
  the same way.

- **`forked-lineage.json`** — a fork (§4.1): two records both name the
  first in `supersedes`, as happens when two emits for one session race.
  Both restate the same work; ordered by `emitted_at`, only the later one
  (emitted 41 ms after the other) is current, so the request's cost is
  1.1036 USD — not 0.4127 + 1.1036 + 1.1036. Because they raced, the two
  restatements even carry the same `attempt`.

- **`turn-chain.json`** — three turns of one session (`turn_index` 1, 2,
  3, §2.2), one request per turn. Turn 2 was first emitted as an
  incomplete placeholder and then restated with `supersedes`; the
  restatement keeps `turn_index` 2 and takes `attempt` 2. Four records,
  three current: the session's cost is 0.0120 + 0.0215 + 0.0178 =
  0.0513 USD. `turn_index` orders turns; the `supersedes` link alone
  decides which record is current.

- **`child-included.json`** — a parent and a child whose figures are
  already inside the parent's (`parent_inclusion: "included_in_parent"`,
  §4), as when a harness reports one usage total for the whole task tree.
  The child's own numbers are detail: the totals equal the parent alone
  (0.0412 USD, 20,000 input tokens), never parent plus child.

- **`child-cost-in-parent.json`** — a parent and a child with tokens
  separate but cost inside the parent (`parent_inclusion:
  "cost_in_parent"`, §4), the shape of a real Claude Code 2.1.296
  subagent capture. The parent's cost (0.0230513 USD) already covers the
  whole session; the child carries `cost_usd: null` and its own tokens.
  Totals: the cost is the parent's alone, and the tokens are parent plus
  child (6 input, 145 output).

- **`tag-amendments.json`** — two records of one request and five
  `alr-tag/0.1` events (§3.3): `phase:review` is added, removed, then
  re-added (present at the end); `hotfix` is added with `alr_id`, so it
  reaches the second record's lineage only; and one event names a request
  the set does not hold, so it is unmatched — kept and surfaced, never
  dropped. Tag examples use a neutral organization id.

- **`reserved-key-retag.json`** — one record tagged with three reserved
  keys (§2.3) and two `alr-tag/0.1` events that move it to another
  project and task. Each `add` of a reserved-key tag REPLACES the
  record's value for that key (§3.3.1, step 4), so the effective tags are
  `project:ACME-2026-15`, `task:ACME-2026-15:build` and `client:acme`:
  one value per key, never two, so the record stays allocatable.
  `task_class: "code-review"` is the kind of work; `task:` is the work
  item it is for.

- **`session-gap.json`** — three records of one session and three
  `alr-session/0.1` events (§3.4). Event 1 sets the session's starting
  state (`project:` and `task:` tags, metering on) from turn 1; event 2
  stops metering from turn 3; event 3 restarts it from turn 6. The
  records carry turns 1, 2 and 6 in the `eager` space (§2.2,
  `turn_index_space`): turns 3–5 ran unmetered (6 − 3 = 3 turns), and
  numbering kept advancing through them. The session's totals (0.0522
  USD) are therefore a lower bound (§3.4.2), and a viewer can show
  "turns 3–5 unmetered: operator stopped metering". The events change
  no record: each record already carries the tags in force at its turn.
  The records also name their billing credential by `label` alone
  (`credential`, §2.4), which is always acceptable.

- **`interrupted-turn.json`** — two turns of one session. Turn 1
  finished (`outcome: "ok"`); the operator stopped turn 2 before it
  finished, after it had consumed tokens, so it is recorded with
  `outcome: "interrupted"` (§2.1) and its cost counts: the session's
  cost is 0.0216 + 0.0363 = 0.0579 USD. Both records carry a
  `cost_center:` tag beside `project:` (§2.3), one value per reserved
  key. They name their billing credential (§2.4) by both `label` and
  `id`: here `id` is the provider's non-secret workspace identifier,
  which the operator opted in to emitting (it can identify an account,
  §6). It names the credential; it is never key material or derived
  from it.

- **`allocated-turns.json`** (a constructed illustration) — two turns of
  one session whose harness reported only a cumulative session total,
  0.0600 USD (`pricing_source: "harness_reported"`). The emitter split it
  over the turns by token count, 6,400 of 16,000 tokens and 9,600 of
  16,000, and marks each share `cost_allocation: "token-weighted"`
  (§2.2). The shares sum exactly to the total: 0.0240 + 0.0360 = 0.0600
  USD. Either figure alone is an allocated estimate, not a measurement
  of that turn.

- **`turn-shares.json`** (a constructed illustration) — a session record
  that carries the session's cost, 0.0600 USD, and two turns that are
  `cost_in_parent` children of it. The session record's tokens are zero:
  the work, and so every token, belongs to the turns, and a
  `cost_in_parent` child's tokens are its own and are added (§4), so
  the file counts 14,000 input and 2,000 output tokens once. A session
  record that carried the turns' token total as well would count them
  twice. Each turn writes `cost_usd: null` and
  states its share of the session's cost in `cost_share_usd` (§2.2):
  0.0240 USD, measured for turn 1, and 0.0360 USD, obtained by token
  weighting for turn 2 (`cost_allocation: "token-weighted"`). The shares
  sum to the session total, and they are never added: summing `cost_usd`
  gives 0.0600 USD once. A consumer may use the shares to break the
  session's cost down by turn.

- **`subagent-parent-turn.json`** (a constructed illustration) — a
  subagent record and the turn that spawned it. The child's
  `parent_request_id` is `req-turn-1`, the `request_id` of the spawning
  turn's record (§2.2), never the session id `sess-4e90`, which has no
  record. A consumer that cannot resolve a `parent_request_id` to any
  record reads the child as `separate` (§4), so it still counts.

- **`interrupted-no-usage.json`** (a constructed illustration) — a turn
  the operator cancelled, for which the harness reported no usage. It
  still has a record (§2.1, `outcome`): `outcome: "interrupted"`,
  `cost_usd: null` and `cost_is_partial: true` (cost unknown, captured
  usage known incomplete), with `tokens` a lower bound. It is not a
  zero-cost record, and the turn is not left unemitted.

- **`empty-session.json`** (a constructed illustration) — the
  permitted-but-discouraged case for a session in which no turn ran
  (§3.4.2 item 3). The default is no record at all; a producer that
  writes one anyway MUST make it, as here, a session-level record whose zero
  cost is KNOWN (`cost_usd: 0`, zero tokens, `cost_is_partial: false`).
  A `cost_usd: null` there would turn every total that includes the
  record into a lower bound for work that never happened.

- **`plan-accepted.json`** (a constructed illustration) — earned value
  (§9). One `alr-plan/0.1` plan for project `ACME-2026-14` in the
  `api-equivalent` basis, two dated tasks with a `human_baseline` each;
  three records; one `alr-acceptance/0.1` acceptance of the `design`
  task. A second plan version, issued 2026-10-27, moves only `build`'s
  dates (`change: "schedule"`, no money moves). As of
  2026-10-26T00:00:00Z the version in force is still version 1: BAC
  26.00; EV 6.00 (only `design` is accepted, 0/100 rule); AC 7.80
  (2.40 + 5.10, plus 0.30 from a record with no `task:` tag, reported
  as unassigned); PV 9.33 (all of `design`, and one day of `build`'s
  six); CPI 0.77, SPI 0.64. Worth it: `design`'s baseline value is
  8 h × 150 = 1,200.00 USD, an `estimate`, beside its AC of 2.40;
  `build`, not yet accepted, claims no baseline.

- **`replan-withdrawal.json`** (a constructed illustration) — a re-plan
  and a withdrawal (§9.1.2, §9.2). Project `ACME-2026-15` is planned in
  the `metered` basis with no planned dates, so PV and SPI are
  unavailable and CPI still holds. Version 2 re-estimates `spec`
  (`re_estimate`), adds `migrate` (`scope`) and drops `docs`
  (`dropped_tasks`, `scope`). `spec` is accepted, withdrawn for rework,
  then accepted again: `seq` decides, so the withdrawal (stamped a
  minute BEFORE the first acceptance, clock skew) still reverses it.
  Against version 2: BAC 21.00; EV 16.00 (`spec` 12 + `review` 4);
  `docs` was accepted but earns nothing, an unplanned acceptance, and
  its 0.50 of spend is reported as unplanned within the AC of 4.50;
  CPI 3.56. Against version 1 (§9.3 item 6): EV 17.00, CPI 3.78.

- **`plan-no-human-effort.json`** (a constructed illustration) — stating
  no human effort (§9.1.1). One `alr-plan/0.1` plan with three tasks:
  `build` has a baseline of 24 h × 120 = 2,880.00 USD (an `estimate`);
  `orchestration` has `human_baseline: []` with a method and a note, a
  stated zero whose people's hours are counted in `build`; `docs` omits
  the member, so its baseline is not stated. In the worth-it figures
  (§9.3 item 7) `orchestration`, once accepted, counts 0.00 in the
  baseline sum and is reported as stated no human effort, never divided
  by; `docs` claims nothing.

Across these examples, remember: `cost_usd: null` always means honestly
unknown, never zero.
