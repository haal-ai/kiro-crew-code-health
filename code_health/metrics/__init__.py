"""The metric registry. To add a metric: implement :class:`base.Metric`, add it here."""

from __future__ import annotations

from .ai_maintainability import AiMaintainability
from .base import FileScore, MeasureContext, Measurement, Metric
from .coverage import Coverage
from .docstrings import Docstrings
from .srp import NonSrp

REGISTRY: dict[str, Metric] = {m.id: m for m in (AiMaintainability(), Docstrings(), NonSrp(), Coverage())}

__all__ = ["REGISTRY", "FileScore", "MeasureContext", "Measurement", "Metric"]
