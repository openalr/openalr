# OpenALR mappings (informative)

These documents map `alr/0.1` records to three external formats. They are
informative: they add no requirement to the OpenALR spec
([SPEC.md](../SPEC.md)), and where one disagrees with SPEC.md, SPEC.md
wins. The external specs are not stable in every case, so each document
names the version it maps and ends with a "Verification" list of the
external claims to check.

| Document | Target format | Target version | Target status |
|---|---|---|---|
| [alr-to-audr.md](alr-to-audr.md) | Agent Usage Detail Record (AUDR) | 1.1.0 | Released 2026-10-12 |
| [alr-to-otel.md](alr-to-otel.md) | OpenTelemetry GenAI semantic conventions | `semantic-conventions-genai` repository, `main` branch, no tagged release | Development; names can change |
| [alr-to-focus.md](alr-to-focus.md) | FOCUS, Cost and Usage dataset | 1.4 | Released 2026-06-04 |

Three points recur in all three:

- **Tokens.** The three targets count tokens in different ways (AUDR
  counters are disjoint; OTel input and output totals include the cache
  and reasoning counts). Each document gives the arithmetic.
- **Cost.** `cost_basis` decides where a cost figure may go; an
  `api-equivalent` figure is never a charge (SPEC §3.2.1, §7).
- **Parent and child.** None of the targets has `parent_inclusion`, so a
  projector applies SPEC §4 before it emits, so that no total counts a
  child twice.

## Verify before publication

The mapping documents were written from a research read of each target's
own site on 2026-10-26, through a tool that summarizes pages. They quote
no external definition, but every field name, pattern, enum value and
mandatory flag they state comes from that read and has not been checked
against the raw specification files. Before the repository is published, a
human works through the "Verification" list at the end of each document.
The OpenTelemetry mapping also needs a pinned commit SHA recorded where
the document marks it.
