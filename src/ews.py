"""Bank early-warning scoring from CBK-format quarterly statements.

Slow signals build over years (capital, losses, asset quality).
Fast signals move in the last one or two quarters (liquidity, CBK funding, deposits).
Each test scores 1 point; missing data scores 0 and is reported as missing.
A "Clear" bank with many tests missing is labelled "Clear (limited data)" in zone_label,
so a reader doesn't take a partly tested bank as fully clear.

Two overrides on top of the scores:
- Capital breach: core capital below the legal minimum for that date, or total capital more
  than 4 points under 14.5% of risk-weighted assets, puts a bank in Danger whatever it scores.
  zone stays "Danger: both kinds" (so the dashboard and memo treat it as Danger) and
  zone_label says "Danger: capital breach".
- Liquidity floor: the two quarter-on-quarter tests (deposits falling, liquidity falling) only
  count when liquidity is below 35%. A bank with liquidity well above the floor that drops a
  few points is not a funding warning.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "bank_quarterly.csv"
NOTES = ROOT / "data" / "watchlist_notes.csv"

# CBK prudential minimums (Banking Act / Prudential Guidelines)
CBK_MIN = {"total_to_trwa": 14.5, "core_to_trwa": 10.5, "core_to_deposits": 8.0, "liquidity_ratio": 20.0}

# Thresholds used for the tests
SECTOR_NPL = 14.0            # sector NPL ratio, %, roughly 13.9% at Sep 2026
NPL_MULTIPLE = 2.0           # flag NPL ratio above 2x sector
PROVISION_COVER_MIN = 25.0   # % of gross NPLs covered by specific provisions
LIQ_NEAR_FLOOR = 25.0        # % liquidity, near the 20% minimum
CBK_FUNDING_MAX = 5.0        # % of deposits owed to CBK
DEPOSIT_DROP = -3.0          # % change in deposits, quarter on quarter
LIQ_DROP = -5.0              # percentage-point fall in liquidity, quarter on quarter
LIMITED_DATA_MISSING = 4     # "Clear" with this many tests missing (of 8) is "Clear (limited data)"
CHANGE_TEST_LIQ_FLOOR = 35.0 # deposit-flight and liquidity-falling tests count only below this liquidity %
CAPITAL_BREACH_GAP = 4.0     # total capital this many points under 14.5% is a breach (i.e. below 10.5%)

# Minimum core capital in KSh '000, by quarter end (Business Laws (Amendment) Act 2024 schedule).
# Periods are "YYYY-MM" strings; each entry applies from that quarter end onward.
MIN_CORE_SCHEDULE = [
    ("0000-00", 1_000_000),
    ("2025-12", 3_000_000),
    ("2026-12", 5_000_000),
    ("2027-12", 6_000_000),
    ("2028-12", 8_000_000),
    ("2029-12", 10_000_000),
]


def min_core_capital(period: str) -> float:
    """Legal minimum core capital (KSh '000) in force at a quarter end."""
    out = MIN_CORE_SCHEDULE[0][1]
    for start, amount in MIN_CORE_SCHEDULE:
        if str(period)[:7] >= start:
            out = amount
    return out

SLOW_TESTS = {
    "capital_breach": "Total capital below 14.5% of risk-weighted assets",
    "loss_ytd": "Loss for the year to date",
    "npl_high": f"NPL ratio above {NPL_MULTIPLE:g}x the sector ({SECTOR_NPL * NPL_MULTIPLE:g}%)",
    "provisions_thin": f"Provisions cover under {PROVISION_COVER_MIN:g}% of bad loans",
}
FAST_TESTS = {
    "liquidity_low": f"Liquidity below {LIQ_NEAR_FLOOR:g}%",
    "cbk_funding": f"CBK borrowing above {CBK_FUNDING_MAX:g}% of deposits",
    "deposit_flight": f"Deposits down more than {abs(DEPOSIT_DROP):g}% in the quarter",
    "liquidity_falling": f"Liquidity down more than {abs(LIQ_DROP):g} points in the quarter",
}


def load(path: Path = DATA) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["period"] = df["period"].astype(str)
    if "tier" not in df:
        df["tier"] = "small/mid"
    df["tier"] = df["tier"].fillna("small/mid")
    return df.sort_values(["bank", "period"]).reset_index(drop=True)


def notes(path: Path = NOTES) -> pd.DataFrame:
    return pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["bank", "status", "note"])


def add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    gross_loans = d["net_loans"] + d["npl_provision"] + d["interest_in_suspense"]
    d["gross_loans_est"] = gross_loans
    d["npl_ratio"] = 100 * d["gross_npl"] / gross_loans
    d["provision_cover"] = 100 * d["npl_provision"] / d["gross_npl"]
    # Where a statement isn't loaded, fall back to ratios reported by the bank or an analyst report
    for col, rep in (("npl_ratio", "npl_ratio_reported"), ("provision_cover", "npl_coverage_reported")):
        if rep in d:
            d[col] = d[col].fillna(pd.to_numeric(d[rep], errors="coerce"))
    net_npl = (d["gross_npl"] - d["interest_in_suspense"] - d["npl_provision"]).clip(lower=1)
    d["collateral_to_net_npl"] = 100 * d["collateral_value"] / net_npl
    d["cbk_funding_pct"] = 100 * d["due_cbk"] / d["deposits"]
    g = d.groupby("bank", group_keys=False)
    d["deposit_change_qoq"] = 100 * g["deposits"].pct_change(fill_method=None)
    d["liquidity_change_qoq"] = g["liquidity_ratio"].diff()
    d["core_gap_to_5bn_m"] = (5_000_000 - d["core_capital"]) / 1000
    return d


