"""Thread-safe bounded ring buffer for recent DLP-redacted turbine evaluations."""

from __future__ import annotations

from collections import deque
from threading import Lock

from app.schemas import HistorySummaryResponse, TurbineEvaluationResponse

MAX_HISTORY_ITEMS = 100


class EvaluationStore:
    """Stateless-friendly bounded in-memory telemetry ring buffer (WAF-06 zero dark data)."""

    def __init__(self, maxlen: int = MAX_HISTORY_ITEMS) -> None:
        self._maxlen = maxlen
        self._items: deque[TurbineEvaluationResponse] = deque(maxlen=maxlen)
        self._lock = Lock()

    def add(self, item: TurbineEvaluationResponse) -> None:
        with self._lock:
            self._items.appendleft(item)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def summary(self) -> HistorySummaryResponse:
        with self._lock:
            items = list(self._items)
        count = len(items)
        avg_eff = (
            round(
                sum(i.kpis.isentropic_efficiency_pct for i in items) / count,
                2,
            )
            if count > 0
            else None
        )
        critical_count = sum(1 for i in items if i.health_status == "CRITICAL")
        return HistorySummaryResponse(
            count=count,
            max_capacity=self._maxlen,
            avg_isentropic_efficiency_pct=avg_eff,
            critical_count=critical_count,
            items=items,
        )
