"""
fetch_data.py — Tier 0 data spine (deterministic, no LLM).

Pulls every series in the catalog from the FRED API, tidies it into a long
dataframe, computes the standard transforms (MoM, YoY, 3m-annualized), and
writes two CSVs into ./data:

    observations.csv  — long format: every (series, date, value, transforms)
    latest.csv        — one row per series: most recent value + headline change

Run:  python fetch_data.py
Needs: FRED_API_KEY in your environment or .env file (free key from
       https://fred.stlouisfed.org/docs/api/api_key.html)

The math lives here, in tested pandas — never in the LLM layer.
"""

import os
import sys
import time
import datetime as dt

import requests
import pandas as pd

from series_catalog import CATALOG

from dotenv import load_dotenv
load_dotenv()

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
# How far back to pull. Gives charts enough history without bloating CSVs.
OBSERVATION_START = "2010-01-01"


def fetch_series(fred_id: str, api_key: str) -> pd.DataFrame:
    """Pull one series from FRED, return tidy DataFrame[date, value]."""
    params = {
        "series_id": fred_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": OBSERVATION_START,
    }
    resp = requests.get(FRED_URL, params=params, timeout=30)
    resp.raise_for_status()
    obs = resp.json().get("observations", [])
    df = pd.DataFrame(obs)
    if df.empty:
        return pd.DataFrame(columns=["date", "value"])
    df = df[["date", "value"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    # FRED uses "." for missing values
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value"]).reset_index(drop=True)
    return df


def add_transforms(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Add period-over-period, year-over-year, and annualized changes.

    Periods-per-year is inferred from frequency so YoY lookback is correct.
    """
    df = df.sort_values("date").reset_index(drop=True)
    periods_per_year = {
        "Daily": 252, "Weekly": 52, "Monthly": 12, "Quarterly": 4,
    }.get(freq, 12)

    # Period-over-period % change (1 step)
    df["pop_pct"] = df["value"].pct_change(periods=1) * 100
    # Year-over-year % change
    df["yoy_pct"] = df["value"].pct_change(periods=periods_per_year) * 100
    # Level change vs prior period (for rates/spreads)
    df["pop_level"] = df["value"].diff(1)
    # 3-period annualized % change (momentum signal for monthly index series)
    if freq in ("Monthly", "Quarterly"):
        steps = 3 if freq == "Monthly" else 1
        ratio = df["value"] / df["value"].shift(steps)
        ann_factor = (periods_per_year / steps)
        df["ann3_pct"] = (ratio ** ann_factor - 1) * 100
    else:
        df["ann3_pct"] = pd.NA
    return df


def main():
    api_key = os.environ.get("FRED_API_KEY")
    if not api_key:
        sys.exit("ERROR: set FRED_API_KEY in your environment or .env first.\n"
                 "Get a free key at https://fred.stlouisfed.org/docs/api/api_key.html")

    os.makedirs(DATA_DIR, exist_ok=True)
    all_obs = []
    latest_rows = []

    for s in CATALOG:
        print(f"  pulling {s.fred_id:14s} {s.label} ...", flush=True)
        try:
            raw = fetch_series(s.fred_id, api_key)
        except requests.HTTPError as e:
            print(f"    ! failed ({e}); skipping", flush=True)
            continue
        if raw.empty:
            print("    ! no observations; skipping", flush=True)
            continue

        tidy = add_transforms(raw, s.freq)
        tidy.insert(0, "fred_id", s.fred_id)
        tidy.insert(1, "label", s.label)
        tidy.insert(2, "theme", s.theme)
        all_obs.append(tidy)

        last = tidy.iloc[-1]
        headline = last["yoy_pct"] if s.transform == "pct" else last["pop_level"]
        latest_rows.append({
            "fred_id": s.fred_id,
            "label": s.label,
            "theme": s.theme,
            "units": s.units,
            "freq": s.freq,
            "transform": s.transform,
            "blurb": s.blurb,
            "latest_date": last["date"].date().isoformat(),
            "latest_value": round(float(last["value"]), 3),
            "headline_change": None if pd.isna(headline) else round(float(headline), 3),
            "headline_label": "YoY %" if s.transform == "pct" else "Δ vs prior",
        })
        time.sleep(0.2)  # be polite to the API

    if not all_obs:
        sys.exit("No data pulled. Check your key and network.")

    obs_df = pd.concat(all_obs, ignore_index=True)
    obs_df.to_csv(os.path.join(DATA_DIR, "observations.csv"), index=False)
    pd.DataFrame(latest_rows).to_csv(os.path.join(DATA_DIR, "latest.csv"), index=False)

    # stamp the pull so the dashboard can show data freshness
    with open(os.path.join(DATA_DIR, "last_updated.txt"), "w") as f:
        f.write(dt.datetime.now().isoformat(timespec="seconds"))

    print(f"\nDone. {len(all_obs)} series -> data/observations.csv, data/latest.csv")


if __name__ == "__main__":
    main()