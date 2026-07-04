"""
guardrails.py — the input-validation policy for every tool call.

This is the security/governance layer. Both the MCP server and the agent
import it and run every incoming tool call through `validate()` BEFORE any
data is touched. The design principle is constrained policy + least privilege:
the agent may only do what is explicitly allowed, and anything outside the
policy is rejected and logged rather than executed.

Why this matters (the SR 11-7 / model-governance framing):
  - ALLOWLISTS, not blocklists. We enumerate exactly which series IDs and
    which statistics are permitted. An unknown or malformed input is denied by
    default — the safe failure mode.
  - READ-ONLY by construction. None of the tools can write, modify, or delete.
    The worst a compromised or misbehaving agent can do is read public economic
    data it was already allowed to read.
  - BOUNDED AUTONOMY. The agent loop is capped (MAX_STEPS) so it cannot run
    indefinitely or rack up unbounded cost.
  - AUDITABLE REJECTIONS. Every denied call is recorded with the reason, so the
    policy's behavior is inspectable after the fact — not a silent swallow.
  - DEFENSE AGAINST INJECTION. Series IDs and stats are checked against the
    allowlist, so a prompt-injected request to read an arbitrary path, hit a
    URL, or compute an undefined operation simply fails validation.

Note: the allowlist is derived from the catalog at import time, so adding a
series to series_catalog.py automatically permits it — one source of truth.
"""

import datetime as dt

from series_catalog import CATALOG

# ---- Policy definitions -----------------------------------------------------

# Only these series IDs may ever be requested. Derived from the catalog so the
# policy can't drift from what actually exists.
ALLOWED_SERIES = frozenset(s.fred_id for s in CATALOG)

# Only these statistics may be computed. Anything else is denied.
ALLOWED_STATS = frozenset({
    "latest", "min", "max", "mean", "change", "pct_change", "cagr",
})

# Date sanity bounds — reject absurd or malformed ranges.
MIN_DATE = dt.date(1900, 1, 1)
MAX_DATE = dt.date(2100, 1, 1)

# Bounded autonomy: the maximum tool-calling steps an agent loop may take.
# Imported by the agents so the cap lives with the rest of the policy.
MAX_AGENT_STEPS = 12


class GuardrailRejection(Exception):
    """Raised when a tool call violates policy. Carries a human-readable reason."""


def _check_date(label, value):
    if value in (None, ""):
        return None
    try:
        d = dt.date.fromisoformat(value)
    except (ValueError, TypeError):
        raise GuardrailRejection(f"{label} '{value}' is not a valid ISO date (YYYY-MM-DD)")
    if not (MIN_DATE <= d <= MAX_DATE):
        raise GuardrailRejection(f"{label} '{value}' is outside the allowed range")
    return value


def validate(tool_name, args):
    """Validate a tool call against policy. Returns cleaned args on success;
    raises GuardrailRejection on any violation. Call this BEFORE executing
    any tool."""
    args = dict(args or {})

    if tool_name == "list_series":
        return {}   # no inputs, nothing to abuse

    if tool_name in ("get_series", "compute_stat"):
        fred_id = args.get("fred_id")
        if fred_id not in ALLOWED_SERIES:
            raise GuardrailRejection(
                f"series '{fred_id}' is not in the allowlist of "
                f"{len(ALLOWED_SERIES)} permitted series")
        _check_date("start", args.get("start"))
        _check_date("end", args.get("end"))

        if tool_name == "compute_stat":
            stat = args.get("stat")
            if stat not in ALLOWED_STATS:
                raise GuardrailRejection(
                    f"stat '{stat}' is not permitted; allowed: "
                    f"{sorted(ALLOWED_STATS)}")
        return args

    # Unknown tool name — deny by default.
    raise GuardrailRejection(f"tool '{tool_name}' is not a recognized tool")


def safe_call(tool_name, args, impl, audit=None):
    """Run a tool through the guardrail, then execute it. On rejection, log to
    the audit trail (if provided) and return a structured error instead of
    raising — so the agent sees the denial and can adjust, and the rejection is
    preserved in the trace."""
    try:
        clean = validate(tool_name, args)
    except GuardrailRejection as e:
        if audit is not None:
            audit.record(tool_name, dict(args or {}), f"DENIED by policy: {e}")
        return {"error": f"rejected by guardrail: {e}"}
    result = impl(clean)
    return result
