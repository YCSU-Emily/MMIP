"""EriXNet Phase 5 cache: safe on-disk result cache for the 8 pipeline
tools (metadata.json + arrays.npz; NO pickle).

API:
  CacheManager(cache_dir, enabled, schema_version)
      .get(key) / .set(key, value, tool_name) / .exists(key)
      .delete(key) / .clear() / .stats()
  generate_cache_key(tool_name, arguments)  # content-based, SHA-256
  CachedToolRegistry(registry, cache)       # drop-in for the agent
"""

from src.cache.cache_key import (
    CACHE_SCHEMA_VERSION, CacheKeyError, generate_cache_key,
    hash_array, hash_file,
)
from src.cache.cache_manager import CacheManager, CacheUnsupported
from src.cache.cache_executor import (
    DEFAULT_BYPASS_TOOLS, DEFAULT_CACHED_TOOLS, CachedToolRegistry,
)

__all__ = [
    "CACHE_SCHEMA_VERSION", "CacheKeyError", "CacheManager",
    "CacheUnsupported", "CachedToolRegistry", "DEFAULT_BYPASS_TOOLS",
    "DEFAULT_CACHED_TOOLS", "generate_cache_key", "hash_array", "hash_file",
]
