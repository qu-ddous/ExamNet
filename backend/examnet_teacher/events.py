"""Thread-safe internal event bus for publishing sanitized Teacher UI events."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass(frozen=True)
class DomainEvent:
    event_type: str
    payload: dict[str, Any]
    occurred_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "occurred_at": self.occurred_at,
            "payload": self.payload,
        }


class EventBus:
    """Thread-safe pub/sub bus bridging TCP worker threads to the FastAPI WebSocket."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[DomainEvent]] = set()
        self._recent_events: list[dict[str, Any]] = []
        self._max_recent = 100
        self._callbacks: list[Callable[[DomainEvent], None]] = []

    def subscribe(self) -> queue.Queue[DomainEvent]:
        q: queue.Queue[DomainEvent] = queue.Queue(maxsize=256)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[DomainEvent]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def add_callback(self, cb: Callable[[DomainEvent], None]) -> None:
        with self._lock:
            self._callbacks.append(cb)

    def publish(self, event_type: str, payload: dict[str, Any]) -> DomainEvent:
        event = DomainEvent(event_type=event_type, payload=payload)
        with self._lock:
            self._recent_events.insert(0, event.to_dict())
            if len(self._recent_events) > self._max_recent:
                self._recent_events.pop()
            subscribers = list(self._subscribers)
            callbacks = list(self._callbacks)

        for q in subscribers:
            try:
                q.put_nowait(event)
            except queue.Full:
                pass

        for cb in callbacks:
            try:
                cb(event)
            except Exception:
                pass

        return event

    def recent(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._recent_events[:limit])
