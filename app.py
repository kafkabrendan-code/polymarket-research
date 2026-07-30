"""
Polymarket US — live dashboard (reads ONLY from Supabase; no SDK calls).

All monitoring data is fetched by logger.py in its own process and written to
Supabase. This UI only reads it, so the SDK's native crashes can never touch
the dashboard. Trading lives in trade.py.

Run:  streamlit run app.py     (keep logger.py running to populate data)
"""
import os
import time
from datetime import datetime, timezone, timedelta

import pandas as pd
import streamlit as st

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

st.set_page_config(page_title="Polymarket US — Positions", layout="wide")

st.markdown(
    """
    <style>
      [data-testid="stAppViewContainer"], [data-testid="stSidebar"],
      .stMarkdown, .stDataFrame, .stMetric, h1, h2, h3, p, label {
          font-family: Arial, Helvetica, sans-serif;
      }
      h1 { letter-spacing: -0.5px; }
      h2, h3 { color: #9FC0EA; }
      [data-testid="stProgress"] div div div div { background-color: #2E5FA3; }
      [data-testid="stHeader"] { background: transparent; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_supabase():
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY")
    if not url or not key:
        return None
    try:
        from supabase import create_client
        return create_client(url, key)
    except Exception:
        return None


def latest_snapshot(sb):
    res = sb.table("portfolio_snapshots").select("*").order("ts", desc=True).limit(1).execute()
    data = res.data or []
    return data[0] if data else None


def load_history(sb, minutes):
    q = (sb.table("portfolio_snapshots")
           .select("ts,portfolio_value,unrealized_pnl,cash,open_positions")
           .order("ts", desc=False))
    if minutes:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
        q = q.gte("ts", cutoff)
    else:
        q = q.limit(10000)
    return q.execute().data or []


def color_pnl(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    return "color: #1a9d5a;" if f > 0 else ("color: #d64545;" if f < 0 else "")


def row_tint(row):
    try:
        up = float(row.get("uPnL"))
    except (TypeError, ValueError):
        up = 0.0
    if up > 0:
        return ["background-color: rgba(26,157,90,0.10);"] * len(row)
    if up < 0:
        return ["background-color: rgba(214,69,69,0.10);"] * len(row)
    return [""] * len(row)


def metric_cards(items):
    token = str(int(time.time() * 1000))
    css, cards = [], []
    for i, item in enumerate(items):
        label, val, direction = item[0], item[1], item[2]
        vcolor = item[3] if len(item) > 3 else None
        sub = item[4] if len(item) > 4 else None
        cid = "m" + token + "_" + str(i)
        anim = ""
        if direction in (1, -1):
            color = "#1a9d5a" if direction == 1 else "#d64545"
            kf = "fl" + cid
            css.append("@keyframes " + kf + "{0%{background:" + color + "55;}100%{background:rgba(0,0,0,0);}}")
            anim = "animation:" + kf + " 1.1s ease-out;"
        css.append("#" + cid + "{" + anim + "border-radius:10px;padding:10px 12px;}")
        vstyle = "font-size:1.5rem;font-weight:700;line-height:1.15;"
        if vcolor:
            vstyle += "color:" + vcolor + ";"
        sub_html = ""
        if sub:
            stext, scolor = sub
            sub_html = ("<div style='font-size:0.8rem;margin-top:2px;color:" + (scolor or "#8b93a7")
                        + ";'>" + stext + "</div>")
        cards.append(
            "<div id='" + cid + "' style='flex:1;min-width:115px;'>"
            "<div style='font-size:0.76rem;color:#8b93a7;margin-bottom:2px;'>" + label + "</div>"
            "<div style='" + vstyle + "'>" + val + "</div>" + sub_html + "</div>"
        )
    st.markdown("<style>" + "".join(css) + "</style>"
                "<div style='display:flex;gap:10px;flex-wrap:wrap;margin-bottom:6px;'>"
                + "".join(cards) + "</div>", unsafe_allow_html=True)


def _dir(cur, prev):
    if prev is None:
        return 0
    return 1 if cur > prev + 1e-6 else (-1 if cur < prev - 1e-6 else 0)


def _delta_sub(cur, prev):
    if prev is None:
        return ("— just opened", "#8b93a7")
    d = cur - prev
    if abs(d) < 1e-6:
        return ("▬ $0.00", "#8b93a7")
    if d > 0:
        return ("▲ $" + format(d, ",.2f"), "#1a9d5a")
    return ("▼ $" + format(abs(d), ",.2f"), "#d64545")


sb = get_supabase()
if sb is None:
    st.error("Supabase not configured — set SUPABASE_URL and SUPABASE_KEY in .env, then restart.")
    st.stop()

with st.sidebar:
    st.header("Settings")
    disp = st.slider("Display refresh (sec)", 1, 10, 3)
    hist_window = st.selectbox("History window", ["1H", "6H", "24H", "All"], index=1)

st.title("Polymarket US — Live Positions")

snap = latest_snapshot(sb)
if not snap:
    st.info("No snapshots yet — is logger.py running? Give it a minute.")
    time.sleep(disp)
    st.rerun()

ts = pd.to_datetime(snap["ts"], utc=True)
age = (datetime.now(timezone.utc) - ts.to_pydatetime()).total_seconds()
dot = "🟢" if age < 60 else "🔴"
note = "logger live" if age < 60 else "logger may be stopped — restart logger.py"
st.caption(f"{dot} data {age:.0f}s old · {note} · "
           f"{ts.tz_convert('America/New_York').strftime('%H:%M:%S ET')}")

pv = float(snap.get("portfolio_value") or 0.0)
up = float(snap.get("unrealized_pnl") or 0.0)
cash = float(snap.get("buying_power") or 0.0)
margin = float(snap.get("margin") or 0.0)
realized = float(snap.get("realized_pnl") or 0.0)
rows = snap.get("positions") or []

prev_pv = st.session_state.get("_prev_pv")
prev_up = st.session_state.get("_prev_up")
dir_pv, dir_up = _dir(pv, prev_pv), _dir(up, prev_up)
sub_pv, sub_up = _delta_sub(pv, prev_pv), _delta_sub(up, prev_up)
st.session_state["_prev_pv"], st.session_state["_prev_up"] = pv, up
up_color = "#1a9d5a" if up > 0 else ("#d64545" if up < 0 else None)

metric_cards([
    ("Portfolio value", f"${pv:,.2f}", dir_pv, None, sub_pv),
    ("Cash", f"${cash:,.2f}", 0),
    ("Reserved", f"${margin:,.2f}", 0),
    ("Unrealized PnL", f"${up:,.2f}", dir_up, up_color, sub_up),
    ("Realized (open)", f"${realized:,.2f}", 0),
    ("Open positions", f"{len(rows)}", 0),
])

total_cash = cash + margin
if total_cash > 0 and margin > 0:
    util = min(margin / total_cash, 1.0)
    st.progress(util, text=f"Collateral reserved: ${margin:,.2f} of ${total_cash:,.2f} total ({util*100:.0f}%)")

if not rows:
    st.info("No open positions in the latest snapshot.")
else:
    pdf = pd.DataFrame(rows)
    for c in ["logo", "eventId", "market", "bet", "shares", "avg", "mark",
              "bid", "ask", "spread", "value", "exit", "upnl"]:
        if c not in pdf.columns:
            pdf[c] = None
    for c in ["shares", "avg", "mark", "bid", "ask", "spread", "value", "exit", "upnl"]:
        pdf[c] = pd.to_numeric(pdf[c], errors="coerce")

    pdf["_game"] = pdf["eventId"].replace("", pd.NA).fillna(pdf["market"])
    order = (pdf.groupby("_game")["value"].apply(lambda s: s.abs().sum())
                .sort_values(ascending=False).index)

    leg_cols = ["logo", "bet", "shares", "avg", "mark", "bid", "ask", "spread", "value", "exit", "upnl"]
    names = {"logo": "Logo", "bet": "Bet", "shares": "Shares", "avg": "Avg", "mark": "Mark",
             "bid": "Bid", "ask": "Ask", "spread": "Spread", "value": "Value",
             "exit": "Exit$", "upnl": "uPnL"}

    for gid in order:
        g = pdf[pdf["_game"] == gid]
        title = g["market"].iloc[0]
        logo = next((l for l in g["logo"] if l), "")
        gval, gpnl, n = g["value"].sum(), g["upnl"].sum(), len(g)
        pc = "#1a9d5a" if gpnl > 0 else ("#d64545" if gpnl < 0 else "#8b93a7")
        sign = "+" if gpnl >= 0 else "−"
        img = (f"<img src='{logo}' style='height:22px;width:22px;border-radius:4px;'"
               " onerror=\"this.style.display='none'\"/>") if logo else ""
        st.markdown(
            "<div style='display:flex;align-items:center;gap:8px;margin:14px 0 2px;'>" + img +
            f"<span style='font-weight:700;font-size:1.02rem;'>{title}</span>"
            f"<span style='color:#8b93a7;font-size:0.85rem;'>· {n} leg{'s' if n>1 else ''} · Value ${gval:,.2f}</span>"
            f"<span style='color:{pc};font-weight:700;margin-left:auto;'>{sign}${abs(gpnl):,.2f}</span></div>",
            unsafe_allow_html=True,
        )
        gdf = g[leg_cols].rename(columns=names).sort_values("Value", ascending=False)
        styled = (
            gdf.style.format({
                "Shares": "{:,.2f}", "Avg": "{:.3f}", "Mark": "{:.3f}",
                "Bid": "{:.3f}", "Ask": "{:.3f}", "Spread": "{:.3f}",
                "Value": "${:,.2f}", "Exit$": "${:,.2f}", "uPnL": "${:+,.2f}",
            }, na_rep="—")
            .apply(row_tint, axis=1)
            .map(color_pnl, subset=["uPnL"])
        )
        st.dataframe(styled, use_container_width=True, hide_index=True,
                     column_config={"Logo": st.column_config.ImageColumn("", width="small")})

    st.caption("Grouped by game · row tint = uPnL · Exit$ = sell your shares into that outcome's bid · trade via trade.py")

st.subheader("Portfolio history")
window_min = {"1H": 60, "6H": 360, "24H": 1440, "All": None}[hist_window]
try:
    hist = load_history(sb, window_min)
except Exception as e:
    hist = []
    st.caption(f"history error: {e}")
if not hist:
    st.caption("No history in this window yet.")
else:
    hdf = pd.DataFrame(hist)
    hdf["ts"] = pd.to_datetime(hdf["ts"], utc=True).dt.tz_convert("America/New_York")
    hdf = hdf.sort_values("ts").set_index("ts")
    pvh = hdf["portfolio_value"]
    change = pvh.iloc[-1] - pvh.iloc[0]
    pct = (change / pvh.iloc[0] * 100) if pvh.iloc[0] else 0.0
    h = st.columns(4)
    h[0].metric(f"Change ({hist_window})", f"${change:,.2f}", f"{pct:+.1f}%")
    h[1].metric("Period high", f"${pvh.max():,.2f}")
    h[2].metric("Period low", f"${pvh.min():,.2f}")
    h[3].metric("Snapshots", f"{len(hdf)}")
    series = st.radio("Series", ["Portfolio value", "Unrealized PnL", "Cash"],
                      horizontal=True, label_visibility="collapsed")
    col = {"Portfolio value": "portfolio_value", "Unrealized PnL": "unrealized_pnl", "Cash": "cash"}[series]
    st.line_chart(hdf[col], height=280, color="#1a9d5a")

time.sleep(disp)
st.rerun()