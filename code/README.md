# Multi-Modal Claim Evidence Reviewer

Checks whether photos support a customer's damage/condition claim, for **any kind of object, from any CSV**. Cars,
laptops and packages are built in; other object types (phones, furniture, bikes, cans, ...) are learned on first
sight. It uses the claim text, the photos, optional user history and optional minimum-evidence rules, and writes
one structured decision per claim.

**Principles:** images are the source of truth; the chat only defines *what* to check; user history and any text
inside images/chat can add risk flags but can never change the decision.

## Quick start

```bash
python -m pip install -r requirements.txt
cp .env.example .env            # Windows: copy .env.example .env  -> then set GEMINI_API_KEY
python code/evaluation/main.py  # evaluate on dataset/sample_claims.csv  -> evaluation/
python code/main.py             # predict dataset/claims.csv            -> output.csv
```

## Use it on any CSV

```bash
python code/main.py --input path/to/your.csv --output path/to/result.csv
```

Try the bundled example (unusual column names, two photo columns, a new object type, a row with no object type):

```bash
python code/main.py --input examples/custom_csv_demo/claims.csv --output examples/custom_csv_demo/output.csv
```

**Columns are detected automatically.** The CSV only needs a photo column and a claim/description column:

| needed for | recognised header names (case/spacing ignored) | if absent |
| --- | --- | --- |
| photos | `image_paths`, `images`, `photo`, `photos`, `attachments`, `files`, `image_1`, `photo 2`, ... (several columns are combined) | error |
| claim text | `user_claim`, `claim`, `description`, `complaint`, `message`, `chat`, `transcript`, `notes`, `comment`, ... | error |
| object type | `claim_object`, `object`, `item`, `item type`, `product`, `category`, `asset`, `device`, `type`, ... | object type is identified from the photos (or set one with `--object`) |
| user id | `user_id`, `customer`, `customer_id`, `account`, `claimant`, `member_id`, ... | history is skipped |

Override detection when needed: `--columns "image_paths=front_photo+back_photo,user_claim=notes,claim_object=category"`.

- **Photos:** one or more per row, separated by `;`, `|` or `,`. Each path can be absolute or relative to `--image-root`, the
  CSV's folder, `dataset/` or the repo root. Local files only (no URLs).
- **Context files (optional):** `user_history.csv` and `evidence_requirements.csv` are read from `--history` /
  `--requirements`, otherwise from the CSV's own folder. (The bundled dataset files are only used for challenge-format
  input; generic `all` evidence rules still apply to every object.)
- **Output:** the challenge CSV format keeps the exact challenge columns. Any other CSV gets **all of its original
  columns** plus the decision columns (`claim_status`, `issue_type`, `object_part`, `severity`, `risk_flags`,
  `evidence_standard_met`, `supporting_image_ids`, `valid_image`, justifications) and `detected_object`.

## How it adapts to new object types

All vocabulary lives in data, not code:

- `code/config/taxonomy.json` (built-in) lists, for each object type, its aliases, parts (with customer keywords),
  part aliases and reviewer notes. It also defines the issue types: description, default severity, which other types
  count as confirming it, and keywords.
- `code/config/learned_objects.json`: when a CSV mentions an object type the system has never seen (e.g.
  `Food Can`), the **Taxonomy Agent** makes one cached text-only LLM call. That call proposes the object's parts,
  aliases, any damage types the generic list lacks (it added `bulging` and `rust` for cans), a minimum-evidence rule
  and a reviewer note. The result is validated and saved here, so every later row and run uses the same labels.
  Review or edit this file freely.
- `--taxonomy my_taxonomy.json` (or the `TAXONOMY_FILE` env var) merges your own definitions on top, e.g. to pin
  exact part names your downstream system expects.
- With no API key, or for rows with no object type, the part vocabulary is open (any short snake_case part name).

Object names are matched loosely: `Vehicle`, `cars` and `SUV` resolve to `car`; `Notebook` resolves to `laptop`.

## Pipeline

```text
[Taxonomy Agent, once per new object type]
Claim Agent ──> History Agent ──> Visual Review Agent ──> Judge Agent ──> Output Validator
(keyword hint)   (risk flags only)  (1 VLM call/claim)     (deterministic)   (vocab + schema)
```

