"""Bank early-warning monitor (private).

    streamlit run app/app.py

Reads data/bank_quarterly.csv. Add a row per bank per quarter as statements come out.
Names live banks: run it locally only. Do not deploy it publicly.
"""
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import ews  # noqa: E402
import exposure  # noqa: E402

# Streamlit 1.50+ uses width="stretch"; older versions (e.g. on Python 3.8) use use_container_width=True
_ver = tuple(int(x) for x in st.__version__.split(".")[:2])
FULL = {"width": "stretch"} if _ver >= (1, 50) else {"use_container_width": True}

# One colour per zone, used in every chart (most severe first)
ZONE_COLOURS = {
    "Danger: capital breach": "#7A1F1F",
    "Danger: both kinds": "#D85A30",
    "Weak balance sheet": "#E8A33D",
    "Watch: funding": "#F2D37A",
    "Clear (limited data)": "#D9D9D9",
    "Clear": "#8FB996",
}
ZONE_ORDER = list(ZONE_COLOURS)
RATING_COLOURS = {"Frozen": "#7A1F1F", "Move": "#D85A30", "Reduce": "#E8A33D",
                  "Watch": "#F2D37A", "Hold": "#8FB996", "Not rated": "#D9D9D9"}
NPL_LINE = ews.SECTOR_NPL * ews.NPL_MULTIPLE

st.set_page_config(page_title="Bank early-warning monitor", layout="wide")
st.title("Bank early-warning monitor")
st.caption("Private. Built from banks' published CBK-format quarterly statements. "
           "Slow signals build over years; fast signals move in the last one or two quarters. "
           "Not a prediction that any bank will or will not fail; it does not detect fraud or misreporting.")

raw = ews.load()
scored = ews.score(raw)
live = ews.latest(scored)
notes = ews.notes()
newest = scored["period"].max()
severity = {z: i for i, z in enumerate(ZONE_ORDER)}

tab_map, tab_caplq, tab_grid, tab_bank, tab_table, tab_exp, tab_data = st.tabs(
    ["Warning map", "Capital and liquidity", "Zone by quarter", "Bank timeline",
     "Latest scores", "Exposure review", "Data and method"])

# ---------- warning map ----------
with tab_map:
    show_abc = st.checkbox("Show ABC Bank's path to receivership", value=True)
    fig = go.Figure()
    fig.add_shape(type="rect", x0=2.5, x1=4.4, y0=1.5, y1=4.4, fillcolor="rgba(226,75,74,0.10)", line_width=0, layer="below")
    fig.add_annotation(x=4.35, y=4.3, text="Danger zone", showarrow=False, xanchor="right", font=dict(size=12, color="#A32D2D"))
    if show_abc:
        abc = scored[(scored["bank"] == "ABC Bank") & (scored["tests_missing"] <= 3)]
        fig.add_trace(go.Scatter(
            x=abc["slow_score"], y=abc["fast_score"], mode="lines+markers+text", name="ABC Bank path",
            text=abc["period"], textposition="top center", line=dict(color="#A32D2D", dash="dot", width=1.5),
            marker=dict(size=9, color="white", line=dict(color="#A32D2D", width=2)),
            hovertemplate="ABC %{text}<br>slow %{x}, fast %{y}<extra></extra>"))
    jitter = live.groupby(["slow_score", "fast_score"]).cumcount() * 0.12
    colors = live["zone_label"].map(ZONE_COLOURS).fillna("#B3B3B3")
    fig.add_trace(go.Scatter(
        x=live["slow_score"] + jitter, y=live["fast_score"] + jitter, mode="markers+text", name="Live banks (latest quarter)",
        text=live["bank"], textposition="middle right", marker=dict(size=13, color=colors, line=dict(color="white", width=2)),
        customdata=live[["period", "zone_label", "flags"]],
        hovertemplate="<b>%{text}</b> (%{customdata[0]})<br>%{customdata[1]}<br>%{customdata[2]}<extra></extra>"))
    fig.update_layout(height=560, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", y=-0.12),
                      xaxis=dict(title="Slow signals (capital, losses, bad loans, provisions)", range=[-0.3, 4.6], dtick=1),
                      yaxis=dict(title="Fast signals (liquidity, CBK funding, deposits)", range=[-0.3, 4.6], dtick=1),
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, **FULL)
    danger = live[live["zone"] == "Danger: both kinds"]["bank"].tolist()
    if danger:
        st.error("In Danger (both kinds of warning, or a capital breach): " + ", ".join(danger))
    st.caption("Each test failed scores 1 point. Missing data scores 0, so banks with thin data can look safer than they are; "
               "see 'tests_missing' in the scores tab. A capital breach puts a bank in Danger whatever its scores.")

