# Hand JSON Schema

One JSON object per hand (array in `hands.json`). Pydantic models live in
`poker_extractor/schema.py`. **Data integrity is the product:** a wrong value is worse
than a missing one. Every hand carries a `validation` block; the backtester should grade
only hands with `validation.gradeable == true`.

## Top level

| field | type | meaning |
|---|---|---|
| `hand_id` | str | `"{video}_{seq:04d}_c{counter}"` (counter = the bomb-pot hand index). |
| `source` | obj | `{ site, video, video_offset_sec }` — scrub the clip to `video_offset_sec`. |
| `game` | obj | `{ variant, format, max_seats, stakes:{sb,bb,ante,currency} }`. |
| `table_id` | str? | table identifier if read. |
| `is_bomb_pot` | bool | bomb pot (everyone antes, no preflop betting, straight to flop). |
| `button_seat` | str? | seat id of the dealer button. |
| `hero` | obj | `{ seat, position, hole_cards }`. |
| `players` | list | see below. |
| `board` | list[str] | final community cards, e.g. `["Ks","3c","Jh","Td","Tc"]`. |
| `streets` | list | per-street actions; see below. |
| `pots` | list | main/side pots `{ amount, eligible:[seat] }`. |
| `showdown` | list | `{ seat, position, cards, result, amount }`; `amount` = GROSS awarded. |
| `result` | obj | pot / rake / hero_net; see below. |
| `bounty` | obj | 7-2o bounty; see below. |
| `confidence` | obj | granular per-read confidence + rollups. |
| `validation` | obj | the grading gate; see below. |
| `needs_review` | bool | `= not validation.gradeable`. |
| `review_reasons` | list[str] | `= validation.failures`. |

Seats use stable physical ids: `hero` (bottom), `TL/TR` (top), `ML/MR` (middle),
`LL/LR` (lower). `position` is the poker label (BTN/SB/BB/UTG/…/CO) derived from the button.

## Players

`{ seat, name, position, starting_stack, end_stack, is_hero, hole_cards, stack_conf }`
- `starting_stack` is **before** posting blinds/antes; `end_stack` is the settled stack
  (taken from the next hand's start, ignoring between-hand rebuys).
- `hole_cards` is populated for hero always, and for villains only when shown at showdown.

## Streets and the `amount` convention  *(critical)*

`streets` is an ordered list of `{ name, board, actions, pot_after }`:
- `name` ∈ `preflop|flop|turn|river`.
- **Board convention:** each street lists ONLY the cards dealt **on that street** —
  `preflop` = `[]`, `flop` = 3, `turn` = 1, `river` = 1. The **concatenation** of all
  street boards equals the top-level `board` exactly (checked by `board_concat_consistent`).
- `pot_after` = cumulative **matched** pot through that street; **non-decreasing** by
  construction (recomputed from action amounts, not from the noisy on-screen pot).

Each action `{ seat, position, action, amount, to, all_in, inferred }`:
- **`amount` = the incremental chips this player commits on THIS action** — uniform for
  every action type (`post_sb`/`post_bb`/`post_ante`/`call`/`bet`/`raise`; `fold`/`check`
  have `amount = 0`).
- **`to` = the total street bet level after the action** (a raise to 9 from a prior 2 has
  `amount = 7, to = 9`). `null` for folds/checks/posts where a level isn't meaningful.
- `all_in` = this action put the player all-in. `inferred = true` means the action was not
  directly observed but is **forced by the rules** (e.g. a dealt-in player who committed
  nothing more and is not in the pot at the end must have folded). Nothing is inferred to
  make chips reconcile — only to keep the betting sequence complete and ordered.

**Reconciliation:** `Σ amount (all actions)` = total chips committed = `pot + uncalled_returned`.
Awards reconcile as `Σ gross_award + rake == pot`.

**Pot accounting is live-aware, per street.** Chips a player commits are in the pot only if
*matched by another player who stayed live*. Chips that were "matched" only by players who
then **folded** are dead money (still in the pot), but the aggressor's excess over the highest
*live* call is **returned uncalled**. Consequence: when everyone folds to a raise, the raiser
collects only the dead blinds/antes and the **entire raise is returned** (e.g. SB 1 + BB 2,
UTG raises to 10, all fold → `pot = 3`, `uncalled_returned = 10`, not `pot = 5`). All-in
short calls produce the matched main/side pots in `pots[]`.

## Result, pots, rake

`result = { pot, rake, uncalled_returned, hero_net, hero_net_stack }`
- `pot` = total **matched** chips (pre-rake). `uncalled_returned` = chips handed back to the
  last aggressor when nobody could call.
- `rake` is **derived** (`pot − Σ gross_award`), never hardcoded; `null` if it can't be
  determined plausibly (then the hand is flagged). Observed rake on this table ≈ 5%.
- `hero_net` = hero's net for the hand from action accounting
  (`gross_award − hero_committed`, or `−hero_committed` when hero doesn't win).
  `hero_net_stack` = the independent cross-check from stack deltas; they must agree.
- `pots[]` lists main/side pots with `eligible` (non-folded contenders) for split/all-in pots.

## Bounty

`bounty = { active, type:"72o", value_bb:3, holder_seat, collected }` — the table's 7-2
offsuit bounty.
- `active` = the bounty is in play this hand. It is **`false` in bomb pots** (no preflop
  play); `true` otherwise.
- `holder_seat` = the seat **dealt** 7-2 offsuit when that is **known**. We read hero's cards,
  so this is `hero` iff hero holds 7-2o, else `null` (villains' cards are unread, so a villain
  72o holder cannot be asserted and stays `null` — never guessed).
- `collected` = `true` only if the 7-2o holder **won a pot** with it at showdown.

## Confidence

`confidence = { hand_level, hero_cards:[{card,conf}], board:[{card,conf}],
stacks:{seat:conf}, min_card_conf, min_stack_conf }`. **Both** the granular per-read values
**and** the hand-level rollups are kept (the rollup is the worst-case of the two minima).

## Validation gate

```
validation: {
  gradeable: bool,                          // all checks true
  checks: {
    actions_complete,        // every dealt-in player accounted for; betting closed
    actions_ordered,         // correct betting order, no rule contradictions
    no_double_act,           // no seat acts twice in a row within a street
    position_consistent,     // every position matches what button_seat implies
    board_concat_consistent, // per-street boards concatenate exactly to the final board
    streets_well_formed,     // card counts per street + pot_after monotonic
    pot_reconciles,          // settled_pot == Σ contributed − uncalled, and awards + rake == pot
    hero_net_reconciles,     // action-accounted hero_net agrees with stack delta
    hero_cards_present,      // hero's two hole cards were read
    min_card_conf_ok         // all card reads ≥ 0.60 confidence
  },
  failures: [ "human-readable reason", ... ]
}
```
`needs_review`/`review_reasons` are derived from this block. A failing check means the hand
is **flagged, not silently corrected** — the backtester drops it.
