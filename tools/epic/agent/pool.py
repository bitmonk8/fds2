"""Agent pool: pre-spawns SDK clients to move connect time off the critical path.

Each pipeline step needs a fully-configured ClaudeSDKClient (with hooks,
MCP servers, output_model schema, etc. baked in at connect time). The pool
takes fully-built AgentConfig objects, spawns clients in parallel during
warmup, and returns them by tag on demand.

Tag-based keying avoids the need to hash AgentConfig (which contains
unhashable closures in can_use_tool/hooks). The caller assigns a tag at
warmup and requests by the same tag at acquire time.

Usage:
    pool = AgentPool(events)
    await pool.warmup({"step_a": config_a, "step_b": config_b})

    client, session_dir = await pool.acquire("step_a", fallback_config=config_a)
    ... use client ...
    # caller disconnects + cleans up session_dir (same as without pool)

    await pool.shutdown()  # cleans up unused pooled clients
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING

from claude_agent_sdk import ClaudeSDKClient

if TYPE_CHECKING:
    from .config import AgentConfig
    from .events import AgentEvents

# Type alias for pool entries
_PoolEntry = tuple[ClaudeSDKClient, Path | None]


class AgentPool:
    """Pre-spawned SDK client pool, keyed by string tags."""

    # Max concurrent SDK subprocess spawns during warmup.
    # Higher values cause resource contention on Windows (Node.js init
    # competes for CPU/disk), leading to timeouts. 2 is empirically safe
    # and still halves total warmup time vs sequential.
    WARMUP_CONCURRENCY = 2

    def __init__(self, events: AgentEvents) -> None:
        self._events = events
        self._pool: dict[str, list[_PoolEntry]] = {}

    async def warmup(self, configs: dict[str, AgentConfig]) -> None:
        """Spawn clients with limited concurrency.

        Uses a semaphore to limit concurrent SDK subprocess spawns.
        Failed spawns are logged and skipped — the pool degrades gracefully
        to sync connect on acquire.
        """
        from .agent import _connect

        if not configs:
            return

        t0 = time.time()
        tags = list(configs.keys())
        sem = asyncio.Semaphore(self.WARMUP_CONCURRENCY)

        async def _spawn(tag: str) -> tuple[str, _PoolEntry | None]:
            async with sem:
                try:
                    entry = await _connect(configs[tag])
                    return tag, entry
                except BaseException as e:
                    self._events.log_message(
                        "WARNING",
                        f"Pool warmup failed for '{tag}': {type(e).__name__}: {e}",
                    )
                    return tag, None

        results = await asyncio.gather(*[_spawn(t) for t in tags], return_exceptions=True)

        hits = 0
        for r in results:
            if isinstance(r, BaseException):
                continue
            tag, entry = r
            if entry is not None:
                self._pool.setdefault(tag, []).append(entry)
                hits += 1

        dt_ms = int((time.time() - t0) * 1000)
        self._events.log_message(
            "INFO",
            f"Pool warmup: {hits}/{len(tags)} clients in {dt_ms}ms (tags: {', '.join(tags)})",
        )

    async def acquire(
        self,
        tag: str,
        fallback_config: AgentConfig | None = None,
    ) -> _PoolEntry:
        """Get a pre-spawned client for the given tag.

        Returns a (ClaudeSDKClient, session_dir) tuple. Ownership of
        session_dir transfers to the caller (caller must disconnect
        and clean up, same as with direct _connect()).

        Falls back to synchronous _connect() on pool miss.

        Raises:
            RuntimeError: If pool miss and no fallback_config provided.
        """
        entries = self._pool.get(tag)
        if entries:
            entry = entries.pop()
            self._events.log_message("DEBUG", f"Pool hit: '{tag}'")
            return entry

        # Pool miss — fall back to sync connect
        if fallback_config is not None:
            from .agent import _connect

            self._events.log_message("DEBUG", f"Pool miss: '{tag}', connecting synchronously")
            return await _connect(fallback_config)

        raise RuntimeError(f"Pool miss for tag '{tag}' and no fallback_config provided")

    async def shutdown(self) -> None:
        """Disconnect all remaining pooled clients and clean up session dirs."""
        from .config_dir import cleanup_session_config_dir

        all_entries: list[_PoolEntry] = []
        for entries in self._pool.values():
            all_entries.extend(entries)
        self._pool.clear()

        if not all_entries:
            return

        async def _cleanup(client: ClaudeSDKClient, session_dir: Path | None) -> None:
            try:
                await client.disconnect()
            except BaseException as e:
                self._events.log_message(
                    "WARNING", f"Pool shutdown disconnect error: {type(e).__name__}: {e}"
                )
            if session_dir is not None:
                cleanup_session_config_dir(session_dir)

        await asyncio.gather(
            *[_cleanup(c, sd) for c, sd in all_entries],
            return_exceptions=True,
        )
        self._events.log_message("DEBUG", f"Pool shutdown: cleaned up {len(all_entries)} clients")
