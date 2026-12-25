"""Hợp đồng giữa API và bộ quản lý tiến trình."""

from typing import Any, Protocol


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.extra = status, code, extra

    def body(self) -> dict:
        return {'error': {'code': self.code, 'message': str(self)}, **self.extra}


class UpstreamError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class LifecycleError(ApiError):
    """Expected manager failure; status/code/message cross the HTTP boundary."""


class LifecycleManager(Protocol):
    def snapshot(self) -> dict[str, dict]: ...

    def control(self, name: str, action: str) -> dict: ...
