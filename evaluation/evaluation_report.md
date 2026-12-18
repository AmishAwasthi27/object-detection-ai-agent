# Evaluation Report

## Pipeline

```text
Claim Agent (keywords, hint) -> History Agent (risk only) -> Visual Review Agent (1 VLM call: claim
extraction + per-image + per-part findings) -> Judge Agent (deterministic policy) -> Output Validator
```

## Sample-set accuracy (honest: leave-one-out few-shots, no label replay)

| metric | value |
| --- | --- |
| claim_status_accuracy | 0.800 |
| claim_status_macro_f1 | 0.730 |
| issue_type_accuracy | 0.700 |
| object_part_accuracy | 0.950 |
| severity_accuracy | 0.650 |
| evidence_standard_met_accuracy | 0.950 |
| valid_image_accuracy | 0.900 |
| supporting_image_ids_accuracy | 0.950 |
| risk_flags_f1 | 0.787 |
| risk_flags_exact | 0.500 |
| core_row_accuracy | 0.550 |

Sample size is only 20 rows, so each row is 5 percentage points; treat differences of 1-2 rows as noise.

## Operational analysis

- Model: `gemini-2.5-flash` (temperature 0, JSON mode). One call per claim; all images of a claim go in that call.
- Sample run (last live run): 20 rows, 20 API calls, 29 images sent, 0 failures, total model latency 126s; this report run: 20 cache hits.
- Tokens (sample, measured): input 95,549, output 11,848 (~4,777 in / ~592 out per call).
- Test set: 44 rows, 82 images -> 44 calls, est. 210,208 input / 26,066 output tokens.
- Test set measured (last live run): 4 calls, 6 images, input 18,987 / output 2,398 tokens, 0 failures, total model latency 18s (~$0.01 at paid list price).
- Estimated test cost: ~$0.13 at paid gemini-2.5-flash list prices ($0.30/1M input, $2.50/1M output). Free tier is $0 but capped per model per day (the June run of this repo crashed on a 20 requests/day cap; the runner now degrades gracefully instead).
- Latency: ~6.3s per call; test set ~8 min sequential with the default 4s spacing.
- Rate limits: client-side spacing (`LLM_MIN_INTERVAL`, default 4s => <=15 RPM), retries honour the server's `retry in Ns` hint with exponential backoff, and daily-quota errors stop further calls immediately (remaining rows are routed to manual review instead of crashing; re-running resumes from cache).
- Caching: responses are cached on disk keyed by model + full prompt hash + image content hashes, so re-runs are free and any prompt change correctly invalidates the cache.
- Images are downscaled to <=1536px on the long side before upload to cut image tokens and latency.

## Known limitations

- 20 labeled rows cannot validate the policy statistically; results will move with the model version.
- Missing-contents claims are inherently weak: absence is hard to prove from photos, so they usually end as not_enough_information.
- Authenticity checks (screenshots, edits, AI images) rely on the VLM; flagged rows always go to manual review.
