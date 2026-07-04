"""
agent.py — Pattern 1: the interactive analyst agent.

A tool-using agent built on the Anthropic SDK. You ask a question in plain
English; the agent decides which series to look at, calls read-only tools over
your local FRED CSVs, observes the results, and answers. It loops — think,
call, observe — until it has enough to respond.

Every tool call is logged to an audit trail (the SR 11-7 / governance angle):
what the agent decided to call, with what arguments, what it got back, and
when. Run a query and you also get a complete, inspectable record of how the
answer was produced.

Usage:
    python agent.py "How did credit spreads move during 2023?"
    python agent.py            # interactive prompt

Needs: ANTHROPIC_API_KEY in environment or .env
       data/observations.csv  (produced by fetch_data.py)
"""

import os
import sys
import json
import datetime as dt

import pandas as pd

from dotenv import load_dotenv
load_dotenv()

from guardrails import validate, GuardrailRejection, MAX_AGENT_STEPS

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
MODEL = "claude-sonnet-4-6"
MAX_STEPS = MAX_AGENT_STEPS   # bounded autonomy — policy lives in guardrails.py


# ============================================================================
# AUDIT TRAIL  (governance through-line)
# Every tool the agent invokes is recorded here with rationale and result.
# ============================================================================
class AuditTrail:
    def __init__(self):
        self.entries = []
        self.started = dt.datetime.now()

    def record(self, tool, args, result_summary):
        self.entries.append({
            "step": len(self.entries) + 1,
            "time": dt.datetime.now().isoformat(timespec="seconds"),
            "tool": tool,
            "arguments": args,
            "result": result_summary,
        })

    def render(self):
        if not self.entries:
            return "No tools were called."
        lines = ["", "─" * 60, "AUDIT TRAIL — how this answer was produced", "─" * 60]
        for e in self.entries:
            lines.append(f"[{e['step']}] {e['time']}  {e['tool']}({_fmt_args(e['arguments'])})")
            lines.append(f"     → {e['result']}")
        lines.append("─" * 60)
        return "\n".join(lines)


def _fmt_args(args):
    return ", ".join(f"{k}={v!r}" for k, v in args.items())


# ============================================================================
# DATA ACCESS  (deterministic — the agent never does arithmetic itself)
# ============================================================================
def _load():
    return pd.read_csv(os.path.join(DATA_DIR, "observations.csv"), parse_dates=["date"])


def _window(df, fred_id, start, end):
    sub = df[df["fred_id"] == fred_id].sort_values("date")
    if start:
        sub = sub[sub["date"] >= pd.Timestamp(start)]
    if end:
        sub = sub[sub["date"] <= pd.Timestamp(end)]
    return sub


# ============================================================================
# TOOLS  (read-only). Each returns a dict; the agent sees the JSON.
# ============================================================================
def tool_list_series(_args):
    df = _load()
    meta = (df.groupby(["fred_id", "label", "theme"])["date"]
              .agg(["min", "max"]).reset_index())
    return {"series": [
        {"fred_id": r["fred_id"], "label": r["label"], "theme": r["theme"],
         "from": r["min"].date().isoformat(), "to": r["max"].date().isoformat()}
        for _, r in meta.iterrows()]}


