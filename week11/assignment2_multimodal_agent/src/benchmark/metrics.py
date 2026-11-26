"""Benchmark math helpers (Phase 5) — pure functions, no I/O.

    Hit Rate        = hits / (hits + misses)
    Speedup         = T_no_cache / T_warm_cache
    Time Reduction  = (T_no_cache - T_warm_cache) / T_no_cache * 100%
"""

import math


def hit_rate(hits, misses):
    total = hits + misses
    if total <= 0:
        return 0.0
    return hits / total


def speedup(t_no_cache, t_warm_cache):
    if t_warm_cache is None or t_warm_cache <= 0:
        return float("inf")
    if t_no_cache is None or t_no_cache <= 0:
        return 0.0
    return t_no_cache / t_warm_cache


def time_reduction_percent(t_no_cache, t_warm_cache):
    if t_no_cache is None or t_no_cache <= 0:
        return 0.0
    if t_warm_cache is None or t_warm_cache < 0:
        return 0.0
    return (t_no_cache - t_warm_cache) / t_no_cache * 100.0


def _finite(x):
    return x is not None and not (isinstance(x, float)
                                  and (math.isnan(x) or math.isinf(x)))


def summarize(values):
    """mean/median/std/min/max/n for a list of numbers (ignores non-finite)."""
    xs = [float(v) for v in values if _finite(v)]
    if not xs:
        return {"n": 0, "mean": None, "median": None, "std": None,
                "min": None, "max": None}
    n = len(xs)
    mean = sum(xs) / n
    ordered = sorted(xs)
    mid = n // 2
    median = ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    var = sum((v - mean) ** 2 for v in xs) / n if n > 1 else 0.0
    return {"n": n, "mean": mean, "median": median,
            "std": math.sqrt(var), "min": min(xs), "max": max(xs)}
