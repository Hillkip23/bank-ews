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

st.set_page_config(page_title="Bank early-warning monitor", layout="wide")
st.title("Bank early-warning monitor")
st.caption("Private. Built from banks' published CBK-format quarterly statements. "
           "Slow signals build over years; fast signals move in the last one or two quarters.")

raw = ews.load()
scored = ews.score(raw)
live = ews.latest(scored)
notes = ews.notes()

tab_map, tab_bank, tab_table, tab_data = st.tabs(["Warning map", "Bank timeline", "Latest scores", "Data and method"])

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
    colors = live["zone"].map({"Danger: both kinds": "#D85A30", "Weak balance sheet": "#5E5E5E",
                               "Watch: funding": "#878787", "Clear": "#B3B3B3"})
    fig.add_trace(go.Scatter(
        x=live["slow_score"] + jitter, y=live["fast_score"] + jitter, mode="markers+text", name="Live banks (latest quarter)",
        text=live["bank"], textposition="middle right", marker=dict(size=13, color=colors, line=dict(color="white", width=2)),
        customdata=live[["period", "flags"]],
        hovertemplate="<b>%{text}</b> (%{customdata[0]})<br>%{customdata[1]}<extra></extra>"))
    fig.update_layout(height=560, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", y=-0.12),
                      xaxis=dict(title="Slow signals (capital, losses, bad loans, provisions)", range=[-0.3, 4.6], dtick=1),
                      yaxis=dict(title="Fast signals (liquidity, CBK funding, deposits)", range=[-0.3, 4.6], dtick=1),
                      plot_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)
    danger = live[live["zone"] == "Danger: both kinds"]["bank"].tolist()
    if danger:
        st.error("Both kinds of warning firing: " + ", ".join(danger))
    st.caption("Each test failed scores 1 point. Missing data scores 0, so banks with thin data can look safer than they are; see 'tests_missing' in the scores tab.")

# ---------- bank timeline ----------
with tab_bank:
    bank = st.selectbox("Bank", sorted(scored["bank"].unique()),
                        index=sorted(scored["bank"].unique()).index(live["bank"].iloc[0]) if len(live) else 0)
    b = scored[scored["bank"] == bank]
    note = notes[notes["bank"] == bank]
    if len(note):
        st.info(f"{note['status'].iloc[0].capitalize()}: {note['note'].iloc[0]}")

    def line(col, title, floor=None, suffix="%"):
        f = go.Figure(go.Scatter(x=b["period"], y=b[col], mode="lines+markers", line=dict(width=2, color="#257de0"),
                                 hovertemplate="%{x}: %{y:.1f}" + suffix + "<extra></extra>"))
        if floor is not None:
            f.add_hline(y=floor, line_dash="dash", line_width=1.5, line_color="#666666",
                        annotation_text=f"CBK minimum {floor:g}%", annotation_position="top left")
        f.update_layout(title=title, height=280, margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="rgba(0,0,0,0)")
        return f

    c1, c2 = st.columns(2)
    c1.plotly_chart(line("total_to_trwa", "Total capital / risk-weighted assets", ews.CBK_MIN["total_to_trwa"]), use_container_width=True)
    c2.plotly_chart(line("liquidity_ratio", "Liquidity ratio", ews.CBK_MIN["liquidity_ratio"]), use_container_width=True)
    c3, c4 = st.columns(2)
    c3.plotly_chart(line("npl_ratio", "Estimated NPL ratio"), use_container_width=True)
    c4.plotly_chart(line("deposit_change_qoq", "Deposit change, quarter on quarter"), use_container_width=True)
    st.subheader("When each warning first appeared")
    ff = ews.first_fired(scored)
    st.dataframe(ff[ff["bank"] == bank].drop(columns="bank").T.rename(columns=lambda c: "first quarter"), use_container_width=True)

# ---------- latest scores ----------
with tab_table:
    cols = ["bank", "period", "zone", "slow_score", "fast_score", "tests_missing", "npl_ratio", "provision_cover",
            "total_to_trwa", "liquidity_ratio", "cbk_funding_pct", "deposit_change_qoq", "core_gap_to_5bn_m", "flags"]
    st.dataframe(live[cols].round(1), use_container_width=True, hide_index=True)
    st.subheader("Not scored")
    st.dataframe(notes[~notes["bank"].isin(live["bank"])], use_container_width=True, hide_index=True)
    st.download_button("Download latest scores (CSV)", live[cols].to_csv(index=False), "bank_ews_latest.csv")

# ---------- data and method ----------
with tab_data:
    st.markdown("**Slow signals**")
    st.markdown("\n".join(f"- {v}" for v in ews.SLOW_TESTS.values()))
    st.markdown("**Fast signals**")
    st.markdown("\n".join(f"- {v}" for v in ews.FAST_TESTS.values()))
    st.markdown(
        "**Notes**\n"
        "- NPL ratio is estimated: gross loans = net loans + specific provisions + interest in suspense.\n"
        f"- Sector NPL reference: {ews.SECTOR_NPL:g}%. Update it in `src/ews.py` when CBK publishes a new figure.\n"
        "- Figures are bank-only, KSh '000, as printed in each statement. Some rows come from press reports; see the source column.")
    st.dataframe(raw, use_container_width=True, hide_index=True)