def tool_get_series(args):
    df = _load()
    sub = _window(df, args["fred_id"], args.get("start"), args.get("end"))
    if sub.empty:
        return {"error": f"no data for {args['fred_id']} in that window"}
    # downsample long daily series so we don't flood the context
    if len(sub) > 60:
        sub = sub.iloc[:: max(1, len(sub) // 60)]
    return {"fred_id": args["fred_id"],
            "points": [{"date": d.date().isoformat(), "value": round(float(v), 3)}
                       for d, v in zip(sub["date"], sub["value"])]}


def tool_compute_stat(args):
    df = _load()
    sub = _window(df, args["fred_id"], args.get("start"), args.get("end"))
    if sub.empty:
        return {"error": f"no data for {args['fred_id']} in that window"}
    v = sub["value"]
    stat = args["stat"]
    if stat == "latest":
        out = float(v.iloc[-1])
    elif stat == "min":
        out = float(v.min())
    elif stat == "max":
        out = float(v.max())
    elif stat == "mean":
        out = float(v.mean())
    elif stat == "change":          # absolute change over window
        out = float(v.iloc[-1] - v.iloc[0])
    elif stat == "pct_change":      # total % change over window
        out = float((v.iloc[-1] / v.iloc[0] - 1) * 100) if v.iloc[0] else None
    elif stat == "cagr":
        yrs = (sub["date"].iloc[-1] - sub["date"].iloc[0]).days / 365.25
        out = (float((v.iloc[-1] / v.iloc[0]) ** (1 / yrs) - 1) * 100
               if v.iloc[0] > 0 and yrs > 0 else None)
    else:
        return {"error": f"unknown stat '{stat}'"}
    return {"fred_id": args["fred_id"], "stat": stat, "value": out,
            "window": {"start": sub["date"].iloc[0].date().isoformat(),
                       "end": sub["date"].iloc[-1].date().isoformat()}}


TOOL_IMPL = {
    "list_series": tool_list_series,
    "get_series": tool_get_series,
    "compute_stat": tool_compute_stat,
}

# Tool schemas the model sees. These descriptions are the agent's "manual" —
# good descriptions are what let it choose correctly.
TOOLS = [
    {
        "name": "list_series",
        "description": "List every available economic series with its label, "
                       "theme, and date coverage. Call this first if unsure "
                       "which series exist or what their IDs are.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_series",
        "description": "Get the actual time-series observations for one series "
                       "over an optional date window. Use to see the trajectory.",
        "input_schema": {
            "type": "object",
            "properties": {
                "fred_id": {"type": "string", "description": "e.g. 'GDPC1'"},
                "start": {"type": "string", "description": "YYYY-MM-DD, optional"},
                "end": {"type": "string", "description": "YYYY-MM-DD, optional"},
            },
            "required": ["fred_id"],
        },
    },
    {
        "name": "compute_stat",
        "description": "Compute one summary statistic for a series over a window. "
                       "stat is one of: latest, min, max, mean, change, "
                       "pct_change, cagr. Use this instead of doing math yourself.",
        "input_schema": {
            "type": "object",
            "properties": {
                "fred_id": {"type": "string"},
                "stat": {"type": "string"},
                "start": {"type": "string", "description": "YYYY-MM-DD, optional"},
                "end": {"type": "string", "description": "YYYY-MM-DD, optional"},
            },
            "required": ["fred_id", "stat"],
        },
    },
]

SYSTEM = (
    "You are a macro-economics analyst assistant for a credit-risk professional. "
    "You answer questions about US economic data by calling the provided tools — "
    "you never invent figures or recall them from memory. Always ground every "
    "number in a tool result. If you need to know what series exist, call "
    "list_series. Prefer compute_stat for any calculation rather than doing "
    "arithmetic yourself. Keep final answers concise and analytical: state the "
    "numbers you found and what they imply. Today's data is whatever the tools "
    "return; do not assume more recent values exist."
)


# ============================================================================
# THE AGENT LOOP  — this is the heart of Pattern 1.
# ============================================================================
def run_agent(question, verbose=True):
    import anthropic
    client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY
    audit = AuditTrail()

    # The running conversation. We append to this as the loop turns.
    messages = [{"role": "user", "content": question}]

    for step in range(MAX_STEPS):
        resp = client.messages.create(
            model=MODEL, max_tokens=1024,
            system=SYSTEM, tools=TOOLS, messages=messages,
        )

        # Did the model ask to use a tool, or is it done?
        if resp.stop_reason != "tool_use":
            # Final answer — extract text and return.
            answer = "".join(b.text for b in resp.content if b.type == "text")
            return answer.strip(), audit

        # The model wants one or more tools. Record its turn verbatim.
        messages.append({"role": "assistant", "content": resp.content})

        # Execute every tool call in this turn, collect results.
        tool_results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            impl = TOOL_IMPL.get(block.name)
            if verbose:
                print(f"  · agent calls {block.name}({_fmt_args(block.input)})")
            # Guardrail: validate against policy before executing. Denied calls
            # are logged and returned as errors, never run.
            try:
                validate(block.name, dict(block.input))
                result = impl(block.input) if impl else {"error": "unknown tool"}
            except GuardrailRejection as e:
                result = {"error": f"rejected by guardrail: {e}"}
            except Exception as e:
                result = {"error": str(e)}

            # Log to the audit trail with a compact result summary.
            audit.record(block.name, dict(block.input), _summarize(result))

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(result),
            })

        # Feed all tool results back as the next user turn; loop continues.
        messages.append({"role": "user", "content": tool_results})

    return ("(stopped: reached the step limit without a final answer)", audit)


def _summarize(result):
    """One-line summary of a tool result for the audit log."""
    if "error" in result:
        return f"error: {result['error']}"
    if "series" in result:
        return f"{len(result['series'])} series listed"
    if "points" in result:
        return (f"{len(result['points'])} points "
                f"({result['points'][0]['date']}…{result['points'][-1]['date']})")
    if "stat" in result:
        return f"{result['stat']} = {result['value']:.3f} over {result['window']['start']}…{result['window']['end']}"
    return "ok"


# ============================================================================
# CLI
# ============================================================================
def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY (in environment or .env) first.")

    if len(sys.argv) > 1:
        questions = [" ".join(sys.argv[1:])]
    else:
        print("Macro analyst agent. Ask a question (Ctrl+C to quit).")
        questions = None

    def handle(q):
        print(f"\nQ: {q}\n")
        answer, audit = run_agent(q)
        print(f"\nA: {answer}")
        print(audit.render())

    if questions:
        for q in questions:
            handle(q)
    else:
        try:
            while True:
                q = input("\n> ").strip()
                if q:
                    handle(q)
        except (KeyboardInterrupt, EOFError):
            print("\nbye")


if __name__ == "__main__":
    main()
