"""SACCO bank exposure review.

Turns a SACCO's list of bank balances into a board memo, using the latest
early-warning scores in data/bank_quarterly.csv.

    python src/exposure.py samples/sample_sacco_intake.csv --sacco "Example Sacco" --asat 2026-12-31

Writes an HTML memo to reports/ (open it in a browser and print to PDF).
Intake columns: bank, account_type, amount_kes, maturity_date (optional), rate_pct (optional).
"""
from __future__ import annotations

import argparse
import html
import re
from datetime import date
from pathlib import Path

import pandas as pd

import ews

CONCENTRATION_LIMIT = 25.0   # Tokim guideline: more than 25% of placements in one bank is concentrated

RATING = {  # zone -> (rating, action)
    "Danger: both kinds": ("Move", "Plan an exit: move current-account balances now and do not roll over fixed deposits."),
    "Weak balance sheet": ("Reduce", "Make no new placements; let fixed deposits mature and reduce the balance."),
    "Watch: funding": ("Watch", "Hold, but make no new placements until the next quarterly statement."),
    "Clear": ("Hold", "No action needed."),
}
STATUS_RATING = {
    "receivership": ("Frozen", "In receivership: follow KDIC's instructions to depositors and record the claim."),
    "resolved": ("Transferred", "Business transferred to another bank: confirm where the balance now sits."),
}
ORDER = ["Frozen", "Move", "Reduce", "Watch", "Not rated", "Transferred", "Hold"]

ALIASES = {
    "kcb": "KCB Group", "kenya commercial": "KCB Group", "equity": "Equity Group", "coop": "Co-operative Bank",
    "co op": "Co-operative Bank", "cooperative": "Co-operative Bank", "co-operative": "Co-operative Bank",
    "ncba": "NCBA Group", "absa": "Absa Bank Kenya", "barclays": "Absa Bank Kenya", "stanbic": "Stanbic Bank Kenya",
    "i&m": "I&M Group", "i & m": "I&M Group", "im bank": "I&M Group", "dtb": "Diamond Trust Bank", "diamond trust": "Diamond Trust Bank",
    "standard chartered": "Standard Chartered Kenya", "stanchart": "Standard Chartered Kenya", "family": "Family Bank",
    "hf": "HF Group (HFC)", "hfc": "HF Group (HFC)", "housing finance": "HF Group (HFC)", "abc": "ABC Bank",
    "african banking": "ABC Bank", "credit bank": "Credit Bank", "premier": "Premier Bank", "consolidated": "Consolidated Bank",
    "middle east": "Middle East Bank", "meb": "Middle East Bank", "dib": "DIB Bank", "dubai islamic": "DIB Bank",
    "bank of africa": "Bank of Africa", "boa": "Bank of Africa", "m oriental": "M-Oriental Bank", "m-oriental": "M-Oriental Bank",
    "habib": "Habib Bank AG Zurich", "access": "Access Bank Kenya", "uba": "UBA Kenya", "development bank": "Development Bank of Kenya",
    "guardian": "Guardian Bank",
}


def _norm(name: str) -> str:
    n = re.sub(r"[^a-z& ]", " ", str(name).lower().replace("-", " "))
    n = re.sub(r"\b(bank|limited|ltd|plc|group|kenya|holdings|of)\b", " ", n)
    return re.sub(r"\s+", "", n)


_ALIAS_NORM = sorted(((_norm(k), v) for k, v in ALIASES.items()), key=lambda kv: len(kv[0]), reverse=True)


def match_bank(name: str, known: set[str]) -> str | None:
    if name in known:
        return name
    flat = _norm(name)
    for key, bank in _ALIAS_NORM:
        if key and flat.startswith(key):
            return bank
    return None


