"""Back-test the early-warning rules on banks that failed (2015-16) and banks that did not.

Uses the same eight tests and zones as the README. Works on ratios already read off
each bank's published statement (data/backtest_cases.csv), so it does not depend on
the column layout of data/bank_quarterly.csv.

Run:  python src/backtest.py
"""
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = ROOT / "data" / "backtest_cases.csv"

# Thresholds as stated in the README
CAPITAL_MIN = 14.5          # total capital / RWA, %
NPL_MULTIPLE = 2.0          # NPL ratio above 2x sector
COVER_MIN = 25.0            # provision cover, %
LIQUIDITY_MIN = 25.0        # %
CBK_BORROW_MAX = 5.0        # % of deposits
DEPOSIT_DROP = -3.0         # % change in the quarter
LIQUIDITY_DROP = -5.0       # points in the quarter
MAX_QUARTER_GAP_DAYS = 100  # change tests only between consecutive quarters
CHANGE_TEST_LIQ_FLOOR = 35.0  # change tests count only when liquidity is below this (as in ews.py)
CAPITAL_BREACH_TOTAL = 10.5   # total capital below this is a breach: Danger whatever else (as in ews.py)


def _test(value, fails):
    """Return 1 if failed, 0 if passed, None if data missing."""
    if value is None or pd.isna(value):
        return None
    return 1 if fails(value) else 0


def score(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["period"] = pd.to_datetime(df["period"])
    df["failed_on"] = pd.to_datetime(df["failed_on"])
    df = df.sort_values(["bank", "period"]).reset_index(drop=True)

    prev = df.groupby("bank").shift(1)
    gap = (df["period"] - prev["period"]).dt.days
    consecutive = gap.le(MAX_QUARTER_GAP_DAYS)

    dep_change = (df["deposits_kes000"] / prev["deposits_kes000"] - 1) * 100
    liq_change = df["liquidity_pct"] - prev["liquidity_pct"]
    dep_change = dep_change.where(consecutive)
    liq_change = liq_change.where(consecutive)

    rows = []
    for i, r in df.iterrows():
        slow = {
            "capital": _test(r["total_capital_rwa_pct"], lambda v: v < CAPITAL_MIN),
            "loss": _test(r["ytd_profit_kes000"], lambda v: v < 0),
            "npl": _test(
                r["npl_ratio_pct"] if pd.notna(r["sector_npl_pct"]) else None,
                lambda v: v > NPL_MULTIPLE * r["sector_npl_pct"],
            ),
            "cover": _test(r["provision_cover_pct"], lambda v: v < COVER_MIN),
        }
        high_liq = pd.notna(r["liquidity_pct"]) and r["liquidity_pct"] >= CHANGE_TEST_LIQ_FLOOR
        fast = {
            "liquidity": _test(r["liquidity_pct"], lambda v: v < LIQUIDITY_MIN),
            "cbk_borrowing": _test(r["cbk_borrowing_pct_deposits"], lambda v: v > CBK_BORROW_MAX),
            "deposit_drop": _test(dep_change[i], lambda v: v < DEPOSIT_DROP and not high_liq),
            "liquidity_drop": _test(liq_change[i], lambda v: v < LIQUIDITY_DROP and not high_liq),
        }
        breach = pd.notna(r["total_capital_rwa_pct"]) and r["total_capital_rwa_pct"] < CAPITAL_BREACH_TOTAL
        s = sum(v for v in slow.values() if v)
        f = sum(v for v in fast.values() if v)
        tested = sum(v is not None for v in list(slow.values()) + list(fast.values()))
        if breach:
            zone = "Danger"
        elif s >= 3 and f >= 2:
            zone = "Danger"
        elif s >= 2:
            zone = "Weak balance sheet"
        elif f >= 1:
            zone = "Watch: funding"
        else:
            zone = "Clear"
        failed_tests = [k for k, v in {**slow, **fast}.items() if v == 1]
        rows.append({
            "slow": s,
            "fast": f,
            "tests_run": tested,
            "tests_missing": 8 - tested,
            "failed_tests": ", ".join(failed_tests) or "-",
            "zone": zone if tested else "Not scorable",
        })
    return pd.concat([df, pd.DataFrame(rows)], axis=1)


def summarise(scored: pd.DataFrame) -> str:
    out = []
    flagged_zones = {"Danger", "Weak balance sheet", "Watch: funding"}

    out.append("FAILED BANKS: did the rules warn before failure?")
    for bank, g in scored[scored["outcome"] == "failed"].groupby("bank"):
        failed_on = g["failed_on"].iloc[0].date()
        last = g.iloc[-1]
        first_flag = g[g["zone"].isin(flagged_zones)]
        if last["zone"] == "Not scorable":
            verdict = "NOT SCORABLE (no published figures)"
        elif last["zone"] in flagged_zones:
            lead = (pd.Timestamp(failed_on) - first_flag["period"].iloc[0]).days // 30
            verdict = f"WARNED: flagged from {first_flag['period'].iloc[0].date()} (~{lead} months ahead)"
        elif first_flag.empty:
            verdict = "MISSED (Clear in every statement)"
        else:
            dates = ", ".join(str(d.date()) for d in first_flag["period"])
            verdict = f"MISSED (brief flag at {dates}, then Clear)"
        out.append(f"  {bank:<24} failed {failed_on}  last statement: {last['zone']:<20} "
                   f"(tests run {last['tests_run']}/8)  -> {verdict}")

    healthy = scored[(scored["outcome"] == "survived") & (scored["zone"] != "Not scorable")]
    flagged = healthy[healthy["zone"].isin(flagged_zones)]
    out.append("")
    out.append("BANKS THAT DID NOT FAIL: false alarms")
    out.append(f"  {len(flagged)} of {len(healthy)} bank-periods flagged "
               f"({len(flagged) / len(healthy):.0%})" if len(healthy) else "  none scored")
    for _, r in flagged.iterrows():
        out.append(f"  {r['bank']:<24} {r['period'].date()}  {r['zone']:<20} ({r['failed_tests']})")
    return "\n".join(out)


def main(path=DEFAULT_CASES):
    cases = pd.read_csv(path)
    scored = score(cases)
    cols = ["bank", "period", "outcome", "zone", "slow", "fast", "tests_run", "failed_tests"]
    with pd.option_context("display.width", 160, "display.max_columns", 20):
        print(scored[cols].to_string(index=False))
    print()
    print(summarise(scored))
    return scored


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CASES)
