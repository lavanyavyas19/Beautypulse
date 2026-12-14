# Writing and labelling the frozen test set (about 2 hours)

Save as `eval/test_set.csv` (copy the header from `test_set_TEMPLATE.csv`). Target: **30 rows** = 20 Hinglish + 10 English.
Rules that keep the evaluation honest:

1. Write every review yourself, in your own words. Do not copy from `data/synthetic/`, from any real review site, or from an AI.
2. Write and label all 30 **before** you run the model on them. Never edit a label after seeing a prediction.
3. Include at least **8 safety positives** (burning, itching, rash, swelling, redness, stinging) and **6 hard negatives**
   (e.g. "jalan bilkul nahi hui", "no irritation at all", "lipstick ka laal shade").
4. Cover all issue types at least once; add a few positive-only reviews with an unmet need ("wish it had...").
5. Do not mention any real brand or product. No real personal details.

Columns: `id`, `text`, `language` (hinglish|en), `issue_type`, `severity` (0-3), `safety_flag` (1 or 0),
`aspects` (semicolon list of `aspect:sentiment`).

- issue_type: skin_reaction, ineffective, texture_feel, fragrance, packaging_damage, delivery_service,
  authenticity_expiry, shade_mismatch, price_value, other, none
- aspects: efficacy, texture, fragrance, packaging, price_value, delivery_service, skin_reaction, shade_match, authenticity
- sentiment: positive, negative, neutral, mixed
- severity: 0 none, 1 minor, 2 clear dissatisfaction, 3 serious (reaction, fake/expired, leaking/damaged)

Then validate: `.venv/bin/python scripts/check_gold.py`
