"""
Streamlit dashboard — Daily picks viewer + bet tracker + grading interface.

Run with:
  streamlit run dashboard/app.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import date, datetime

from tracker.database import (
    init_db, get_all_bets, get_pending_bets,
    get_performance_summary, update_bet_result,
)
from tracker.excel_export import export_to_excel
from analysis.edge import american_to_decimal
from config import STARTING_BANKROLL

st.set_page_config(
    page_title="Sports Betting Bot",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()

# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🎯 Sports Betting Bot")
    st.caption(f"Starting bankroll: ${STARTING_BANKROLL:.2f}")
    perf = get_performance_summary()
    current_bankroll = STARTING_BANKROLL + (perf.get("total_pl") or 0)
    st.metric("Current Bankroll", f"${current_bankroll:.2f}",
              delta=f"${(perf.get('total_pl') or 0):+.2f}")
    st.metric("Win Rate", f"{perf.get('win_rate', 0):.1f}%")
    st.metric("ROI", f"{perf.get('roi_pct', 0):.1f}%")
    st.metric("Total Bets", perf.get("total_bets", 0))
    st.divider()
    st.caption("Run picks: `python run_daily.py`")
    st.caption("Dry run: `python run_daily.py --dry-run`")
    st.divider()
    if st.button("📥 Export to Excel", use_container_width=True):
        try:
            path = export_to_excel()
            with open(path, "rb") as f:
                st.download_button(
                    label="⬇️ Download Excel File",
                    data=f,
                    file_name=f"betting_tracker_{date.today()}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )
        except Exception as e:
            st.error(f"Export failed: {e}")

# ── Tabs ─────────────────────────────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["📈 Performance", "📋 All Bets", "✅ Grade Bets"])

all_bets = get_all_bets(limit=500)
df = pd.DataFrame(all_bets) if all_bets else pd.DataFrame()

# ── Tab 1: Performance ───────────────────────────────────────────────────────
with tab1:
    st.subheader("Bankroll Over Time")

    if not df.empty and "profit_loss" in df.columns:
        graded = df[df["status"].isin(["won", "lost", "push"])].copy()
        graded = graded.sort_values("placed_at")

        if not graded.empty:
            running = STARTING_BANKROLL
            dates = [graded.iloc[0]["placed_at"][:10]]
            balances = [running]
            for _, row in graded.iterrows():
                running += float(row["profit_loss"])
                dates.append(row["placed_at"][:10])
                balances.append(round(running, 2))

            fig = go.Figure(go.Scatter(
                x=dates, y=balances, mode="lines+markers",
                line=dict(color="#00C896", width=2),
                marker=dict(size=5),
                fill="tozeroy", fillcolor="rgba(0,200,150,0.05)",
            ))
            fig.add_hline(y=STARTING_BANKROLL, line_dash="dash",
                          line_color="gray", annotation_text=f"Start ${STARTING_BANKROLL:.0f}")
            fig.update_layout(
                xaxis_title="Date", yaxis_title="Balance ($)",
                plot_bgcolor="#0e1117", paper_bgcolor="#0e1117",
                font=dict(color="white"), height=350,
                margin=dict(l=20, r=20, t=20, b=20),
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No graded bets yet — grade results in the Grade Bets tab.")

        # P&L by sport
        if "sport" in df.columns:
            sport_perf = (
                df[df["status"].isin(["won", "lost", "push"])]
                .groupby("sport")["profit_loss"]
                .agg(["sum", "count"])
                .reset_index()
            )
            sport_perf.columns = ["Sport", "P&L", "Bets"]
            if not sport_perf.empty:
                st.subheader("P&L by Sport")
                fig2 = px.bar(
                    sport_perf, x="Sport", y="P&L",
                    color="P&L", color_continuous_scale=["#FF4B4B", "#FFAA00", "#00C896"],
                    text="Bets",
                )
                fig2.update_layout(
                    plot_bgcolor="#0e1117", paper_bgcolor="#0e1117",
                    font=dict(color="white"), height=300,
                    margin=dict(l=20, r=20, t=20, b=20),
                    showlegend=False,
                )
                st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("No bets recorded yet. Run `python run_daily.py` to generate today's picks.")

# ── Tab 2: All Bets ──────────────────────────────────────────────────────────
with tab2:
    st.subheader("Bet History")

    if not df.empty:
        display_cols = {
            "placed_at": "Date",
            "sport": "Sport",
            "event": "Event",
            "selection": "Pick",
            "american_odds": "Odds",
            "amount_wagered": "Wagered ($)",
            "status": "Result",
            "profit_loss": "P&L ($)",
        }
        available = {k: v for k, v in display_cols.items() if k in df.columns}
        styled = df[list(available.keys())].rename(columns=available).copy()

        def color_result(val):
            if val == "won":
                return "background-color: #1a4a2e; color: #00C896"
            if val == "lost":
                return "background-color: #4a1a1a; color: #FF4B4B"
            if val == "pending":
                return "background-color: #2a2a1a; color: #FFAA00"
            return ""

        if "Result" in styled.columns:
            styled_df = styled.style.applymap(color_result, subset=["Result"])
            st.dataframe(styled_df, use_container_width=True, hide_index=True)
        else:
            st.dataframe(styled, use_container_width=True, hide_index=True)
    else:
        st.info("No bets recorded yet.")

# ── Tab 3: Grade Bets ────────────────────────────────────────────────────────
with tab3:
    st.subheader("Grade Pending Bets")
    pending = get_pending_bets()

    if not pending:
        st.success("✅ All bets are graded — nothing pending.")
    else:
        st.info(f"{len(pending)} pending bet{'s' if len(pending) > 1 else ''} to grade.")
        for bet in pending:
            label = f"#{bet['id']} — {bet.get('sport','?').upper()} | {bet.get('selection','?')} @ {bet.get('american_odds','?')}"
            with st.expander(label):
                col1, col2 = st.columns(2)
                status = col1.selectbox(
                    "Result", ["won", "lost", "push", "void"],
                    key=f"status_{bet['id']}",
                )
                result_note = col2.text_input(
                    "Actual result (optional)",
                    key=f"note_{bet['id']}",
                )
                col3, col4 = st.columns([1, 3])
                if col3.button("Save Grade", key=f"grade_{bet['id']}"):
                    wagered = float(bet["amount_wagered"])
                    odds = int(bet["american_odds"])
                    if status == "won":
                        pl = round(wagered * (american_to_decimal(odds) - 1), 2)
                    elif status == "lost":
                        pl = -wagered
                    else:
                        pl = 0.0
                    update_bet_result(bet["id"], status, pl, result_note)
                    col4.success(f"Graded as **{status}** — P&L: ${pl:+.2f}")
                    st.rerun()
