"""Rate limiter simples em memória (janela deslizante) para proteção de login."""

from __future__ import annotations

import time
from collections import deque

from fastapi import HTTPException, status

from app.config import settings

_MAX_TRACKED_KEYS = 10_000


class LoginRateLimiter:
    """Controla tentativas de login falhas por IP e por (IP, username)."""

    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = {}

    def _prune(self, key: str, now: float, window: int) -> deque[float]:
        bucket = self._attempts.get(key)
        if bucket is None:
            return deque()
        cutoff = now - window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            self._attempts.pop(key, None)
        return bucket

    def _evict_if_full(self) -> None:
        if len(self._attempts) >= _MAX_TRACKED_KEYS:
            self._attempts.clear()

    def check(self, client_ip: str, username: str) -> None:
        """Lança 429 se o limite de tentativas falhas foi atingido."""
        max_attempts = settings.LOGIN_RATE_LIMIT_ATTEMPTS
        window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
        now = time.monotonic()

        keys = [f"ip:{client_ip}", f"user:{client_ip}:{username.strip().lower()}"]
        for key in keys:
            bucket = self._prune(key, now, window)
            # Limite por IP puro é 3x o limite por (IP, username) para tolerar NAT/escritórios
            limit = max_attempts * 3 if key.startswith("ip:") else max_attempts
            if len(bucket) >= limit:
                retry_after = max(1, int(window - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Muitas tentativas de login. Aguarde alguns minutos e tente novamente.",
                    headers={"Retry-After": str(retry_after)},
                )

    def record_failure(self, client_ip: str, username: str) -> None:
        now = time.monotonic()
        self._evict_if_full()
        for key in (f"ip:{client_ip}", f"user:{client_ip}:{username.strip().lower()}"):
            bucket = self._attempts.setdefault(key, deque())
            bucket.append(now)

    def clear_user(self, client_ip: str, username: str) -> None:
        self._attempts.pop(f"user:{client_ip}:{username.strip().lower()}", None)

    def reset(self) -> None:
        """Limpa todo o estado (usado em testes)."""
        self._attempts.clear()


login_rate_limiter = LoginRateLimiter()