def review(intake: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    scored = ews.score(ews.load())
    latest = scored.sort_values("period").groupby("bank").tail(1).set_index("bank")
    notes = ews.notes().set_index("bank")
    known = set(latest.index) | set(notes.index)

    df = intake.copy()
    df["amount_kes"] = pd.to_numeric(df["amount_kes"].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
    df["matched"] = df["bank"].map(lambda b: match_bank(b, known))

    def rate(row):
        m = row["matched"]
        if m in notes.index and notes.at[m, "status"] in STATUS_RATING:
            r, a = STATUS_RATING[notes.at[m, "status"]]
            return pd.Series({"rating": r, "action": a, "reasons": notes.at[m, "note"], "as_of": "", "basis": "status"})
        if m in latest.index:
            L = latest.loc[m]
            r, a = RATING[L["zone"]]
            reasons = L["flags"] or "No warning tests failed"
            if L["data_basis"] != "full statement":
                reasons += f" (rated on {L['data_basis']} data)"
            return pd.Series({"rating": r, "action": a, "reasons": reasons, "as_of": L["period"], "basis": L["data_basis"]})
        extra = notes.at[m, "note"] if m in notes.index else ""
        return pd.Series({"rating": "Not rated", "action": "Ask the bank for its latest quarterly statement so it can be rated.",
                          "reasons": extra or "Not yet in Tokim's bank data", "as_of": "", "basis": "none"})

    df = pd.concat([df, df.apply(rate, axis=1)], axis=1)
    total = df["amount_kes"].sum()
    df["share"] = 100 * df["amount_kes"] / total if total else 0
    df["display_bank"] = df["matched"].fillna(df["bank"])

    by_bank = (df.groupby(["display_bank", "rating"], as_index=False)
                 .agg(amount_kes=("amount_kes", "sum"), accounts=("bank", "size"), reasons=("reasons", "first"),
                      action=("action", "first"), as_of=("as_of", "first")))
    by_bank["share"] = 100 * by_bank["amount_kes"] / total if total else 0
    by_bank["order"] = by_bank["rating"].map(ORDER.index)
    by_bank = by_bank.sort_values(["order", "amount_kes"], ascending=[True, False]).drop(columns="order")
    return df, by_bank


def fmt_kes(x: float) -> str:
    return f"KSh {x / 1e6:,.1f}m"


def findings(df: pd.DataFrame, by_bank: pd.DataFrame) -> list[str]:
    total = df["amount_kes"].sum()
    out = []
    at_risk = by_bank[by_bank["rating"].isin(["Frozen", "Move", "Reduce"])]
    if len(at_risk):
        out.append(f"{fmt_kes(at_risk['amount_kes'].sum())} ({at_risk['amount_kes'].sum() / total:.0%} of placements) sits in "
                   f"{len(at_risk)} bank{'s' if len(at_risk) > 1 else ''} rated Move, Reduce or Frozen: "
                   + ", ".join(at_risk["display_bank"]) + ".")
    else:
        out.append("No placements sit in banks rated Move, Reduce or Frozen.")
    top = by_bank.sort_values("amount_kes", ascending=False).iloc[0]
    if top["share"] > CONCENTRATION_LIMIT:
        out.append(f"{top['display_bank']} holds {top['share']:.0f}% of all placements, above the {CONCENTRATION_LIMIT:.0f}% "
                   "concentration guideline. A problem at one bank would hit a large part of the SACCO's liquidity.")
    small = df[df["matched"].map(lambda m: m is not None)]
    unrated = by_bank[by_bank["rating"] == "Not rated"]
    if len(unrated):
        out.append(f"{len(unrated)} bank{'s' if len(unrated) > 1 else ''} could not be rated ({', '.join(unrated['display_bank'])}), "
                   f"holding {fmt_kes(unrated['amount_kes'].sum())}.")
    fd = df[(df["rating"].isin(["Move", "Reduce"])) & df["maturity_date"].notna() & (df["maturity_date"].astype(str) != "")]
    if len(fd):
        nxt = fd.sort_values("maturity_date").iloc[0]
        out.append(f"The first fixed deposit at a Move/Reduce bank matures on {nxt['maturity_date']} "
                   f"({nxt['display_bank']}, {fmt_kes(nxt['amount_kes'])}). Decide before then whether to roll it over.")
    _ = small
    return out


CSS = """
body{font-family:Georgia,serif;color:#1a2233;max-width:780px;margin:24px auto;padding:0 20px;font-size:13.5px;line-height:1.5}
h1{font-size:22px;margin:0 0 2px;color:#0e1b33}h2{font-size:15px;margin:20px 0 6px;color:#0e1b33;border-bottom:1px solid #ddd7c8;padding-bottom:3px}
.head{border-top:6px solid #0e1b33;padding-top:10px;display:flex;justify-content:space-between;align-items:flex-end}
.brand{font-family:Arial,sans-serif;font-size:11px;letter-spacing:.18em;color:#b8902f}
.meta{font-family:Arial,sans-serif;font-size:12px;color:#5d6678;text-align:right}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:14px 0}
.kpi{border:1px solid #ddd7c8;padding:8px 10px;font-family:Arial,sans-serif}.kpi b{display:block;font-size:17px}.kpi span{font-size:11px;color:#5d6678}
table{width:100%;border-collapse:collapse;font-family:Arial,sans-serif;font-size:11.5px}
th{text-align:left;border-bottom:2px solid #1a2233;padding:5px 4px;font-weight:600}td{border-bottom:1px solid #eee8db;padding:5px 4px;vertical-align:top}
td.n{text-align:right;white-space:nowrap}
.r{font-weight:600;padding:1px 6px;border-radius:2px;white-space:nowrap}
.Hold{background:#e3efe6;color:#3c6e4f}.Watch{background:#f6ecd4;color:#7a5a12}.Reduce{background:#f6e0cf;color:#8a4a1c}
.Move,.Frozen{background:#f6dcd4;color:#a02f1f}.Not{background:#e8ebf2;color:#0e1b33}.Transferred{background:#e8ebf2;color:#0e1b33}
ul{margin:4px 0 0 18px;padding:0}li{margin:3px 0}
.small{font-family:Arial,sans-serif;font-size:10.5px;color:#5d6678}
.conf{font-family:Arial,sans-serif;font-size:10.5px;color:#a02f1f;letter-spacing:.08em}
@media print{body{margin:0}.noprint{display:none}}
"""


def memo_html(sacco: str, asat: str, df: pd.DataFrame, by_bank: pd.DataFrame) -> str:
    e = html.escape
    total = df["amount_kes"].sum()
    share = lambda ratings: by_bank.loc[by_bank["rating"].isin(ratings), "amount_kes"].sum() / total if total else 0  # noqa: E731
    kpis = [(fmt_kes(total), f"placed across {by_bank['display_bank'].nunique()} banks"),
            (f"{share(['Hold']):.0%}", "in banks rated Hold"),
            (f"{share(['Watch', 'Not rated']):.0%}", "in Watch or not rated"),
            (f"{share(['Reduce', 'Move', 'Frozen']):.0%}", "in Reduce, Move or Frozen")]
    rows = "".join(
        f"<tr><td style='white-space:nowrap'>{e(r.display_bank)}</td><td><span class='r {e(r.rating.split()[0])}'>{e(r.rating)}</span></td>"
        f"<td class='n'>{fmt_kes(r.amount_kes)}</td><td class='n'>{r.share:.1f}%</td><td class='n'>{e(str(r.as_of) or '—')}</td>"
        f"<td>{e(r.reasons)}</td></tr>" for r in by_bank.itertuples())
    acct_rows = "".join(
        f"<tr><td>{e(str(r.display_bank))}</td><td>{e(str(r.account_type))}</td><td class='n'>{fmt_kes(r.amount_kes)}</td>"
        f"<td>{e(str(r.maturity_date) if pd.notna(r.maturity_date) else '—')}</td><td><span class='r {e(r.rating.split()[0])}'>{e(r.rating)}</span></td></tr>"
        for r in df.sort_values(["rating", "amount_kes"], key=lambda s: s.map(ORDER.index) if s.name == "rating" else -s).itertuples())
    actions = by_bank[by_bank["rating"] != "Hold"].drop_duplicates("display_bank")
    conc = by_bank.groupby("display_bank")["share"].sum()
    conc_html = "".join(f"<li><b>{e(b)}</b> (concentration): holds {v:.0f}% of placements. Spread new placements across other "
                        f"Hold-rated banks until no single bank is above {CONCENTRATION_LIMIT:.0f}%.</li>"
                        for b, v in conc.items() if v > CONCENTRATION_LIMIT)
    act_html = conc_html + "".join(f"<li><b>{e(a.display_bank)}</b> ({e(a.rating)}): {e(a.action)}</li>" for a in actions.itertuples()) \
        or "<li>No changes recommended. Review again when the next quarterly statements are published.</li>"
    find_html = "".join(f"<li>{e(f)}</li>" for f in findings(df, by_bank))
    tests = "; ".join(list(ews.SLOW_TESTS.values()) + list(ews.FAST_TESTS.values()))
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Bank exposure review — {e(sacco)}</title><style>{CSS}</style></head><body>
<div class="head"><div><div class="brand">TOKIM ANALYTICS</div><h1>Bank exposure review</h1><div>{e(sacco)} · for the Board</div></div>
<div class="meta">Placements as at {e(asat)}<br>Prepared {date.today():%d %b %Y}<br><span class="conf">CONFIDENTIAL</span></div></div>
<div class="kpis">{''.join(f"<div class='kpi'><b>{e(v)}</b><span>{e(l)}</span></div>" for v, l in kpis)}</div>
<h2>Key findings</h2><ul>{find_html}</ul>
<h2>Ratings by bank</h2>
<table><tr><th>Bank</th><th>Rating</th><th style="text-align:right">Amount</th><th style="text-align:right">Share</th><th>Data as of</th><th>Why</th></tr>{rows}</table>
<h2>Recommended actions</h2><ul>{act_html}</ul>
<h2>Accounts reviewed</h2>
<table><tr><th>Bank</th><th>Type</th><th style="text-align:right">Amount</th><th>Matures</th><th>Rating</th></tr>{acct_rows}</table>
<h2>Method and limits</h2>
<p class="small">Ratings come from each bank's published CBK-format quarterly statements (bank only) or, for large listed banks, published
analyst summaries. Each bank is tested on slow signals that build over years and fast signals that move in the last one or two quarters:
{e(tests)}. Hold = no tests failed; Watch = a funding signal only; Reduce = a weak balance sheet; Move = both kinds failing, the pattern ABC
Bank showed before its receivership on 14 December 2026. Where only ratios are available, a bank is rated on those, which can make it look
safer than a full statement would. The {CONCENTRATION_LIMIT:.0f}% concentration level is a Tokim guideline, not a SASRA limit. Deposit
insurance covers only a capped amount per depositor. This review is an indicative assessment from public data. It is not a credit rating
or investment advice; read it alongside the SACCO's investment policy and SASRA requirements.</p>
<p class="small">Tokim Analytics · tokim.co.ke · info@tokim.co.ke</p>
</body></html>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("intake")
    ap.add_argument("--sacco", default="SACCO")
    ap.add_argument("--asat", default=f"{date.today():%Y-%m-%d}")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    intake = pd.read_csv(a.intake)
    df, by_bank = review(intake)
    out = Path(a.out) if a.out else ews.ROOT / "reports" / (re.sub(r"[^A-Za-z0-9]+", "_", a.sacco).strip("_") + "_bank_exposure.html")
    out.parent.mkdir(exist_ok=True)
    out.write_text(memo_html(a.sacco, a.asat, df, by_bank), encoding="utf-8")
    print(by_bank[["display_bank", "rating", "amount_kes", "share"]].to_string(index=False))
    print("Memo written to", out)


if __name__ == "__main__":
    main()