def _flag(series: pd.Series, cond) -> pd.Series:
    out = cond(series)
    return out.where(series.notna(), other=pd.NA)


def score(df: pd.DataFrame) -> pd.DataFrame:
    d = add_ratios(df)
    f = pd.DataFrame(index=d.index)
    f["capital_breach"] = _flag(d["total_to_trwa"], lambda s: s < CBK_MIN["total_to_trwa"])
    f["loss_ytd"] = _flag(d["pat_ytd"], lambda s: s < 0)
    f["npl_high"] = _flag(d["npl_ratio"], lambda s: s > SECTOR_NPL * NPL_MULTIPLE)
    f["provisions_thin"] = _flag(d["provision_cover"], lambda s: s < PROVISION_COVER_MIN)
    f["liquidity_low"] = _flag(d["liquidity_ratio"], lambda s: s < LIQ_NEAR_FLOOR)
    f["cbk_funding"] = _flag(d["cbk_funding_pct"], lambda s: s > CBK_FUNDING_MAX)
    f["deposit_flight"] = _flag(d["deposit_change_qoq"], lambda s: s < DEPOSIT_DROP)
    f["liquidity_falling"] = _flag(d["liquidity_change_qoq"], lambda s: s < LIQ_DROP)
    # Liquidity floor: a change only counts as a warning when liquidity is below the floor
    # (if liquidity itself isn't published, the change test stands as computed)
    high_liq = d["liquidity_ratio"] >= CHANGE_TEST_LIQ_FLOOR
    for col in ("deposit_flight", "liquidity_falling"):
        f[col] = f[col].mask(high_liq & f[col].notna(), False)
    d = pd.concat([d, f], axis=1)
    d["min_core_capital"] = d["period"].map(min_core_capital)
    d["capital_breach_legal"] = (
        (d["core_capital"] < d["min_core_capital"])
        | (d["total_to_trwa"] < CBK_MIN["total_to_trwa"] - CAPITAL_BREACH_GAP)
    ).fillna(False)
    slow, fast = list(SLOW_TESTS), list(FAST_TESTS)
    d["slow_score"] = f[slow].fillna(False).astype(bool).sum(axis=1)
    d["fast_score"] = f[fast].fillna(False).astype(bool).sum(axis=1)
    d["tests_missing"] = f.isna().sum(axis=1)
    d["flags"] = f.apply(lambda r: "; ".join({**SLOW_TESTS, **FAST_TESTS}[k] for k, v in r.items() if v is True), axis=1)
    d["zone"] = d.apply(_zone, axis=1)
    d.loc[d["capital_breach_legal"], "flags"] = d.loc[d["capital_breach_legal"]].apply(
        lambda r: "; ".join(x for x in [
            f"Capital breach: core capital KSh {r['core_capital'] / 1e6:,.2f}bn vs legal minimum KSh {r['min_core_capital'] / 1e6:,.0f}bn"
            if pd.notna(r["core_capital"]) and r["core_capital"] < r["min_core_capital"] else "",
            f"Capital breach: total capital {r['total_to_trwa']:.1f}% of RWA"
            if pd.notna(r["total_to_trwa"]) and r["total_to_trwa"] < CBK_MIN["total_to_trwa"] - CAPITAL_BREACH_GAP else "",
            r["flags"],
        ] if x), axis=1)
    d["zone_label"] = d.apply(_zone_label, axis=1)
    d["data_basis"] = d["tests_missing"].map(lambda m: "full statement" if m <= 1 else ("partial" if m <= 4 else "ratios only"))
    return d


def _zone(r) -> str:
    if r.get("capital_breach_legal", False):
        return "Danger: both kinds"
    if r["slow_score"] >= 3 and r["fast_score"] >= 2:
        return "Danger: both kinds"
    if r["slow_score"] >= 2:
        return "Weak balance sheet"
    if r["fast_score"] >= 1:
        return "Watch: funding"
    return "Clear"


def _zone_label(r) -> str:
    """Zone for display: names a capital breach, and flags a Clear result that rests on too few tests."""
    if r.get("capital_breach_legal", False):
        return "Danger: capital breach"
    if r["zone"] == "Clear" and r["tests_missing"] >= LIMITED_DATA_MISSING:
        return "Clear (limited data)"
    return r["zone"]


def latest(scored: pd.DataFrame, exclude_status=("receivership", "resolved")) -> pd.DataFrame:
    """Most recent quarter per live bank (banks already failed or resolved are left out)."""
    n = notes()
    gone = set(n.loc[n["status"].isin(exclude_status), "bank"])
    live = scored[~scored["bank"].isin(gone)]
    return live.sort_values("period").groupby("bank").tail(1).sort_values(
        ["slow_score", "fast_score", "tests_missing"], ascending=[False, False, True]
    )


def first_fired(scored: pd.DataFrame) -> pd.DataFrame:
    tests = {**SLOW_TESTS, **FAST_TESTS}
    rows = []
    for bank, g in scored.sort_values("period").groupby("bank"):
        row = {"bank": bank, "window": f"{g['period'].iloc[0]} to {g['period'].iloc[-1]}"}
        for k, label in tests.items():
            hit = g.loc[g[k] == True, "period"]  # noqa: E712
            row[label] = hit.iloc[0] if len(hit) else ""
        rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    s = score(load())
    cols = ["bank", "period", "slow_score", "fast_score", "zone_label", "tests_missing", "flags"]
    print(latest(s)[cols].to_string(index=False))
