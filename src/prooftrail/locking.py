"""Cross-platform exclusive file lock used to prevent concurrent runs with the same run_id."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def exclusive_file_lock(
    path: Path, description: str = "resource", timeout: float = 5.0, stale_after: float = 3600.0
) -> Iterator[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    acquired = False
    while not acquired:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(f"pid={os.getpid()}\n")
            acquired = True
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except FileNotFoundError:
                continue
            if age > stale_after:
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"could not acquire lock for {description}: {path}"
                ) from None
            time.sleep(0.05)
    try:
        yield path
    finally:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