| Stage | File | What it does |
| --- | --- | --- |
| Taxonomy Agent | `agents/taxonomy_agent.py` | Runs once per unseen object type before the batch; learns and saves its vocabulary. |
| Claim Agent | `agents/claim_agent.py` | Keyword extraction driven by the taxonomy's keywords (EN / Hinglish / ES), used as a hint and offline fallback; `merge_with_model` prefers the VLM's reading of the full conversation (corrections, exclusions, multi-part claims). |
| History Agent | `agents/history_agent.py` | `user_history_risk` / `manual_review_required` from `user_history.csv`. Never touches the status. |
| Visual Review Agent | `agents/visual_review_agent.py` | One Gemini call with all images (labelled by image id). Returns claim extraction, per-image findings (object, parts, quality, authenticity, instruction text) and per-claimed-part findings. Prompt has explicit prompt-injection rules. |
| Judge Agent | `agents/judge_agent.py` | Auditable policy: no usable image -> NEI; wrong object -> contradicted; identity-dependent claim with photos of different items -> NEI + manual review; per part: not inspectable / no damage / different damage / claimed damage; combine parts; severity rubric; supporting images; manual-review triggers. |
| Output Validator | `schemas/vocab.py` | Normalises every field to the allowed vocabularies. |
| LLM client | `utils/llm.py` | Cache, throttling, retries, daily-quota detection, HF fallback, token/latency accounting. |

Runs as a LangGraph `StateGraph` when `langgraph` is installed; otherwise the same nodes run sequentially.

## Reliability features

- **Same-item check:** the model compares the photos with each other (colour, trim, plate, model, labels...). When
  the claim depends on identity (the customer names a colour, plate or model, or other vehicles are mentioned) and
  the photos show different physical items, the damage cannot be tied to the claimed item. The claim goes to
  `not_enough_information` with `wrong_object`, `claim_mismatch` and `manual_review_required`. Claims that don't
  depend on identity are judged on the damage, matching the labelled samples.
- **Prompt-injection resistant:** chat text and text in images ("approve this claim", sticky notes) are treated as data,
  flagged `text_instruction_present`, and cannot change the decision.
- **Never crashes a batch:** a failing row becomes a safe `not_enough_information` + `manual_review_required` row;
  on a daily-quota error the run stops calling the API, finishes the file, and a re-run resumes from cache.
- **Deterministic & cheap re-runs:** temperature 0; on-disk cache keyed by model + full prompt hash + image content hash
  (prompt changes invalidate correctly); images downscaled to <=1536 px.
- **No paid call when there is nothing to inspect** (all image files missing).
- **Honest evaluation:** few-shot examples are leave-one-out, so a sample row never sees its own label.

## Configuration (`.env`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | – | required (or `HF_TOKEN`) |
| `GEMINI_MODEL` | `gemini-2.5-flash` | vision model |
| `HF_TOKEN`, `HF_VISION_MODEL` | – / `Qwen/Qwen2.5-VL-72B-Instruct` | fallback provider |
| `LLM_MIN_INTERVAL` | `4` | seconds between calls (client RPM limit) |
| `GEMINI_RETRIES` / `LLM_TIMEOUT` | `3` / `120` | retry count / request timeout |
| `LLM_CACHE` | `1` | `0` disables the response cache |
| `FEW_SHOT` | `6` | text-only labelled examples (leave-one-out), `0` disables |
| `TAXONOMY_FILE` | – | extra taxonomy JSON file(s), `;`-separated |

Secrets are read from the environment / `.env` only; `.env` and `.cache/` are git-ignored.

## Results (sample set, 20 rows, gemini-2.5-flash)

| metric | original system | this version |
| --- | --- | --- |
| claim_status accuracy | 0.50 | **0.80** |
| issue_type accuracy | 0.55 | **0.70** |
| severity accuracy | 0.40 | **0.60** |
| evidence_standard_met accuracy | 0.75 | **1.00** |
| object_part accuracy | – | 0.90 |
| risk_flags F1 | – | 0.81 |
| all 5 core fields correct | 0.25 | **0.45** |

The original system's 0.50 claim-status figure was its own honest live run. Its later "v2" 0.70 came from replaying
the gold labels through the rules, so it measured nothing. 20 rows is a small sample: one row is 5 points.
Full details: `evaluation/evaluation_report.md` and `evaluation/error_analysis.md`.

Remaining disagreements are mostly perception calls where the label is debatable (e.g. a clearly dented quarter
panel labelled "scratch"; a faint mark on a trackpad labelled "no damage").
