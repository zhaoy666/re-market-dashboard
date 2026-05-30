"""
Institutional RE Market Dashboard
Yun Yue Zhao, CPA

A live dashboard tracking the institutional real-estate rate environment, REIT
performance vs. broad equities, and commercial-real-estate bank credit — built on
free public data: the Federal Reserve (FRED) for rates and credit, and Stooq for
the REIT/equity performance proxies.

Data note: sector-level cap rates (Green Street / CBRE), transaction volume
(MSCI / RCA), and fund flows (ICI / EPFR) are proprietary and have no free live
feed, so this tool uses FRED public series and the closest public proxies, each
labeled with its source. Figures are price-based and exclude dividends. Not
investment advice.
"""

import io
import os
import datetime as dt
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import requests
import streamlit as st
import plotly.graph_objects as go

# ----------------------------------------------------------------------------- #
# Config
# ----------------------------------------------------------------------------- #
st.set_page_config(
    page_title="Institutional RE Market Dashboard — Yun Yue Zhao",
    page_icon="📊",
    layout="wide",
)

PORTFOLIO_URL = "https://zhaoy666.github.io"

# Palette (matches the portfolio site)
NAVY = "#1A3D7C"
ACCENT_SOFT = "#3A5A92"
CORAL = "#D85F4D"
GOLD = "#D4A02A"
SAGE = "#6B8E72"
COPPER = "#B27D5A"
INK = "#0B1220"
MUTED = "#5C6473"
PAPER = "#FAFAF7"
RULE = "#D9DEE6"

# FRED series (mortgage, credit, CRE). Needs a free API key. Edit IDs here if needed.
SERIES = {
    "MORTGAGE30US": "30-Year Fixed Mortgage",
    "DBAA": "Moody's Baa Corporate Yield",
    "CREACBM027NBOG": "CRE Loans, All Commercial Banks",
}

# U.S. Treasury par yield curve — keyless XML feed (no API key needed).
# Used for the 2Y and 10Y benchmark yields and the 10Y-2Y curve.
TREASURY_FIELDS = {"BC_2YEAR": "2-Year Treasury", "BC_10YEAR": "10-Year Treasury"}

# Equity proxies for the REIT-performance panel, via Stooq (free, no API key).
# FRED removed all Wilshire (REIT) index data on 2024-06-03, so a REIT ETF and an
# S&P 500 ETF serve as the live, free performance proxies.
STOOQ = {
    "vnq.us": "Vanguard Real Estate ETF (VNQ)",
    "spy.us": "SPDR S&P 500 ETF (SPY)",
}

# FRED API key — set in Streamlit secrets as FRED_API_KEY (never hard-code it)
FRED_API_KEY = None
try:
    FRED_API_KEY = st.secrets["FRED_API_KEY"]
except Exception:
    FRED_API_KEY = os.environ.get("FRED_API_KEY")

# ----------------------------------------------------------------------------- #
# Data layer
# ----------------------------------------------------------------------------- #
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def fred_series(series_id: str, start_date: str) -> pd.Series:
    """Fetch a FRED series as a clean, date-indexed float Series. Cached 6h."""
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "observation_start": start_date,
    }
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    obs = r.json().get("observations", [])
    if not obs:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    df = pd.DataFrame(obs)
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    s = df.set_index("date")["value"].dropna()
    s.name = series_id
    return s


def load(series_id: str, start_date: str):
    """Wrapper that degrades gracefully if a single series fails."""
    try:
        return fred_series(series_id, start_date), None
    except Exception as exc:  # noqa: BLE001
        return pd.Series(dtype=float, index=pd.DatetimeIndex([])), str(exc)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def stooq_series(ticker: str, start_date: str) -> pd.Series:
    """Fetch a daily close series from Stooq (free, no API key). Cached 6h."""
    url = f"https://stooq.com/q/d/l/?s={ticker}&i=d"
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    if "Date" not in df.columns or "Close" not in df.columns:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))  # Stooq returned a limit/no-data message
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    s = df.dropna(subset=["Date"]).set_index("Date")["Close"]
    s = pd.to_numeric(s, errors="coerce").dropna()
    s = s.loc[s.index >= pd.Timestamp(start_date)]
    s.name = ticker
    return s


