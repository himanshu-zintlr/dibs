# Round 1 (2026-12-22): rules-only filter does NOT pass

Gate: at least 8 of 10 alerts are real work buyers, on posts the rules were not tuned on.

| | tuning half (307 posts) | sealed half (263 posts) |
|---|---|---|
| Alerts that were real work buyers | 9 of 9 | **6 of 11 (55%)** |
| Work buyers found | 9 of 13 | 6 of 15 |
| Any genuine ask, no pack filter | 38 of 44 | 30 of 43 (70%) |

- 570 unique posts, past 12 months, Hacker News + Bluesky, at most 25 newest per query.
- No real B2B-data or CRM buyer was labelled in either half. Work asks were agencies, freelancers and team software.
- Labels were made by one AI reader (Claude), mostly from ~270-character excerpts, before the filter ran. No human has checked them.
- The filter was frozen before the sealed half was opened (`frozen.sha256`). That half has now been read: the next version needs a fresh one.

# Round 2 (2026-12-22): rules + AI check PASSES

505 new posts about CRMs and business data, all years, from Hacker News, Bluesky and Stack Exchange (`collect_b2b.py`).
Tuning half: 245 posts. Sealed half: 260 posts, labelled before any filter ran on them.

| Sealed half | Alerts that were real work buyers | Work buyers found |
|---|---|---|
| Rules only | 32 of 52 (62%) | 32 of 51 |
| **AI check + pack match** | **40 of 47 (85%)** | 40 of 51 |

By batch, the AI check scored 23 of 28 and 17 of 19. Reproduce the scoring with `python eval/score_ai.py a b`.

Limits:
- Labels were made by Claude from excerpts; no human has checked them. The judge was a smaller Claude model, so the two may share blind spots.
- The judge ran as two blind Claude Code agents reading `judge_prompt.md`, not through the shipped API call. The shipped prompt also asks for `wants`, `must_haves` and `reason`. That version has not been scored.
- Many "buyers" want free data or tools. A real ask is not always a paying customer.
- No LinkedIn posts were tested.
- `frozen_round2.sha256` covers the rules, prompt and packs as tested. Patrol searches were added to the packs afterwards.
