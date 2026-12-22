"""The adapter contract lives in :mod:`prooftrail.models`; this module re-exports helpers."""

from __future__ import annotations

from ..datasets import load_adapter
from ..models import ProjectAdapter, RunContext

__all__ = ["ProjectAdapter", "RunContext", "load_adapter"]
