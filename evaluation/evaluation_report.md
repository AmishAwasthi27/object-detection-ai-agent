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
| claim_status_macro_f1 | 0.786 |
| issue_type_accuracy | 0.700 |
| object_part_accuracy | 0.900 |
| severity_accuracy | 0.600 |
| evidence_standard_met_accuracy | 1.000 |
| valid_image_accuracy | 0.900 |
| supporting_image_ids_accuracy | 0.900 |
| risk_flags_f1 | 0.815 |
| risk_flags_exact | 0.600 |
| core_row_accuracy | 0.450 |

Sample size is only 20 rows, so each row is 5 percentage points; treat differences of 1-2 rows as noise.

## Operational analysis

- Model: `gemini-2.5-flash` (temperature 0, JSON mode). One call per claim; all images of a claim go in that call.
- Sample run (last live run): 20 rows, 20 API calls, 29 images sent, 0 failures, total model latency 91s; this report run: 20 cache hits.
- Tokens (sample, measured): input 92,827, output 10,810 (~4,641 in / ~540 out per call).
- Test set: 44 rows, 82 images -> 44 calls, est. 204,219 input / 23,782 output tokens.
- Test set measured (last live run): 44 calls, 82 images, input 224,199 / output 26,791 tokens, 0 failures, total model latency 244s (~$0.13 at paid list price).
- Estimated test cost: ~$0.12 at paid gemini-2.5-flash list prices ($0.30/1M input, $2.50/1M output). Free tier is $0 but capped per model per day (the June run of this repo crashed on a 20 requests/day cap; the runner now degrades gracefully instead).
- Latency: ~4.6s per call; test set ~6 min sequential with the default 4s spacing.
- Rate limits: client-side spacing (`LLM_MIN_INTERVAL`, default 4s => <=15 RPM), retries honour the server's `retry in Ns` hint with exponential backoff, and daily-quota errors stop further calls immediately (remaining rows are routed to manual review instead of crashing; re-running resumes from cache).
- Caching: responses are cached on disk keyed by model + full prompt hash + image content hashes, so re-runs are free and any prompt change correctly invalidates the cache.
- Images are downscaled to <=1536px on the long side before upload to cut image tokens and latency.

## Known limitations

- 20 labeled rows cannot validate the policy statistically; results will move with the model version.
- Missing-contents claims are inherently weak: absence is hard to prove from photos, so they usually end as not_enough_information.
- Authenticity checks (screenshots, edits, AI images) rely on the VLM; flagged rows always go to manual review.
