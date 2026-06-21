# Hybrid Filter Scoring Breakdown

## Overview

The military digest pipeline uses a **hybrid relevance scoring system** to filter events before they reach editorial review. Events must achieve `hybrid_relevance_score >= 4.0` to proceed.

## Scoring Components

### 1. Static Keyword Score (0-2 points)
Hard-coded keywords in the prompt covering:
- **Regions**: Ближний Восток, Европа/НАТО, США, Польша, Украина, Приднестровье, Закавказье
- **Themes**: конфликты, санкции, дипломатия, ОМП, разведка, военные учения

**Calculation**: `min(2, count(static_keyword_matches) * 0.5)`

### 2. Dynamic Keyword Score (0-3 points)
Auto-generated from newsnow.co.uk and tass.ru frontpages every ~24 hours.

**Current Active Keywords** (as of 2026-05-13):
| Keyword | Weight | Support Count |
|---------|--------|---------------|
| трамп | 0.95 | 4 |
| иран | 0.95 | 3 |
| перемирие | 0.85 | 1 |
| санкции | 0.85 | 1 |
| израиль | 0.80 | 1 |
| западный берег | 0.75 | 1 |
| нефть | 0.80 | 1 |
| орузм | 0.80 | 1 |
| ун | 0.75 | 1 |
| глобальный конфликт | 0.75 | 1 |
| китай | 0.70 | 1 |
| стармер | 0.60 | 2 |
| лейбористы | 0.55 | 2 |
| поселенцы | 0.55 | 1 |
| насилие | 0.50 | 1 |
| пушилин | 0.60 | 1 |
| зеленский | 0.55 | 1 |
| сигналы из сша | 0.50 | 1 |
| переговоры | 0.60 | 1 |

**Calculation**: `sum(dynamic_keyword_weight * match_count)` capped at 3.0

### 3. Context Bonus (0-3 points)
Matches between event content and predefined context pairs (e.g., "США + санкции", "НАТО + учения").

**Calculation**: `min(3, count(context_pair_matches) * 1.0)`

### 4. Embedding Boost (0-1 point)
Vector similarity bonus from embedding model (text-embedding-mxbai-embed-large-v1).

**Calculation**: Normalized cosine similarity with military-political query vector.

### 5. Noise Penalty (0-1 point subtracted)
Deduplication penalty for events with high semantic overlap.

**Calculation**: `min(1, noise_factor)` where noise_factor increases with duplicate count.

## Final Score Formula

```
hybrid_relevance_score = static + dynamic + context + embedding - noise_penalty
```

## Example: McDonald's Trademark Event

| Component | Score | Notes |
|-----------|-------|-------|
| Static | 0.8 | Matched "Россия" |
| Dynamic | 1.705 | Matched "трамп", "стармер" (unrelated but present in headlines) |
| Context | 2.4 | Various pair matches |
| Embedding | 0.715 | Vector similarity bonus |
| Noise | -0.7 | Deduplication penalty |
| **Total** | **4.92** | **INCLUDED** for further processing |

Despite being included, the event was rejected later due to:
- `relevance_for_rf: "needs_analysis"` (no explicit Russia-interest framing)
- Non-military topic (business/trademarks vs defense/security)

## Filter Thresholds

| Score Range | Decision | Action |
|-------------|----------|--------|
| >= 6.0 | High relevance | Auto-approve if `relevance_for_rf = "high"` |
| 4.0 - 5.9 | Medium relevance | Include for editorial review |
| < 4.0 | Low relevance | Exclude from pipeline |

## Debug Commands

```bash
# View full event with hybrid scores
cat /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json | python3 -m json.tool

# Quick score check
grep -h "hybrid_relevance_score" /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json

# View dynamic keywords
cat /home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json | python3 -m json.tool

# Check which keywords matched an event
grep "dynamic_matched_keywords" /home/maksim/.hermes/digest/runtime/pipeline/*/items/ev_cluster_*/event_in.json
```

## File Locations

- **Dynamic keywords**: `/home/maksim/.hermes/digest/runtime/dynamic_keywords_latest.json`
- **Event scores**: `/home/maksim/.hermes/digest/runtime/pipeline/<run_id>/items/ev_cluster_<id>/event_in.json`
- **Pipeline manifest**: `/home/maksim/.hermes/digest/runtime/pipeline/<run_id>/manifest.json`

## References

- `dynamic_keywords_management.md` — How dynamic keywords are generated and managed
- `event_rejection_analysis.md` — Why events get rejected despite passing hybrid filter