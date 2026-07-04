"""
dashboard.py — the Streamlit front end.

Reads data/observations.csv + data/latest.csv (produced by fetch_data.py) and
renders four theme tabs. Each metric shows:
    - the time series chart
    - a headline stat (YoY% or level change)
    - LLM commentary on the recent trend  (Tier 3 — Anthropic API, live)
    - news-media bullets on the metric      (GDELT — free, no key)

The LLM is given ONLY pre-computed numbers (from the CSVs) and is instructed
never to invent figures — the governance constraint that keeps the narrative
auditable.

Run:  streamlit run dashboard.py
Env:  ANTHROPIC_API_KEY   (for commentary; in environment or .env)
"""

import os
import json
import datetime as dt

import pandas as pd
import streamlit as st
import altair as alt

from series_catalog import THEMES, by_theme

from dotenv import load_dotenv
load_dotenv()

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

# ----------------------------------------------------------------------------
# Styling — analyst terminal: ink ground, amber accent, monospace figures.
# ----------------------------------------------------------------------------
st.set_page_config(page_title="Macro Monitor", layout="wide",
                   initial_sidebar_state="collapsed")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap');
:root{
  --ink:#11130f; --panel:#1a1d17; --line:#2c3026;
  --text:#e8e6dd; --muted:#8f9384; --amber:#d9a441; --green:#7fa86b; --red:#c46a5a;
}
.stApp{background:var(--ink);color:var(--text);}
h1,h2,h3,h4{font-family:'IBM Plex Sans',sans-serif;letter-spacing:-.01em;}
.block-container{padding-top:2rem;max-width:1180px;}
.metric-card{background:var(--panel);border:1px solid var(--line);border-radius:10px;
  padding:18px 20px;margin-bottom:18px;}
.metric-head{display:flex;justify-content:space-between;align-items:baseline;}
.metric-name{font-family:'IBM Plex Sans';font-weight:600;font-size:1.05rem;}
.metric-stat{font-family:'IBM Plex Mono';font-weight:600;font-size:1.15rem;}
.metric-sub{font-family:'IBM Plex Mono';color:var(--muted);font-size:.78rem;}
.metric-blurb{color:var(--muted);font-size:.86rem;margin:.3rem 0 .1rem;}
.panel-label{font-family:'IBM Plex Mono';font-size:.7rem;letter-spacing:.12em;
  text-transform:uppercase;color:var(--amber);margin:.9rem 0 .35rem;}
.commentary{font-size:.92rem;line-height:1.5;color:var(--text);}
.news li{font-size:.86rem;color:var(--muted);margin-bottom:.3rem;}
.up{color:var(--red);} .down{color:var(--green);}
.regime{display:flex;gap:10px;flex-wrap:wrap;margin:.5rem 0 1.5rem;}
.chip{background:var(--panel);border:1px solid var(--line);border-radius:8px;
  padding:8px 14px;font-family:'IBM Plex Mono';font-size:.8rem;}
.chip b{color:var(--amber);}
.stamp{font-family:'IBM Plex Mono';color:var(--muted);font-size:.75rem;}
</style>
""", unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------------
@st.cache_data
def load():
    obs = pd.read_csv(os.path.join(DATA_DIR, "observations.csv"), parse_dates=["date"])
    latest = pd.read_csv(os.path.join(DATA_DIR, "latest.csv"))
    stamp = "unknown"
    p = os.path.join(DATA_DIR, "last_updated.txt")
    if os.path.exists(p):
        stamp = open(p).read().strip()
    return obs, latest, stamp


# ----------------------------------------------------------------------------
# Tier 3: LLM commentary. Fed ONLY pre-computed numbers; forbidden to invent.
# ----------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def llm_commentary(fred_id, label, units, freq, recent_points, view_label):
    """recent_points: tuple of (date_str, value) for the SELECTED transform.
    view_label: which transform the user is looking at (e.g. 'YoY %').
    Returns a 2-3 sentence trend read, or None if no key."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key)
        facts = json.dumps({
            "metric": label, "units": units, "frequency": freq,
            "current_view": view_label,
            "recent_observations": list(recent_points),
        })
        msg = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=220,
            system=(
                "You are a macro analyst writing terse dashboard commentary for a "
                "credit-risk professional. You are given pre-computed figures as JSON, "
                "showing the metric under a specific view (level, YoY %, period change, "
                "or CAGR — see 'current_view'). "
                "RULES: (1) Use ONLY the numbers provided — never invent or estimate "
                "any figure. (2) Comment on the trend AS SHOWN in the current view. "
                "(3) 2-3 sentences. (4) No preamble, no restating the metric name."
            ),
            messages=[{"role": "user", "content": facts}],
        )
        return "".join(b.text for b in msg.content if b.type == "text").strip()
    except Exception as e:
        return f"(commentary unavailable: {e})"


