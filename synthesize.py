"""
synthesize.py — Pattern 2: the macro synthesis agent.

Where agent.py (Pattern 1) answers a *question*, this agent is handed an open
*objective* — "assess the current macro regime" — and must decide for itself
what evidence to gather across many series, hold conflicting signals together,
and form a judgment. Same tool-use loop as Pattern 1; same tools; same audit
trail. What changes is the goal (broad, not pointed) and therefore the
reasoning (synthesis across inputs, not a single lookup).

This is the key lesson of Pattern 2: an "agent" is not a special object — it's
the same think→call→observe loop pointed at a goal that requires breadth. We
literally reuse Pattern 1's tools and loop and only swap the objective and the
output structure.

To keep it disciplined (an open goal can make an agent wander), we give it:
  - a fixed analytical framework to fill in (the four themes)
  - a description of what a good answer looks like
  - a higher step budget, since synthesis needs more evidence than a lookup
  - the same audit trail, so we can SEE whether its evidence-gathering was
    disciplined or sprawling (the governance angle)

Usage:
    python synthesize.py                 # full regime assessment
    python synthesize.py "focus on whether the consumer is weakening"

Needs: ANTHROPIC_API_KEY, and data/observations.csv (via fetch_data.py)
"""

import os
import sys
import json

# Reuse Pattern 1's machinery wholesale — that reuse IS the point.
from agent import (TOOLS, TOOL_IMPL, AuditTrail, MODEL,
                   _fmt_args, _summarize)

from dotenv import load_dotenv
load_dotenv()

MAX_STEPS = 16   # synthesis gathers more evidence than a single-fact lookup


# A synthesis-specific system prompt. Note how much more it constrains the
# SHAPE of the work than Pattern 1's — that structure is what keeps an
# open-ended goal from sprawling.
SYNTH_SYSTEM = (
    "You are a senior macro strategist producing a regime assessment for a "
    "credit-risk audience. You must ground EVERY figure in a tool call — never "
    "recall or invent numbers. Work in this disciplined sequence:\n"
    "1. Call list_series once to see what's available.\n"
    "2. Gather evidence across all four themes — Inflation, Labor, Growth, "
    "Rates & Conditions — using compute_stat (recent trend, e.g. last ~1-2 "
    "years) and get_series where the trajectory matters. Be efficient: a few "
    "well-chosen statistics per theme, not exhaustive dumps.\n"
    "3. Pay special attention to TENSIONS between signals (e.g. labor cooling "
    "while credit spreads stay tight, or growth holding while the curve is "
    "inverted) — these are the analytically interesting part.\n"
    "4. When you have enough, STOP gathering and write the assessment.\n\n"
    "Your final answer MUST be structured exactly as:\n"
    "REGIME: <one line — e.g. 'late-cycle, disinflating, soft-landing-leaning'>\n"
    "INFLATION: <2-3 sentences with the figures you found>\n"
    "LABOR: <2-3 sentences with figures>\n"
    "GROWTH: <2-3 sentences with figures>\n"
    "RATES & CREDIT: <2-3 sentences with figures>\n"
    "TENSIONS: <the conflicting signals worth watching>\n"
    "BOTTOM LINE: <2-3 sentences — the call and its main risk>\n\n"
    "Keep it tight and analytical. Every number must trace to a tool result."
)

DEFAULT_OBJECTIVE = (
    "Assess the current US macroeconomic regime using the available data. "
    "Cover all four themes, surface the key tensions, and give a bottom-line read."
)


def run_synthesis(objective=None, verbose=True):
    """Same loop as Pattern 1's run_agent, but with the synthesis system prompt
    and a larger step budget. Kept as its own function so you can read the loop
    side-by-side with Pattern 1 and see they're structurally identical."""
    import anthropic
    client = anthropic.Anthropic()
    audit = AuditTrail()

    goal = objective or DEFAULT_OBJECTIVE
    messages = [{"role": "user", "content": goal}]

    for step in range(MAX_STEPS):
        resp = client.messages.create(
            model=MODEL, max_tokens=2048,
            system=SYNTH_SYSTEM, tools=TOOLS, messages=messages,
        )

        if resp.stop_reason != "tool_use":
            answer = "".join(b.text for b in resp.content if b.type == "text")
            return answer.strip(), audit

        messages.append({"role": "assistant", "content": resp.content})

        tool_results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            impl = TOOL_IMPL.get(block.name)
            if verbose:
                print(f"  · [{step+1:2d}] {block.name}({_fmt_args(block.input)})")
            try:
                result = impl(block.input) if impl else {"error": "unknown tool"}
            except Exception as e:
                result = {"error": str(e)}
            audit.record(block.name, dict(block.input), _summarize(result))
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(result),
            })

        messages.append({"role": "user", "content": tool_results})

    return ("(stopped: reached the evidence-gathering limit without concluding)",
            audit)


def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY (in environment or .env) first.")

    objective = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else None
    print("Gathering evidence across the macro board...\n")
    answer, audit = run_synthesis(objective)
    print("\n" + "=" * 60)
    print("MACRO REGIME ASSESSMENT")
    print("=" * 60)
    print(answer)
    print(audit.render())
    print(f"\n(evidence gathered in {len(audit.entries)} tool calls)")


if __name__ == "__main__":
    main()