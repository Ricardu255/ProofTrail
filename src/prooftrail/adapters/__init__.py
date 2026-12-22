"""Adapter boundary definitions and built-in adapters."""

from .base import load_adapter
from .mock import make_replay_adapter

__all__ = ["load_adapter", "make_replay_adapter"]
