"""Price table for the cost-per-query metric (USD per 1M tokens).

Token counts are the ones the endpoint reports in each response's `usage` block (prompt_tokens,
completion_tokens). Only when a server sends no usage block (and in the offline simulator) are they
estimated from text length; every result says which (`tokens_measured`).

The course server is provided by the university and is not billed per token, so the actual money
spent on the evaluation runs is zero. To give the cost metric a meaning, the default profile prices
the measured tokens at a public list price for the same model (Qwen3-8B). Choose another profile with
PRICE_PROFILE, or set PRICE_PER_M_INPUT and PRICE_PER_M_OUTPUT to use your own rates ("custom").
"""
import os

PRICES = {
    "openrouter-qwen3-8b": {
        "input": 0.117, "output": 0.455, "checked": "2026-11-26",
        "source": "OpenRouter list price for qwen/qwen3-8b, as shown by the Bifrost LLM cost calculator",
        "url": "https://www.getmaxim.ai/bifrost/llm-cost-calculator/provider/openrouter/model/qwen3-8b",
    },
    "course-server": {
        "input": 0.0, "output": 0.0, "checked": "2026-11-26",
        "source": "IIT Kharagpur course server (Qwen/Qwen3-8B on the group VM): provided by the university, no per-token charge",
        "url": "",
    },
}
DEFAULT_PROFILE = "openrouter-qwen3-8b"


def price_for(settings=None):
    """{"name", "input", "output", "source", ...} for the active profile; custom env rates win."""
    if os.getenv("PRICE_PER_M_INPUT") or os.getenv("PRICE_PER_M_OUTPUT"):
        return {"name": "custom", "input": float(os.getenv("PRICE_PER_M_INPUT") or 0), "output": float(os.getenv("PRICE_PER_M_OUTPUT") or 0),
                "source": "PRICE_PER_M_INPUT / PRICE_PER_M_OUTPUT environment variables", "checked": "", "url": ""}
    name = (getattr(settings, "price_profile", "") or DEFAULT_PROFILE) if settings is not None else DEFAULT_PROFILE
    if name not in PRICES:
        name = DEFAULT_PROFILE
    return {"name": name, **PRICES[name]}


def cost_usd(tokens_in, tokens_out, settings=None):
    p = price_for(settings)
    return round(tokens_in / 1e6 * p["input"] + tokens_out / 1e6 * p["output"], 6)