# ----------------------------------------------------------------------------
# News bullets via GDELT — free, no API key, English sources only.
# ----------------------------------------------------------------------------
@st.cache_data(show_spinner=False, ttl=3600)
def fetch_news(label):
    """Pull 3 recent English-language headlines from GDELT. No key needed."""
    import requests
    topic = {"Headline CPI": "inflation", "Core CPI": "inflation",
             "Headline PCE": "Fed inflation", "Core PCE": "Fed inflation",
             "PPI Final Demand": "producer prices",
             "Nonfarm Payrolls": "jobs report", "Unemployment Rate": "unemployment",
             "Real GDP": "GDP growth", "Fed Funds Rate": "Federal Reserve rates"}.get(label, label)
    # sourcelang:eng restricts to English-language outlets
    query = f'{topic} sourcelang:eng'
    try:
        r = requests.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={"query": query, "mode": "artlist", "format": "json",
                    "maxrecords": 3, "sort": "datedesc"},
            timeout=15,
        )
        arts = r.json().get("articles", [])[:3]
        # paraphrase-safe: we show only the headline + domain + link
        return [{"title": a["title"], "source": a.get("domain", ""), "url": a["url"]}
                for a in arts]
    except Exception:
        return None


# ----------------------------------------------------------------------------
# Rendering
# ----------------------------------------------------------------------------

# Which transform options each series type supports.
#   index/count series (CPI, GDP, payrolls): level + growth-rate views
#   rate/spread series (yields, spreads, NFCI): level + period change only
#     (YoY%/CAGR off a near-zero or negative base is meaningless)
def transform_options(s):
    if s.transform == "pct":          # index or count series
        return ["Level", "YoY %", "Period-over-period %", "CAGR %"]
    return ["Level", "Period change (pp)"]   # rate / spread series


# Map a friendly option label to the underlying CSV column (or special mode).
def transform_column(option):
    return {
        "Level": "value",
        "YoY %": "yoy_pct",
        "Period-over-period %": "pop_pct",
        "Period change (pp)": "pop_level",
        "CAGR %": "__cagr__",          # special: computed, not a column
    }[option]


# Per-series period word, so "Period-over-period" reads naturally.
def period_word(freq):
    return {"Monthly": "MoM", "Quarterly": "QoQ",
            "Weekly": "WoW", "Daily": "DoD"}.get(freq, "PoP")


def cagr_value(series_obs):
    """Compound annual growth rate across the visible series. None if unusable."""
    s = series_obs.sort_values("date")
    if len(s) < 2:
        return None
    first_v, last_v = float(s["value"].iloc[0]), float(s["value"].iloc[-1])
    if first_v <= 0:
        return None
    years = (s["date"].iloc[-1] - s["date"].iloc[0]).days / 365.25
    if years <= 0:
        return None
    return ((last_v / first_v) ** (1 / years) - 1) * 100


def chart(series_obs, units, option, freq):
    """Plot the selected transform. Returns (altair_chart, y_axis_title)."""
    base = series_obs.sort_values("date").copy()
    col = transform_column(option)

    if col == "value":
        ycol, ytitle, fmt = "value", units, ",.2f"
    else:
        ycol, ytitle, fmt = col, option.replace("Period-over-period",
                                                 period_word(freq)), "+.2f"
    base = base.dropna(subset=[ycol])

    enc = alt.Chart(base).mark_line(color="#d9a441", strokeWidth=1.6).encode(
        x=alt.X("date:T", title=None,
                axis=alt.Axis(grid=False, labelColor="#8f9384")),
        y=alt.Y(f"{ycol}:Q", title=ytitle, scale=alt.Scale(zero=False),
                axis=alt.Axis(grid=True, gridColor="#2c3026", labelColor="#8f9384",
                              titleColor="#8f9384")),
        tooltip=[alt.Tooltip("date:T"), alt.Tooltip(f"{ycol}:Q", format=fmt)],
    ).properties(height=200).configure_view(strokeWidth=0).configure(background="#1a1d17")
    return enc