def load_stooq(ticker: str, start_date: str):
    try:
        return stooq_series(ticker, start_date), None
    except Exception as exc:  # noqa: BLE001
        return pd.Series(dtype=float, index=pd.DatetimeIndex([])), str(exc)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _treasury_year(year: int) -> pd.DataFrame:
    """One year of daily par yields from the Treasury XML feed (no API key)."""
    url = ("https://home.treasury.gov/resource-center/data-chart-center/"
           "interest-rates/pages/xml?data=daily_treasury_yield_curve"
           f"&field_tdr_date_value={year}")
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (RE dashboard)"})
    r.raise_for_status()
    root = ET.fromstring(r.content)
    recs = []
    for props in root.iter():
        if _local(props.tag) != "properties":
            continue
        recs.append({_local(c.tag): c.text for c in props})
    df = pd.DataFrame(recs)
    if df.empty or "NEW_DATE" not in df.columns:
        return pd.DataFrame()
    df["date"] = pd.to_datetime(df["NEW_DATE"], errors="coerce")
    df = df.dropna(subset=["date"]).set_index("date")
    out = pd.DataFrame(index=df.index)
    for fld in TREASURY_FIELDS:
        out[fld] = pd.to_numeric(df[fld], errors="coerce") if fld in df.columns else np.nan
    return out.sort_index()


def treasury_rates(window_days: int):
    """Return (2Y, 10Y) yield Series over the window, plus an error string if any."""
    n = min(window_days // 365 + 1, 12)
    years = range(dt.date.today().year - (n - 1), dt.date.today().year + 1)
    frames, err = [], None
    for y in years:
        try:
            f = _treasury_year(y)
            if not f.empty:
                frames.append(f)
        except Exception as exc:  # noqa: BLE001
            err = str(exc)
    if not frames:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([])), pd.Series(dtype=float, index=pd.DatetimeIndex([])), err
    df = pd.concat(frames)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df["BC_2YEAR"].dropna(), df["BC_10YEAR"].dropna(), err


# ----------------------------------------------------------------------------- #
# Helpers
# ----------------------------------------------------------------------------- #
def ret_over(s: pd.Series, days: int):
    if s.empty:
        return np.nan
    last, last_date = s.iloc[-1], s.index[-1]
    past = s.loc[: last_date - pd.Timedelta(days=days)]
    return last / past.iloc[-1] - 1 if not past.empty else np.nan


def chg_over(s: pd.Series, days: int):
    """Level change (e.g. percentage points for a rate) over a lookback."""
    if s.empty:
        return np.nan
    last, last_date = s.iloc[-1], s.index[-1]
    past = s.loc[: last_date - pd.Timedelta(days=days)]
    return last - past.iloc[-1] if not past.empty else np.nan


def ret_ytd(s: pd.Series):
    if s.empty:
        return np.nan
    last = s.iloc[-1]
    y0 = pd.Timestamp(s.index[-1].year, 1, 1)
    past = s.loc[:y0]
    base = past.iloc[-1] if not past.empty else s.iloc[0]
    return last / base - 1


def rebase(s: pd.Series, start) -> pd.Series:
    s = s.loc[s.index >= start]
    return s / s.iloc[0] * 100 if not s.empty else s


def style_fig(fig: go.Figure, ytitle: str = "") -> go.Figure:
    fig.update_layout(
        paper_bgcolor=PAPER,
        plot_bgcolor=PAPER,
        font=dict(family="Helvetica Neue, Helvetica, Arial, sans-serif", color=INK, size=13),
        margin=dict(l=10, r=10, t=10, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
                    bgcolor="rgba(0,0,0,0)"),
        hovermode="x unified",
        height=420,
    )
    fig.update_xaxes(showgrid=False, color=MUTED, linecolor=RULE, ticks="outside", tickcolor=RULE)
    fig.update_yaxes(showgrid=True, gridcolor=RULE, color=MUTED, zeroline=False, title=ytitle)
    return fig


def fmt_pct(x, dp=1):
    return "—" if pd.isna(x) else f"{x*100:+.{dp}f}%"


def fmt_lvl(x, suffix="%", dp=2):
    return "—" if pd.isna(x) else f"{x:.{dp}f}{suffix}"


WINDOWS = {"1Y": 365, "3Y": 365 * 3, "5Y": 365 * 5, "10Y": 365 * 10, "Max": 365 * 25}

