# Bank early-warning monitor (private)

Scores Kenyan banks on slow and fast warning signals from their published CBK-format quarterly statements, using the pattern ABC Bank showed before its receivership on 14 December 2026.

**Keep this repository private.** It names live banks. Run the dashboard locally. Do not deploy it to public Streamlit Cloud or share screenshots outside client work.

## Run it

Needs Python 3.11.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app/app.py
```

Command-line summary: `python src/ews.py`
Back-test: `python src/backtest.py`

## How it scores

Each test a bank fails scores 1 point. Missing data scores 0 (shown as `tests_missing`).

| Slow signals (build over years) | Fast signals (last one or two quarters) |
|---|---|
| Total capital below 14.5% of risk-weighted assets | Liquidity below 25% |
| Loss for the year to date | CBK borrowing above 5% of deposits |
| NPL ratio above 2x the sector (28%) | Deposits down more than 3% in the quarter |
| Provisions cover under 25% of bad loans | Liquidity down more than 5 points in the quarter |

Zones: **Danger** (slow 3+ and fast 2+), **Weak balance sheet** (slow 2+), **Watch: funding** (fast 1+), **Clear**.

Two overrides:

- **Capital breach → Danger**, whatever the scores: core capital below the legal minimum for that date (KSh 3bn from December 2025, 5bn from December 2026, then 6bn, 8bn and 10bn), or total capital below 10.5% of risk-weighted assets (4 points under the 14.5% minimum). Shown as "Danger: capital breach".
- **Liquidity floor:** the two quarter-on-quarter tests (deposits down 3%+, liquidity down 5+ points) only count when liquidity is below 35%. A bank at 70% liquidity that drops to 62% is not a funding warning.
- A Clear result with 4 or more of the 8 tests missing is shown as "Clear (limited data)".

ABC Bank failed the capital test from December 2024, about two years before receivership. Its liquidity collapsed only in its last two quarters.

## Back-test: 2015-16 failures

`src/backtest.py` applies the same eight tests to `data/backtest_cases.csv`: the three banks that failed in 2015-16 and nine statements from banks that did not fail. Every row has a `source`.

| Bank | Failed | Last statement before failure | Result |
|---|---|---|---|
| Dubai Bank | 14 Aug 2015 | No published statement found | Not scorable |
| Imperial Bank | 13 Oct 2015 | June 2015: capital 16.2%, liquidity 40.7% | **Missed.** Clear in every statement |
| Chase Bank | 7 Apr 2016 | December 2015: loss of Sh793m | **Missed.** Only 1 of 8 tests had data; failed the loss test but one slow signal does not reach a zone |

Banks that did not fail: 2 of 9 bank-periods flagged (ABC Bank and Credit Bank, December 2015, both Watch: funding on liquidity below 25%).

**What this means**

- The rules catch a bank that weakens slowly in its published numbers (ABC, 2024-26). They do not catch fraud. Imperial's and Chase's statements looked sound because the problem was hidden: CBK said Imperial's irregular loans and under-provisioning overstated its capital, and Chase restated its 2015 accounts with Sh8bn of previously undisclosed insider loans.
- Chase and Dubai failed within days to weeks of the trouble becoming visible. Quarterly statements are too slow for that kind of run.
- So every memo must say: based only on published statements; not a prediction that any bank will or will not fail; does not detect fraud or misreporting.

**Next additions to test**

- Governance signals from the statement itself: restated or qualified accounts, late publication, insider loans as a share of core capital, large exposures.
- Fill the missing cells (gross loans, provisions, deposits) from the original PDFs, then re-run.
- Score all banks at June 2015 and December 2015 to get a proper false-alarm rate.

## SACCO bank exposure review

Turns a SACCO's list of bank balances into a two-page board memo.

1. Ask the SACCO to fill in `templates/exposure_intake_template.csv`: one row per account (`bank, account_type, amount_kes, maturity_date, rate_pct`). Bank names can be written the usual way (KCB, Co-op, DTB, Stanchart).
2. Either use the **Exposure review** tab in the dashboard (upload, then download the memo), or run:

```powershell
python src/exposure.py samples/sample_sacco_intake.csv --sacco "Example Sacco" --asat 2026-12-31
```

3. Open the memo from `reports/` in a browser and print to PDF.

Ratings: **Hold** (no tests failed), **Watch** (funding signal only), **Reduce** (weak balance sheet), **Move** (both kinds failing, ABC's pattern), **Frozen** (receivership), **Not rated** (bank not yet in the data). Large listed banks are rated on published ratios only (NPL ratio, coverage, profit) until their full statements are added.

`reports/` is ignored by git, so client memos never reach GitHub.

## Updating each quarter

1. Download each bank's new quarterly statement (published about two months after quarter end).
2. Add one row per bank to `data/bank_quarterly.csv`, bank-only columns, KSh '000 as printed. Leave a cell empty if the figure isn't published.
3. Update `data/watchlist_notes.csv` for receiverships, mergers or capital injections.
4. Update `SECTOR_NPL` in `src/ews.py` when CBK publishes a new sector NPL ratio.
5. Commit: `git add data && git commit -m "Q4 2026 statements" && git push`

## Data notes

- NPL ratio is estimated: gross loans = net loans + specific provisions + interest in suspense.
- **Latest data: September 2026** for 15 banks, from each bank's CBK-format statement (bank-only columns; the June 2026 column of the same statement fills the June row): KCB, Equity, Co-op, NCBA, Absa, Stanbic, Standard Chartered, I&M, DTB, Family, HF, Credit, M-Oriental, Middle East, Consolidated. DIB was already at September 2026. DTB's statement was a scanned image read by eye; its NPL lines and capital ratios were checked against the printed totals.
- **Not yet updated, still June 2026:** Premier Bank, Bank of Africa and Habib Bank AG Zurich. Their September 2026 statements could not be downloaded (Premier's is listed on premierbank.ke/downloads; Bank of Africa's site showed only Q2 2026; Habib's lists "Financial Report Q3 2026" on habibbank.com/ke). Treat their ratings as three months old and update them before naming them in a memo.
- ABC's June and September 2026 rows are partly from press reports; see the `source` column.
- Not yet scored: UBA Kenya (press figures only), Development Bank of Kenya and Guardian Bank (statements not readable or not found). Access Bank's business was transferred to National Bank of Kenya in September 2026.
- Back-test figures for Imperial Bank come from a text transcription of its June 2015 statement, and ABC's 2014-15 column order is assumed. Check both against the original PDFs.

## Files

```
data/bank_quarterly.csv     one row per bank per quarter
data/watchlist_notes.csv    status notes (receivership, resolved, backstop, no data)
data/backtest_cases.csv     2015-16 failed and surviving banks, with sources
src/ews.py                  ratios, tests, scoring
src/backtest.py             back-test of the rules
src/merge_update.py         merges a file of new quarterly rows into bank_quarterly.csv
app/app.py                  Streamlit dashboard (incl. exposure review tab)
src/exposure.py             SACCO bank exposure memo
templates/                  intake template for SACCOs
samples/                    fictional sample intake
```