def render_metric(s, obs, latest_row):
    so = obs[obs["fred_id"] == s.fred_id]
    if so.empty:
        return
    hc = latest_row["headline_change"]
    arrow = "" if pd.isna(hc) else ("▲" if hc > 0 else "▼")
    cls = "" if pd.isna(hc) else ("up" if hc > 0 else "down")
    hc_txt = "n/a" if pd.isna(hc) else f"{hc:+.2f}{'%' if s.transform=='pct' else ''}"

    st.markdown(f"""
    <div class="metric-card">
      <div class="metric-head">
        <span class="metric-name">{s.label}</span>
        <span class="metric-stat {cls}">{arrow} {hc_txt}</span>
      </div>
      <div class="metric-sub">{latest_row['latest_value']:,.2f} {s.units}
        &nbsp;·&nbsp; {latest_row['headline_label']} &nbsp;·&nbsp;
        {s.freq} &nbsp;·&nbsp; as of {latest_row['latest_date']}</div>
      <div class="metric-blurb">{s.blurb}</div>
    </div>
    """, unsafe_allow_html=True)

    # --- transform selector (options tailored to series type) ---
    opts = transform_options(s)
    # relabel the period option to match frequency (MoM/QoQ/etc.)
    display_opts = [o.replace("Period-over-period", period_word(s.freq)) for o in opts]
    choice_disp = st.selectbox("View", display_opts, key=f"tf_{s.fred_id}",
                               label_visibility="collapsed")
    # map back to canonical option name
    choice = opts[display_opts.index(choice_disp)]

    # --- chart (or CAGR headline) ---
    if choice == "CAGR %":
        g = cagr_value(so)
        if g is None:
            st.markdown('<div class="commentary" style="color:#8f9384">'
                        'CAGR not computable for this series.</div>',
                        unsafe_allow_html=True)
        else:
            yrs = (so["date"].max() - so["date"].min()).days / 365.25
            st.markdown(
                f'<div style="text-align:center;padding:28px 0">'
                f'<div style="font-family:IBM Plex Mono;font-size:2.4rem;'
                f'font-weight:600;color:#d9a441">{g:.2f}%</div>'
                f'<div class="metric-sub">compound annual growth · '
                f'{so["date"].min().date()} → {so["date"].max().date()} '
                f'(~{yrs:.1f} yr)</div></div>', unsafe_allow_html=True)
    else:
        st.altair_chart(chart(so, s.units, choice, s.freq),
                        use_container_width=True)

    # --- LLM commentary (matches the selected transform) ---
    st.markdown('<div class="panel-label">Trend read</div>', unsafe_allow_html=True)
    tail = so.sort_values("date").tail(6)
    if choice == "CAGR %":
        g = cagr_value(so)
        pts = [(d.date().isoformat(), round(float(v), 2))
               for d, v in zip(tail["date"], tail["value"])]
        view_label = f"CAGR {g:.2f}% over full period" if g is not None else "CAGR"
    else:
        col = transform_column(choice)
        pts = [(d.date().isoformat(),
                None if pd.isna(v) else round(float(v), 2))
               for d, v in zip(tail["date"], tail[col])]
        view_label = choice_disp
    note = llm_commentary(s.fred_id, s.label, s.units, s.freq,
                          tuple(pts), view_label)
    if note:
        st.markdown(f'<div class="commentary">{note}</div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="commentary" style="color:#8f9384">'
                    'Set <code>ANTHROPIC_API_KEY</code> to generate live commentary '
                    'from the latest figures.</div>', unsafe_allow_html=True)

    # --- News bullets ---
    st.markdown('<div class="panel-label">In the news</div>', unsafe_allow_html=True)
    news = fetch_news(s.label)
    if news:
        items = "".join(
            f'<li><a href="{n["url"]}" target="_blank" '
            f'style="color:#d9a441;text-decoration:none">{n["title"]}</a> '
            f'<span style="color:#5f6356">— {n["source"]}</span></li>'
            for n in news)
        st.markdown(f'<ul class="news">{items}</ul>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="commentary" style="color:#8f9384">'
                    'No recent coverage found for this metric.</div>',
                    unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# Page
# ----------------------------------------------------------------------------
obs, latest, stamp = load()

st.markdown("# Macro Monitor")
st.markdown(f'<div class="stamp">Data via FRED · last pull: {stamp}</div>',
            unsafe_allow_html=True)

# Signature element: regime strip — one-line read across the four themes.
def regime_chip(fred_id, name):
    row = latest[latest["fred_id"] == fred_id]
    if row.empty:
        return ""
    r = row.iloc[0]
    return f'<div class="chip">{name} <b>{r["latest_value"]:,.2f}</b></div>'

strip = "".join([
    regime_chip("CPILFESL", "Core CPI"),
    regime_chip("UNRATE", "Unemploy"),
    regime_chip("GDPC1", "Real GDP"),
    regime_chip("DGS10", "10Y"),
    regime_chip("T10Y2Y", "10Y-2Y"),
    regime_chip("BAMLH0A0HYM2", "HY OAS"),
])
st.markdown(f'<div class="regime">{strip}</div>', unsafe_allow_html=True)

# --- Time-range control: drag either handle to zoom into any window ---
all_dates = pd.to_datetime(obs["date"])
data_min = all_dates.min().to_pydatetime()
data_max = all_dates.max().to_pydatetime()
start, end = st.slider(
    "Time range",
    min_value=data_min, max_value=data_max,
    value=(data_min, data_max),   # full range by default
    format="YYYY-MM",
)
# Filter once; every chart, CAGR, and commentary below reads this window.
mask = (all_dates >= pd.Timestamp(start)) & (all_dates <= pd.Timestamp(end))
obs_view = obs[mask.values]

tabs = st.tabs(THEMES)
for tab, theme in zip(tabs, THEMES):
    with tab:
        series_list = by_theme(theme)
        cols = st.columns(2)
        for i, s in enumerate(series_list):
            row = latest[latest["fred_id"] == s.fred_id]
            if row.empty:
                continue
            with cols[i % 2]:
                render_metric(s, obs_view, row.iloc[0])