"""
mcp_server.py — the macro-data tools, exposed as an MCP server.

This wraps the SAME read-only tools the agent uses (list_series, get_series,
compute_stat) as a standard Model Context Protocol (MCP) server. Once running,
ANY MCP-aware client — this project's agent, Claude Desktop, Cursor, or another
developer's agent — can discover and call these tools over the protocol,
without knowing anything about the Python underneath.

Why this matters architecturally: the tools stop being functions locked inside
one script and become a reusable service behind a standard interface. That is
the "clever usage of existing toolsets" an agent system is supposed to show.

Transport: stdio (the server runs as a subprocess and talks over stdin/stdout).
This is the simplest transport, is exactly what Claude Desktop uses for local
servers, and needs no hosting.

Run directly (it then waits for an MCP client to connect over stdio):
    python mcp_server.py

Test it with the bundled client:
    python mcp_client_demo.py

Register it with Claude Desktop by adding to claude_desktop_config.json:
    {
      "mcpServers": {
        "macro-data": {
          "command": "python",
          "args": ["/full/path/to/mcp_server.py"]
        }
      }
    }

Needs: pip install "mcp[cli]"   and   data/observations.csv (via fetch_data.py)
"""

import os

import pandas as pd
from mcp.server.fastmcp import FastMCP

from guardrails import validate, GuardrailRejection

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

# The FastMCP instance. The name is what clients see the server as.
mcp = FastMCP("macro-data")


# ---------------------------------------------------------------------------
# Shared data access (deterministic — tools never do model-side arithmetic).
# Identical logic to agent.py's tools; kept here so the server is standalone.
# ---------------------------------------------------------------------------
def _load() -> pd.DataFrame:
    return pd.read_csv(os.path.join(DATA_DIR, "observations.csv"),
                       parse_dates=["date"])


def _window(df, fred_id, start, end):
    sub = df[df["fred_id"] == fred_id].sort_values("date")
    if start:
        sub = sub[sub["date"] >= pd.Timestamp(start)]
    if end:
        sub = sub[sub["date"] <= pd.Timestamp(end)]
    return sub


# ---------------------------------------------------------------------------
# TOOLS. The @mcp.tool() decorator + the type hints + the docstring together
# ARE the tool schema the client sees — no hand-written JSON needed. Write a
# clear docstring: it's literally what the calling agent reads to decide usage.
# ---------------------------------------------------------------------------
@mcp.tool()
def list_series() -> dict:
    """List every available US economic series with its label, theme, and the
    date range it covers. Call this first if unsure which series exist or what
    their FRED IDs are."""
    df = _load()
    meta = (df.groupby(["fred_id", "label", "theme"])["date"]
              .agg(["min", "max"]).reset_index())
    return {"series": [
        {"fred_id": r["fred_id"], "label": r["label"], "theme": r["theme"],
         "from": r["min"].date().isoformat(), "to": r["max"].date().isoformat()}
        for _, r in meta.iterrows()]}


@mcp.tool()
def get_series(fred_id: str, start: str = "", end: str = "") -> dict:
    """Get the actual time-series observations for one series over an optional
    date window. Use this to inspect a metric's trajectory.

    Args:
        fred_id: the FRED series id, e.g. 'GDPC1'.
        start: optional ISO date 'YYYY-MM-DD' lower bound.
        end: optional ISO date 'YYYY-MM-DD' upper bound.
    """
    try:
        validate("get_series", {"fred_id": fred_id, "start": start, "end": end})
    except GuardrailRejection as e:
        return {"error": f"rejected by guardrail: {e}"}

    df = _load()
    sub = _window(df, fred_id, start or None, end or None)
    if sub.empty:
        return {"error": f"no data for {fred_id} in that window"}
    if len(sub) > 60:                       # downsample so we don't flood context
        sub = sub.iloc[:: max(1, len(sub) // 60)]
    return {"fred_id": fred_id,
            "points": [{"date": d.date().isoformat(), "value": round(float(v), 3)}
                       for d, v in zip(sub["date"], sub["value"])]}


@mcp.tool()
def compute_stat(fred_id: str, stat: str, start: str = "", end: str = "") -> dict:
    """Compute one summary statistic for a series over an optional window.
    Use this instead of doing arithmetic yourself.

    Args:
        fred_id: the FRED series id, e.g. 'CPILFESL'.
        stat: one of 'latest', 'min', 'max', 'mean', 'change',
              'pct_change', 'cagr'.
        start: optional ISO date 'YYYY-MM-DD' lower bound.
        end: optional ISO date 'YYYY-MM-DD' upper bound.
    """
    try:
        validate("compute_stat",
                 {"fred_id": fred_id, "stat": stat, "start": start, "end": end})
    except GuardrailRejection as e:
        return {"error": f"rejected by guardrail: {e}"}

    df = _load()
    sub = _window(df, fred_id, start or None, end or None)
    if sub.empty:
        return {"error": f"no data for {fred_id} in that window"}
    v = sub["value"]
    if stat == "latest":
        out = float(v.iloc[-1])
    elif stat == "min":
        out = float(v.min())
    elif stat == "max":
        out = float(v.max())
    elif stat == "mean":
        out = float(v.mean())
    elif stat == "change":
        out = float(v.iloc[-1] - v.iloc[0])
    elif stat == "pct_change":
        out = float((v.iloc[-1] / v.iloc[0] - 1) * 100) if v.iloc[0] else None
    elif stat == "cagr":
        yrs = (sub["date"].iloc[-1] - sub["date"].iloc[0]).days / 365.25
        out = (float((v.iloc[-1] / v.iloc[0]) ** (1 / yrs) - 1) * 100
               if v.iloc[0] > 0 and yrs > 0 else None)
    else:
        return {"error": f"unknown stat '{stat}'"}
    return {"fred_id": fred_id, "stat": stat, "value": out,
            "window": {"start": sub["date"].iloc[0].date().isoformat(),
                       "end": sub["date"].iloc[-1].date().isoformat()}}


if __name__ == "__main__":
    # Launch the server over stdio and wait for a client to connect.
    mcp.run(transport="stdio")
