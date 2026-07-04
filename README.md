# MacroDashboard — A Governed, Tool-Using Macro-Analysis Agent

A capstone project for the Kaggle × Google *5-Day AI Agents: Vibe Coding* course (June 2026).

This project builds an AI agent that answers questions about US macroeconomic data by
calling read-only tools over a local data spine — never by inventing or recalling figures
from memory. Every number it reports is grounded in a tool result, and every tool call it
makes is recorded to an audit trail. The design deliberately borrows the governance
discipline of regulated financial analytics: least-privilege access, allowlisted inputs,
bounded autonomy, and a complete, inspectable record of *how* each answer was produced.

---

## Why this project

My background: I am a Credit Risk Analytics professional with ~15 years of experience in Consumer Lending
(credit cards) andh have worked in functions like Credit Loss Forecasting & ACL, Capital Planning & Stress
Testing etc. Apart from the analytics, one of the key aspects of my work is governance to ensure processes
are executed without issues, controls are implemented to catch for unanticipated issues and finally
reporting of the execution of process which builds confidence of key stakeholders and oversight teams.

That framing drove three concrete design choices:

- **The agent never does arithmetic itself.** All calculations happen in tested, deterministic
  Python. The model decides *what* to ask for; the code decides *what the number is*. This
  separates judgment (the agent's job) from computation (the code's job) — the same principle
  behind keeping model logic out of the hands of the thing being validated.
- **Every input is checked against an allowlist before anything runs.** The agent can only
  touch a fixed set of economic series and a fixed set of statistics. Anything outside the
  policy is rejected and logged, not executed — the safe failure mode.
- **Every tool call is written to an audit trail.** You get the answer *and* a complete record
  of the steps that produced it, in order, with arguments and results. The process is
  inspectable after the fact, not a black box.

---

## What it does

Given a question like *"How did credit spreads move during 2023?"* or an open objective like
*"Assess the current macro regime,"* the agent:

1. Decides which economic series are relevant.
2. Calls read-only tools to list series, pull observations, and compute statistics.
3. Observes the results and loops — think, call, observe — until it has enough to answer.
4. Returns a concise, analytical answer with every figure traceable to a tool result.

It tracks 21 US economic series across four themes — Inflation, Labor, Growth, and
Rates & Conditions — sourced from the Federal Reserve's FRED database.

---

## How it's built

The project demonstrates several core agent concepts from the course, each in its own file:

| File | What it demonstrates |
|------|----------------------|
| `agent.py` | **Pattern 1 — the interactive analyst agent.** A tool-using loop that answers a specific question. The heart of "prompt to action." |
| `synthesize.py` | **Pattern 2 — the synthesis agent.** The *same* loop and tools pointed at an open-ended objective, showing that an "agent" is not a special object — it's a loop aimed at a goal that requires breadth. |
| `mcp_server.py` | The same tools exposed as a **Model Context Protocol (MCP) server**, so any MCP-aware client (this agent, Claude Desktop, etc.) can discover and call them over a standard interface. |
| `mcp_client_demo.py` | A client that connects to the MCP server, discovers its tools over the protocol, and calls each one — proving the service works end to end. |
| `guardrails.py` | The **security & governance policy**: allowlists, least-privilege, bounded autonomy, and auditable rejections. Imported by both the agent and the MCP server. |
| `fetch_data.py` | The deterministic **data spine** (no LLM): pulls series from FRED, computes transforms, and writes the local CSVs. |
| `series_catalog.py` | The single source of truth for every tracked series. The guardrail allowlist is derived from this at import time. |
| `dashboard.py` | A Streamlit dashboard for browsing the underlying data. |
| `demo_guardrail.py` | A tiny script showing an allowed call passing and an injection-style call being denied. |

---

## Running it

### Prerequisites

You'll need two free API keys, set as environment variables (or in a `.env` file — which is
**not** included in this repo for security):

- `ANTHROPIC_API_KEY` — powers the agent's reasoning. Get one at https://console.anthropic.com
- `FRED_API_KEY` — for refreshing the economic data. Free key at https://fred.stlouisfed.org/docs/api/api_key.html

A sample of the data is already included in `data/`, so you can run the agent immediately
without a FRED key. You only need the FRED key if you want to refresh the data yourself.

### Setup

```bash
pip install -r requirements.txt
```

### Try it

```bash
# Ask the interactive analyst a question:
python agent.py "How did the unemployment rate change during 2024?"

# Run the open-ended synthesis agent:
python synthesize.py

# See the guardrail allow one call and deny an injection-style one:
python demo_guardrail.py

# Prove the MCP server works end to end:
python mcp_client_demo.py

# (Optional) refresh the economic data from FRED — needs FRED_API_KEY:
python fetch_data.py

# (Optional) browse the data in a dashboard:
streamlit run dashboard.py
```

---

## What makes it interesting

The recurring theme is **governed autonomy**. It would be easy to build an agent that answers
macro questions; the harder and more useful thing is an agent whose every action is
constrained by policy and recorded for inspection. That's the gap between a demo and something
you could imagine operating in a setting with real oversight — and it's the contribution this
project tries to make.
