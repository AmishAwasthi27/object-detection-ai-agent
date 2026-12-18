# HackerRank Orchestrate June 2026: Multi-Modal Evidence Review

A Gemini-powered system that checks whether photos support a damage/condition claim, for any object type and any
CSV layout: columns are auto-detected and new object types are learned automatically. It also uses the customer
chat, user history and minimum-evidence rules. Images are the source of truth. User history and any text inside images or the
chat only add risk flags.

Full documentation (setup, architecture, configuration, results): **[code/README.md](code/README.md)**

```bash
python -m pip install -r requirements.txt
cp .env.example .env              # set GEMINI_API_KEY
python code/evaluation/main.py    # evaluate on dataset/sample_claims.csv -> evaluation/
python code/main.py               # predict dataset/claims.csv -> output.csv
```

Sample-set results (20 rows): claim_status 0.80, issue_type 0.70, severity 0.60, evidence_standard_met 1.00,
object_part 0.90, risk-flag F1 0.81. The operational and cost analysis is in `evaluation/evaluation_report.md`.