# ---------- capital and liquidity ----------
with tab_caplq:
    m = live.dropna(subset=["total_to_trwa", "liquidity_ratio"])
    fig = go.Figure()
    fig.add_vline(x=ews.CBK_MIN["total_to_trwa"], line_dash="dash", line_width=1.5, line_color="#666666",
                  annotation_text="capital minimum 14.5%", annotation_position="top")
    fig.add_hline(y=ews.CBK_MIN["liquidity_ratio"], line_dash="dash", line_width=1.5, line_color="#666666",
                  annotation_text="liquidity minimum 20%", annotation_position="bottom right")
    for zone in ZONE_ORDER:
        z = m[m["zone_label"] == zone]
        if z.empty:
            continue
        flagged = severity[zone] <= severity["Watch: funding"]
        fig.add_trace(go.Scatter(
            x=z["total_to_trwa"], y=z["liquidity_ratio"], name=zone,
            mode="markers+text" if flagged else "markers", text=z["bank"], textposition="middle right",
            marker=dict(size=14, color=ZONE_COLOURS[zone], line=dict(color="white", width=2)),
            customdata=z[["period", "npl_ratio", "cbk_funding_pct", "tests_missing"]],
            hovertemplate="<b>%{text}</b> (%{customdata[0]})<br>Total capital %{x:.1f}%<br>Liquidity %{y:.1f}%"
                          "<br>NPL ratio %{customdata[1]:.1f}%<br>CBK borrowing %{customdata[2]:.1f}% of deposits"
                          "<br>Tests missing %{customdata[3]}<extra></extra>"))
    fig.update_layout(height=560, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=-0.12),
                      xaxis=dict(title="Total capital, % of risk-weighted assets"),
                      yaxis=dict(title="Liquidity ratio, %", rangemode="tozero"),
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, **FULL)
    st.caption("Latest statement per bank. Flagged banks are labelled; hover for the rest. "
               "Problems such as heavy CBK borrowing or thin provisions don't show on these two axes: check the flags.")
    stale = sorted(live.loc[live["period"] < newest, "bank"])
    if stale:
        st.warning(f"Older than {newest}: " + ", ".join(stale))
    not_plotted = sorted(set(live["bank"]) - set(m["bank"]))
    if not_plotted:
        st.info("Not plotted (capital or liquidity not published): " + ", ".join(not_plotted))

# ---------- zone by quarter ----------
with tab_grid:
    include_gone = st.checkbox("Include banks in receivership or resolved (e.g. ABC)", value=True)
    g = scored if include_gone else scored[scored["bank"].isin(live["bank"])]
    last = g.sort_values("period").groupby("bank").tail(1)
    order = last.assign(s=last["zone_label"].map(severity)).sort_values(["s", "bank"], ascending=[False, False])["bank"].tolist()
    fig = go.Figure()
    for zone in ZONE_ORDER:
        z = g[g["zone_label"] == zone]
        if z.empty:
            continue
        fig.add_trace(go.Scatter(
            x=z["period"], y=z["bank"], mode="markers", name=zone,
            marker=dict(symbol="square", size=22, color=ZONE_COLOURS[zone], line=dict(color="white", width=1)),
            customdata=z[["zone_label", "flags"]],
            hovertemplate="<b>%{y}</b> %{x}<br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>"))
    fig.update_layout(height=max(320, 30 * len(order) + 120), margin=dict(l=10, r=10, t=10, b=10),
                      legend=dict(orientation="h", y=-0.08),
                      xaxis=dict(title="Quarter end", type="category", categoryorder="category ascending"),
                      yaxis=dict(categoryorder="array", categoryarray=order),
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, **FULL)
    st.caption("One square per bank per quarter, most severe latest zone at the top. Hover for the tests that fired.")

