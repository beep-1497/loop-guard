"""
Core policy logic for the Run Budget & Loop Guard endpoint.
Kept separate from the web server (app.py) so it can be unit-tested
directly with plain Python dicts, no HTTP involved.
"""
import json
import re


def _normalize_string(s: str) -> str:
    """Collapse all whitespace runs to a single space and strip the ends,
    so 'hello   world' == 'hello world' == '  hello world  '."""
    return re.sub(r"\s+", " ", s).strip()


def _canonicalize(obj):
    """Recursively:
       - drop any dict key literally named 'trace_id'
       - normalize whitespace inside string values
       - leave numbers/bools/None alone
       Key ORDER doesn't need special handling here because we serialize
       with json.dumps(..., sort_keys=True) afterwards.
    """
    if isinstance(obj, dict):
        return {
            k: _canonicalize(v)
            for k, v in obj.items()
            if k != "trace_id"
        }
    if isinstance(obj, list):
        return [_canonicalize(v) for v in obj]
    if isinstance(obj, str):
        return _normalize_string(obj)
    return obj


def _canonical_key(step: dict):
    """Returns a hashable, comparable fingerprint for a step's (tool, args)."""
    canon_args = _canonicalize(step.get("args", {}))
    canon_json = json.dumps(canon_args, sort_keys=True, separators=(",", ":"))
    return (step.get("tool"), canon_json)


def _check_budget(steps, budget_tokens):
    total = sum(int(s.get("tokens_used", 0)) for s in steps)
    if total >= budget_tokens:
        return True, f"Cumulative tokens_used ({total}) has reached the budget ({budget_tokens})."
    return False, total


def _check_consecutive_repeat(keys):
    """Rule 1: same (tool,args) fingerprint repeated 3+ times in a row,
    counted backwards from the most recent step."""
    n = len(keys)
    if n < 3:
        return False, None
    last = keys[-1]
    count = 1
    i = n - 2
    while i >= 0 and keys[i] == last:
        count += 1
        i -= 1
    if count >= 3:
        tool_name = last[0]
        return True, f"Tool '{tool_name}' called with functionally identical args {count} times in a row."
    return False, None


def _check_alternating_cycle(keys):
    """Rule 2: strict A,B,A,B,... 2-step cycle covering 6+ trailing steps."""
    n = len(keys)
    if n < 6:
        return False, None
    a = keys[-1]
    b = keys[-2]
    if a == b:
        # that's rule 1's territory (a straight repeat), not an A/B cycle
        return False, None
    length = 2
    idx = n - 3
    pos = 2  # position counting back from the end; even positions expect 'a', odd expect 'b'
    while idx >= 0:
        expected = a if pos % 2 == 0 else b
        if keys[idx] == expected:
            length += 1
            idx -= 1
            pos += 1
        else:
            break
    if length >= 6:
        return True, f"Alternating 2-step cycle (A,B,A,B,...) detected over the last {length} steps."
    return False, None


def decide(budget_tokens: int, steps: list) -> dict:
    """Main entry point. Returns {'decision': 'continue'|'halt', 'reason': str}."""

    # 1. Budget rule -- independent of everything else.
    budget_halt, budget_info = _check_budget(steps, budget_tokens)
    if budget_halt:
        return {"decision": "halt", "reason": budget_info}

    # 2. Loop rules -- independent of budget.
    if steps:
        keys = [_canonical_key(s) for s in steps]

        rep_halt, rep_reason = _check_consecutive_repeat(keys)
        if rep_halt:
            return {"decision": "halt", "reason": rep_reason}

        cyc_halt, cyc_reason = _check_alternating_cycle(keys)
        if cyc_halt:
            return {"decision": "halt", "reason": cyc_reason}

    total_so_far = budget_info if isinstance(budget_info, int) else sum(
        int(s.get("tokens_used", 0)) for s in steps
    )
    remaining = budget_tokens - total_so_far
    return {
        "decision": "continue",
        "reason": f"No 3x-in-a-row repeat or 6+ step A/B cycle detected; {remaining} tokens remain of {budget_tokens}.",
    }