# ----------------------------------------------------------------------------- #
# Header
# ----------------------------------------------------------------------------- #
st.markdown(
    f"""
    <div style="border-bottom:1px solid {RULE};padding-bottom:0.9rem;margin-bottom:0.4rem;">
      <div style="font-family:monospace;font-size:0.72rem;letter-spacing:0.16em;
                  text-transform:uppercase;color:{NAVY};">04 / Live Tool</div>
      <div style="font-size:1.9rem;font-weight:700;color:{INK};letter-spacing:-0.01em;
                  line-height:1.15;margin-top:0.15rem;">Institutional RE Market Dashboard</div>
      <div style="color:{MUTED};font-size:0.95rem;margin-top:0.3rem;">
        The rate environment, REIT performance vs. broad equities, and CRE bank credit —
        on free public data (U.S. Treasury, the Fed, and market ETFs). &nbsp;·&nbsp;
        <a href="{PORTFOLIO_URL}" target="_blank" style="color:{NAVY};text-decoration:none;">
        ← back to portfolio</a>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# FRED needs a free API key for programmatic access (enforced since Nov 2025).
# The REIT panel (Stooq) works without one; rates/CRE activate once a key is set.
# We do NOT hard-stop, so the dashboard still deploys and demos without a key.
FRED_OK = bool(FRED_API_KEY)
if not FRED_OK:
    st.info(
        "**Treasury rates and REIT performance are live now — no key needed.** "
        "The mortgage, Baa-credit, and CRE series read from FRED, which needs a free API "
        "key (1-minute setup — see the **About** tab)."
    )

# ----------------------------------------------------------------------------- #
# Sidebar
# ----------------------------------------------------------------------------- #
with st.sidebar:
    st.markdown("### Controls")
    win_label = st.radio("Time window", list(WINDOWS.keys()), index=2, horizontal=True)
    window_days = WINDOWS[win_label]
    if st.button("↻ Refresh data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.caption("Data is cached for 6 hours, then refreshes automatically.")

start_date = (dt.date.today() - dt.timedelta(days=window_days + 40)).isoformat()
win_start = pd.Timestamp(dt.date.today() - dt.timedelta(days=window_days))

# Treasury par yields (2Y, 10Y) — keyless, always available
t2_all, t10_all, t_err = treasury_rates(window_days)

# FRED series (mortgage, credit, CRE) — only if a key is configured
data, errors = {}, {}
if FRED_OK:
    for sid in SERIES:
        data[sid], err = load(sid, start_date)
        if err:
            errors[sid] = err
    if errors:
        st.info("Some FRED series could not be loaded right now: " + ", ".join(errors.keys()))
else:
    data = {sid: pd.Series(dtype=float, index=pd.DatetimeIndex([])) for sid in SERIES}

all_dates = [s.index[-1] for s in list(data.values()) + [t2_all, t10_all] if not s.empty]
as_of = max(all_dates).date().isoformat() if all_dates else "—"
src = "U.S. Treasury (rates) · Stooq (REIT/equity)" + (" · FRED (credit)" if FRED_OK else "")
st.caption(f"Data as of **{as_of}** · Sources: {src}")
if t_err and t2_all.empty:
    st.info("Treasury yield feed couldn't be reached right now — try ↻ Refresh in a moment.")

tab1, tab2, tab3, tab4 = st.tabs(
    ["Rates & Spreads", "REIT Performance", "CRE Credit & Activity", "About & Sources"]
)

# ----------------------------------------------------------------------------- #
# Tab 1 — Rates & Spreads (the cap-rate environment)
# ----------------------------------------------------------------------------- #
with tab1:
    t10, t2 = t10_all, t2_all
    mort, baa = data["MORTGAGE30US"], data["DBAA"]

    curve = (t10 - t2).dropna()
    baa_spread = (baa - t10).dropna()

    c = st.columns(5)
    d10 = chg_over(t10, 30)
    c[0].metric("10Y Treasury", fmt_lvl(t10.iloc[-1]) if not t10.empty else "—",
                f"{d10:+.2f} pp (1M)" if not pd.isna(d10) else None, delta_color="off")
    c[1].metric("2Y Treasury", fmt_lvl(t2.iloc[-1]) if not t2.empty else "—")
    c[2].metric("10Y–2Y Curve", fmt_lvl(curve.iloc[-1], " pp") if not curve.empty else "—")
    c[3].metric("30Y Mortgage", fmt_lvl(mort.iloc[-1]) if not mort.empty else "—")
    c[4].metric("Baa–10Y Spread", fmt_lvl(baa_spread.iloc[-1], " pp") if not baa_spread.empty else "—")

    if not FRED_OK:
        st.caption("Treasury yields and the curve are live below. The 30Y mortgage and "
                   "Baa-credit series need a free FRED key (see the **About** tab).")

    st.markdown("**Benchmark yields** — the financing and discount-rate backdrop for real-estate cap rates.")
    fig = go.Figure()
    for s, name, col in [(t10, "10Y Treasury", NAVY), (t2, "2Y Treasury", ACCENT_SOFT),
                         (mort, "30Y Mortgage", CORAL), (baa, "Baa Corporate", GOLD)]:
        s = s.loc[s.index >= win_start]
        if not s.empty:
            fig.add_trace(go.Scatter(x=s.index, y=s.values, name=name, mode="lines",
                                     line=dict(color=col, width=2)))
    st.plotly_chart(style_fig(fig, "Yield (%)"), use_container_width=True)

    st.markdown("**Spreads** — the term premium (10Y–2Y), and with a FRED key the credit premium (Baa–10Y).")
    fig2 = go.Figure()
    for s, name, col in [(curve, "10Y–2Y (term)", NAVY), (baa_spread, "Baa–10Y (credit)", COPPER)]:
        s = s.loc[s.index >= win_start]
        if not s.empty:
            fig2.add_trace(go.Scatter(x=s.index, y=s.values, name=name, mode="lines",
                                      line=dict(color=col, width=2)))
    fig2.add_hline(y=0, line_dash="dot", line_color=MUTED, line_width=1)
    st.plotly_chart(style_fig(fig2, "Spread (pp)"), use_container_width=True)
    st.caption("10Y/2Y from the U.S. Treasury; 30Y mortgage and Baa from FRED. Sector-level cap "
               "rates (Green Street / CBRE) are proprietary; these public series proxy the environment.")

# ----------------------------------------------------------------------------- #
# Tab 2 — REIT Performance vs. Benchmark
# ----------------------------------------------------------------------------- #
with tab2:
    reit, e1 = load_stooq("vnq.us", start_date)
    spx, e2 = load_stooq("spy.us", start_date)
    if e1 or e2 or reit.empty or spx.empty:
        st.info("REIT performance data (via Stooq) couldn't be loaded right now — "
                "try the ↻ Refresh button in a moment.")

    cols = st.columns(4)
    cols[0].metric("REIT ETF (VNQ) — YTD", fmt_pct(ret_ytd(reit)))
    cols[1].metric("S&P 500 (SPY) — YTD", fmt_pct(ret_ytd(spx)))
    cols[2].metric("VNQ — 1Y", fmt_pct(ret_over(reit, 365)))
    rel = ret_ytd(reit) - ret_ytd(spx)
    cols[3].metric("VNQ vs. SPY (YTD)", fmt_pct(rel), delta_color="normal")

    st.markdown(f"**Rebased performance** — Vanguard Real Estate ETF (VNQ) vs. SPDR S&P 500 ETF (SPY), both set to 100 at the start of the {win_label} window (price, dividends excluded).")
    fig = go.Figure()
    for s, name, col in [(reit, "VNQ (US REITs)", NAVY), (spx, "SPY (S&P 500)", GOLD)]:
        rb = rebase(s, win_start)
        if not rb.empty:
            fig.add_trace(go.Scatter(x=rb.index, y=rb.values, name=name, mode="lines",
                                     line=dict(color=col, width=2)))
    fig.add_hline(y=100, line_dash="dot", line_color=MUTED, line_width=1)
    st.plotly_chart(style_fig(fig, "Rebased to 100"), use_container_width=True)

    st.markdown("**Trailing price returns**")
    rows = []
    for s, name in [(reit, "VNQ (US REITs)"), (spx, "SPY (S&P 500)")]:
        rows.append({
            "Instrument": name,
            "1M": fmt_pct(ret_over(s, 30)), "3M": fmt_pct(ret_over(s, 91)),
            "6M": fmt_pct(ret_over(s, 182)), "YTD": fmt_pct(ret_ytd(s)),
            "1Y": fmt_pct(ret_over(s, 365)),
        })
    st.dataframe(pd.DataFrame(rows).set_index("Instrument"), use_container_width=True)
    st.caption("Source: Stooq (VNQ, SPY). VNQ tracks a broad US REIT index; SPY tracks the S&P 500. "
               "Price returns exclude dividends; REIT total returns run higher given REIT payouts.")

# ----------------------------------------------------------------------------- #
# Tab 3 — CRE Credit & Activity
# ----------------------------------------------------------------------------- #
with tab3:
    if not FRED_OK:
        st.info("Add a free FRED API key (see the **About** tab) to populate this panel.")
    cre = data["CREACBM027NBOG"]
    cre_yoy = (cre.pct_change(12) * 100).dropna() if not cre.empty else cre

    cc = st.columns(3)
    if not cre.empty:
        cc[0].metric("CRE Bank Loans", f"${cre.iloc[-1]/1000:,.2f}T")
        cc[1].metric("YoY Growth", fmt_lvl(cre_yoy.iloc[-1], "%", 1) if not cre_yoy.empty else "—")
        cc[2].metric("3M Change", fmt_lvl((cre.iloc[-1]/cre.iloc[-4]-1)*100, "%", 1)
                     if len(cre) > 4 else "—")

    st.markdown("**Commercial real-estate loans, all U.S. commercial banks** — a public proxy for CRE financing and transaction activity, which closely tracks deal flow.")
    cre_w = cre.loc[cre.index >= win_start]
    fig = go.Figure()
    if not cre_w.empty:
        fig.add_trace(go.Scatter(x=cre_w.index, y=cre_w.values / 1000, name="CRE loans ($T)",
                                 mode="lines", line=dict(color=NAVY, width=2), fill="tozeroy",
                                 fillcolor="rgba(26,61,124,0.08)"))
    st.plotly_chart(style_fig(fig, "Loans outstanding ($T)"), use_container_width=True)

    yoy_w = cre_yoy.loc[cre_yoy.index >= win_start]
    if not yoy_w.empty:
        st.markdown("**Year-over-year growth** — the momentum in CRE lending.")
        fig2 = go.Figure()
        fig2.add_trace(go.Bar(x=yoy_w.index, y=yoy_w.values, name="YoY %",
                              marker_color=[CORAL if v < 0 else SAGE for v in yoy_w.values]))
        fig2.add_hline(y=0, line_color=MUTED, line_width=1)
        st.plotly_chart(style_fig(fig2, "YoY growth (%)"), use_container_width=True)
    st.caption("Source: FRED (CREACBM027NBOG). Transaction-volume data (MSCI / RCA) is proprietary; "
               "bank CRE credit is the closest free public proxy for financing activity.")

# ----------------------------------------------------------------------------- #
# Tab 4 — About & Sources
# ----------------------------------------------------------------------------- #
with tab4:
    st.markdown(
        f"""
### About this dashboard
A live view of the institutional real-estate market environment, built on **free public data**
(the U.S. Treasury, the Federal Reserve, and market ETFs) and refreshed automatically. Created by
**Yun Yue Zhao, CPA** as part
of a [portfolio of financial models and applied research]({PORTFOLIO_URL}).

### What's shown — and what's a proxy
Institutional real-estate data is largely proprietary. Where a paywalled series has no free feed,
this tool uses the closest **public proxy**, labeled on each panel:

| Card theme | What this dashboard uses | Source |
|---|---|---|
| Cap-rate spreads by sector | 2Y/10Y yields & curve; 30Y mortgage & Baa spread (the cap-rate *environment*) | Treasury, FRED |
| REIT returns vs. benchmarks | VNQ (US REIT ETF) vs. SPY (S&P 500 ETF), rebased, price | Stooq |
| Transaction volume | CRE loans at all commercial banks (financing-activity proxy) | FRED |
| Fund flows | *Not shown — no free public feed* | — |

Sector cap rates (Green Street / CBRE), transaction volume (MSCI / RCA), and fund flows (ICI / EPFR)
are proprietary. Figures here are **price-based and exclude dividends**.

### U.S. Treasury yields (no key)
{"".join(f"- `{fld}` — {label}" + chr(10) for fld, label in TREASURY_FIELDS.items())}
### FRED series (API key)
{"".join(f"- `{sid}` — {label}" + chr(10) for sid, label in SERIES.items())}
### Performance proxies (Stooq, no key)
{"".join(f"- `{t}` — {label}" + chr(10) for t, label in STOOQ.items())}
*FRED removed all Wilshire REIT index data on June 3, 2024, so a REIT ETF (VNQ) is used as the live, free REIT proxy.*

### Enabling the rates & credit panels
These read from FRED, which requires a free API key (enforced since Nov 2025). Get one at
fredaccount.stlouisfed.org/apikeys, then add it to the app's **Settings → Secrets** as
`FRED_API_KEY = "your_key"`. The REIT panel uses Stooq and needs no key.

### Notes
- Data refreshes on a 6-hour cache; use **↻ Refresh data** in the sidebar to force an update.
- This is an informational tool, **not investment advice**.
"""
    )

st.markdown(
    f"<div style='border-top:1px solid {RULE};margin-top:1.5rem;padding-top:0.8rem;"
    f"color:{MUTED};font-size:0.8rem;'>Built by Yun Yue Zhao, CPA · Data: U.S. Treasury · FRED · Stooq · "
    f"Price-based, excludes dividends · Not investment advice</div>",
    unsafe_allow_html=True,
)
