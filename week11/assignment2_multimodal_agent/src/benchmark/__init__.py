"""EriXNet Phase 5 benchmark: measures the cache's real effect on the
ReActAgent end-to-end (wall-clock, three modes, JSON/CSV/Markdown
reports)."""

from src.benchmark.benchmark_runner import BenchmarkRunner
from src.benchmark import metrics

__all__ = ["BenchmarkRunner", "metrics"]