# ---------- bank timeline ----------
with tab_bank:
    bank = st.selectbox("Bank", sorted(scored["bank"].unique()),
                        index=sorted(scored["bank"].unique()).index(live["bank"].iloc[0]) if len(live) else 0)
    b = scored[scored["bank"] == bank]
    note = notes[notes["bank"] == bank]
    if len(note):
        st.info(f"{note['status'].iloc[0].capitalize()}: {note['note'].iloc[0]}")

    def line(col, title, ref=None, ref_label=None, suffix="%"):
        f = go.Figure(go.Scatter(x=b["period"], y=b[col], mode="lines+markers", line=dict(width=2, color="#257de0"),
                                 hovertemplate="%{x}: %{y:.1f}" + suffix + "<extra></extra>"))
        if ref is not None:
            f.add_hline(y=ref, line_dash="dash", line_width=1.5, line_color="#666666",
                        annotation_text=ref_label or f"{ref:g}%", annotation_position="top left")
        f.update_layout(title=title, height=280, margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="rgba(0,0,0,0)",
                        xaxis=dict(type="category"))
        return f

    c1, c2 = st.columns(2)
    c1.plotly_chart(line("total_to_trwa", "Total capital / risk-weighted assets", ews.CBK_MIN["total_to_trwa"], "CBK minimum 14.5%"), **FULL)
    c2.plotly_chart(line("liquidity_ratio", "Liquidity ratio", ews.CBK_MIN["liquidity_ratio"], "CBK minimum 20%"), **FULL)
    c3, c4 = st.columns(2)
    c3.plotly_chart(line("npl_ratio", "Estimated NPL ratio", NPL_LINE, f"test line {NPL_LINE:g}%"), **FULL)
    c4.plotly_chart(line("cbk_funding_pct", "CBK borrowing, % of deposits", ews.CBK_FUNDING_MAX, f"test line {ews.CBK_FUNDING_MAX:g}%"), **FULL)
    c5, c6 = st.columns(2)
    c5.plotly_chart(line("deposit_change_qoq", "Deposit change, quarter on quarter", ews.DEPOSIT_DROP, f"test line {ews.DEPOSIT_DROP:g}%"), **FULL)
    c6.plotly_chart(line("provision_cover", "Provisions cover of bad loans", ews.PROVISION_COVER_MIN, f"test line {ews.PROVISION_COVER_MIN:g}%"), **FULL)

    strip = go.Figure(go.Scatter(
        x=b["period"], y=[bank] * len(b), mode="markers",
        marker=dict(symbol="square", size=30, color=b["zone_label"].map(ZONE_COLOURS).fillna("#B3B3B3").tolist()),
        customdata=b[["zone_label", "flags"]],
        hovertemplate="%{x}<br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>"))
    strip.update_layout(title="Zone each quarter", height=150, margin=dict(l=10, r=10, t=40, b=10),
                        xaxis=dict(type="category"), yaxis=dict(visible=False), plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(strip, **FULL)

    st.subheader("When each warning first appeared")
    ff = ews.first_fired(scored)
    st.dataframe(ff[ff["bank"] == bank].drop(columns="bank").T.rename(columns=lambda c: "first quarter"), **FULL)

# ---------- latest scores ----------
with tab_table:
    cols = ["bank", "period", "zone_label", "slow_score", "fast_score", "tests_missing", "npl_ratio", "provision_cover",
            "total_to_trwa", "liquidity_ratio", "cbk_funding_pct", "deposit_change_qoq", "core_gap_to_5bn_m", "flags"]
    st.dataframe(live[cols].rename(columns={"zone_label": "zone"}).round(1), hide_index=True, **FULL)
    st.subheader("Not scored")
    st.dataframe(notes[~notes["bank"].isin(live["bank"])], hide_index=True, **FULL)
    st.download_button("Download latest scores (CSV)", live[cols].to_csv(index=False), "bank_ews_latest.csv")

# ---------- SACCO exposure review ----------
with tab_exp:
    st.markdown("Upload a SACCO's bank balances (columns: `bank, account_type, amount_kes, maturity_date, rate_pct`) "
                "to produce a board memo. The template is in `templates/exposure_intake_template.csv`.")
    c1, c2 = st.columns(2)
    sacco = c1.text_input("SACCO name", "Example Sacco (fictional)")
    asat = c2.text_input("Placements as at", "2026-12-31")
    up = st.file_uploader("Intake CSV", type="csv")
    use_sample = st.checkbox("Use the sample intake instead", value=up is None)
    src = up if up is not None and not use_sample else (ews.ROOT / "samples" / "sample_sacco_intake.csv")
    try:
        intake = pd.read_csv(src)
        missing = {"bank", "amount_kes"} - set(intake.columns)
        if missing:
            st.error("Missing column(s): " + ", ".join(sorted(missing)))
        else:
            for col in ("account_type", "maturity_date", "rate_pct"):
                if col not in intake:
                    intake[col] = None
            accts, by_bank = exposure.review(intake)
            for f in exposure.findings(accts, by_bank):
                st.markdown("- " + f)

            # chart: where the SACCO's money sits, coloured by each bank's rating
            chart = by_bank.sort_values("amount_kes")
            fig = go.Figure(go.Bar(
                x=chart["amount_kes"] / 1e6, y=chart["display_bank"], orientation="h",
                marker=dict(color=chart["rating"].map(RATING_COLOURS).fillna("#D9D9D9").tolist()),
                text=chart["rating"], textposition="outside",
                customdata=chart[["share", "reasons"]],
                hovertemplate="<b>%{y}</b><br>KSh %{x:,.1f}m (%{customdata[0]:.1f}%)<br>%{customdata[1]}<extra></extra>"))
            fig.update_layout(title="Balances by bank, coloured by rating", height=max(260, 40 * len(chart) + 100),
                              margin=dict(l=10, r=60, t=40, b=10), xaxis=dict(title="KSh million"),
                              plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, **FULL)
            at_risk = by_bank[by_bank["rating"].isin(["Move", "Frozen", "Reduce"])]
            if len(at_risk):
                st.warning(f"KSh {at_risk['amount_kes'].sum() / 1e6:,.1f}m ({at_risk['share'].sum():.1f}%) "
                           "sits in banks rated Reduce, Move or Frozen.")

            show = by_bank[["display_bank", "rating", "amount_kes", "share", "as_of", "reasons"]].copy()
            show["amount_kes"] = (show["amount_kes"] / 1e6).round(1)
            st.dataframe(show.rename(columns={"display_bank": "bank", "amount_kes": "KSh m", "share": "share %"}).round(1),
                         hide_index=True, **FULL)
            memo = exposure.memo_html(sacco, asat, accts, by_bank)
            fname = "".join(ch if ch.isalnum() else "_" for ch in sacco).strip("_") + "_bank_exposure.html"
            st.download_button("Download board memo (HTML, print to PDF)", memo, fname, mime="text/html")
    except Exception as err:  # bad file
        st.error(f"Could not read that file: {err}")

# ---------- data and method ----------
with tab_data:
    st.markdown("**Slow signals**")
    st.markdown("\n".join(f"- {v}" for v in ews.SLOW_TESTS.values()))
    st.markdown("**Fast signals**")
    st.markdown("\n".join(f"- {v}" for v in ews.FAST_TESTS.values()))
    st.markdown(
        "**Overrides**\n"
        "- Capital breach: core capital below the legal minimum for that date, or total capital below 10.5% "
        "of risk-weighted assets, puts a bank in Danger whatever its scores.\n"
        f"- The deposit and liquidity change tests only count when liquidity is below {ews.CHANGE_TEST_LIQ_FLOOR:g}%.\n\n"
        "**Notes**\n"
        "- NPL ratio is estimated: gross loans = net loans + specific provisions + interest in suspense.\n"
        f"- Sector NPL reference: {ews.SECTOR_NPL:g}%. Update it in `src/ews.py` when CBK publishes a new figure.\n"
        "- Figures are bank-only, KSh '000, as printed in each statement. Some rows come from press reports; see the source column.")
    st.dataframe(raw, hide_index=True, **FULL)
