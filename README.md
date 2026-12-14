# Bank early-warning monitor (private)

Scores Kenyan banks on slow and fast warning signals from their published CBK-format quarterly statements, using the pattern ABC Bank showed before its receivership on 14 December 2026.

**Keep this repository private.** It names live banks. Run the dashboard locally. Do not deploy it to public Streamlit Cloud or share screenshots outside client work.

## Run it

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app/app.py
```

Command-line summary: `python src/ews.py`

## How it scores

Each test a bank fails scores 1 point. Missing data scores 0 (shown as `tests_missing`).

| Slow signals (build over years) | Fast signals (last one or two quarters) |
|---|---|
| Total capital below 14.5% of risk-weighted assets | Liquidity below 25% |
| Loss for the year to date | CBK borrowing above 5% of deposits |
| NPL ratio above 2x the sector (28%) | Deposits down more than 3% in the quarter |
| Provisions cover under 25% of bad loans | Liquidity down more than 5 points in the quarter |

Zones: **Danger** (slow 3+ and fast 2+), **Weak balance sheet** (slow 2+), **Watch: funding** (fast 1+), **Clear**.

ABC Bank failed the capital test from December 2024, about two years before receivership. Its liquidity collapsed only in its last two quarters.

## Updating each quarter

1. Download each bank's new quarterly statement (published about two months after quarter end).
2. Add one row per bank to `data/bank_quarterly.csv`, bank-only columns, KSh '000 as printed. Leave a cell empty if the figure isn't published.
3. Update `data/watchlist_notes.csv` for receiverships, mergers or capital injections.
4. Update `SECTOR_NPL` in `src/ews.py` when CBK publishes a new sector NPL ratio.
5. Commit: `git add data && git commit -m "Q4 2026 statements" && git push`

## Data notes

- NPL ratio is estimated: gross loans = net loans + specific provisions + interest in suspense.
- Most figures are as at June 2026 (DIB to September 2026). ABC's June and September 2026 rows are partly from press reports; see the `source` column.
- Not yet scored: UBA Kenya (press figures only), Development Bank of Kenya and Guardian Bank (statements not readable or not found). Access Bank's business was transferred to National Bank of Kenya in September 2026.

## Files

```
data/bank_quarterly.csv     one row per bank per quarter
data/watchlist_notes.csv    status notes (receivership, resolved, backstop, no data)
src/ews.py                  ratios, tests, scoring
app/app.py                  Streamlit dashboard
```
