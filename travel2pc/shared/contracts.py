"""Kiểu dữ liệu và lỗi dùng chung giữa API và bộ quản lý tiến trình."""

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
    """API trả mã HTTP, mã lỗi và thông báo khi lệnh điều khiển thất bại."""


class LifecycleManager(Protocol):
    def snapshot(self) -> dict[str, dict]: ...

    def control(self, name: str, action: str) -> dict: ...
