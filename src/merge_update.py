"""Merge a file of new or corrected rows into data/bank_quarterly.csv.

Rows are matched on (bank, period). A matching row is updated with the new
non-empty values (anything else in it is kept); a new (bank, period) is appended.
Columns in the update that the main file doesn't have are added at the end.
A backup of the old file is written next to it first.

Run:  python src/merge_update.py data/bank_quarterly_sep2026_update.csv
"""
from pathlib import Path
import shutil
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "data" / "bank_quarterly.csv"


def merge(update_path: Path, main_path: Path = MAIN) -> pd.DataFrame:
    main = pd.read_csv(main_path, dtype={"period": str})
    upd = pd.read_csv(update_path, dtype={"period": str})

    new_cols = [c for c in upd.columns if c not in main.columns]
    for c in new_cols:
        main[c] = pd.NA

    key = ["bank", "period"]
    main_idx = {tuple(r): i for i, r in main[key].iterrows()}
    updated, added = [], []
    for _, r in upd.iterrows():
        k = (r["bank"], r["period"])
        if k in main_idx:
            i = main_idx[k]
            for c in upd.columns:
                if c not in key and pd.notna(r[c]):
                    main.at[i, c] = r[c]
            updated.append(k)
        else:
            row = {c: r[c] if c in r else pd.NA for c in main.columns}
            # carry the bank's tier (and any other label columns) from its latest existing row
            prev = main[main["bank"] == r["bank"]]
            if not prev.empty and "tier" in main.columns and pd.isna(row.get("tier")):
                row["tier"] = prev.iloc[-1]["tier"]
            main = pd.concat([main, pd.DataFrame([row])], ignore_index=True)
            added.append(k)

    unknown = sorted(set(upd["bank"]) - set(main.loc[~main.set_index(key).index.isin(added), "bank"]))
    backup = main_path.with_suffix(".backup.csv")
    shutil.copyfile(main_path, backup)
    # keep figures numeric: any column whose filled values are all numbers is stored as numbers
    for c in main.columns:
        if c in key:
            continue
        conv = pd.to_numeric(main[c], errors="coerce")
        if conv.notna().sum() == main[c].notna().sum():
            main[c] = conv
    main = main.sort_values(key).reset_index(drop=True)
    main.to_csv(main_path, index=False)

    print(f"Backup written: {backup.name}")
    print(f"Updated {len(updated)} rows: " + ", ".join(f"{b} {p}" for b, p in updated))
    print(f"Added   {len(added)} rows: " + ", ".join(f"{b} {p}" for b, p in added))
    if new_cols:
        print("New columns added: " + ", ".join(new_cols))
    if unknown:
        print("WARNING: these bank names are not in the main file (check spelling): " + ", ".join(unknown))
    return main


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python src/merge_update.py <update.csv>")
    merge(Path(sys.argv[1]))
