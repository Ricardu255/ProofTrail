"""Local file locks released by the OS on close, including abnormal process exit."""

from __future__ import annotations

import errno
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        # Windows permits locking a byte beyond EOF, so the file can stay empty.
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def exclusive_file_lock(
    path: Path, description: str = "resource", timeout: float = 5.0, stale_after: float = 3600.0
) -> Iterator[Path]:
    """Serialize local writers. The legacy stale_after argument no longer expires live locks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    # Keep the inode stable. Unlinking it could let waiters lock different files.
    with path.open("a+b") as handle:
        handle.seek(0)
        while True:
            try:
                _lock(handle.fileno())
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"could not acquire lock for {description}: {path}") from None
                time.sleep(min(remaining, 0.05))
        yield path
