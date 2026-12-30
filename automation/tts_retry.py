"""Bounded retries for transient Microsoft Edge-TTS disconnects."""
from __future__ import annotations

import asyncio
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")
TTS_ATTEMPTS = 3
TTS_BACKOFF_S = (1.0, 2.0)


def is_transient_tts_error(exc: BaseException) -> bool:
    names = {c.__name__ for c in type(exc).__mro__}
    transient_names = {
        "ConnectionClosedBeforeAudio",
        "IncompleteAudio",
        "NoAudioReceived",
        "WebSocketError",
        "ClientConnectionError",
        "ClientPayloadError",
        "ServerTimeoutError",
    }
    if names & transient_names:
        return True
    if isinstance(exc, (ConnectionError, TimeoutError, asyncio.TimeoutError)):
        return True
    status = getattr(exc, "status", None)
    if "ClientResponseError" in names and isinstance(status, int):
        return status == 429 or 500 <= status < 600
    return False


async def with_tts_retry(operation: Callable[[], Awaitable[T]]) -> T:
    """Run at most three complete synthesis attempts, each starting from a clean state."""
    for attempt in range(1, TTS_ATTEMPTS + 1):
        try:
            return await operation()
        except Exception as exc:
            if attempt >= TTS_ATTEMPTS or not is_transient_tts_error(exc):
                raise
            delay = TTS_BACKOFF_S[attempt - 1]
            print(
                f"[edge-tts] {type(exc).__name__}: attempt {attempt}/{TTS_ATTEMPTS} failed; "
                f"retrying in {delay:.0f}s"
            )
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")
