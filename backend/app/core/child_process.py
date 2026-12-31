"""Runs CPU-heavy work on uploaded content in a child Python process, so it cannot hold the server's interpreter while other requests wait.
At most MAX_CHILDREN run at once and one per user, and each child caps its own memory."""

import asyncio
import sys
import weakref
from collections import defaultdict
from pathlib import Path

MAX_CHILDREN = 4
CHILD_MEMORY_BYTES = 1536 * 1024 * 1024
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_LIMITS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def child_slots(user: str) -> tuple[asyncio.Semaphore, asyncio.Semaphore]:
    """One user's uploads cannot keep everyone else's waiting: hold the user's slot, then one of the shared ones."""
    loop = asyncio.get_running_loop()
    if loop not in _LIMITS:
        _LIMITS[loop] = (asyncio.Semaphore(MAX_CHILDREN), defaultdict(lambda: asyncio.Semaphore(1)))
    total, per_user = _LIMITS[loop]
    return per_user[user], total


async def run_child(module: str, args: list[str], data: bytes, timeout: float) -> tuple[int, bytes]:
    """Runs `python -m module *args` with data on stdin and returns its exit code and output; raises TimeoutError after killing it."""
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        module,
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        cwd=_BACKEND_DIR,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(data), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise
    return proc.returncode or 0, out


def limit_memory(limit: int = CHILD_MEMORY_BYTES) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
