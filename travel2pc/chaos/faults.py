"""Mô phỏng lỗi một lần tại điểm đã chọn bằng cách dừng hoặc làm chậm tiến trình."""

import os
import threading
import time

from travel2pc.shared.config import FAULT_POINTS

POINTS = frozenset(point for points in FAULT_POINTS.values() for point in points)


class FaultInjector:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        self._pending: dict[str, dict] = {}
        self._lock = threading.Lock()

    # Mỗi điểm chỉ lưu một lỗi. Lần cấu hình sau thay thế lần trước.
    def arm(self, data: dict) -> dict:
        if not self.enabled:
            raise ValueError("Chaos disabled")
        point = data.get("point")
        if (
            not isinstance(point, str)
            or point not in POINTS
            or data.get("mode") not in ("crash", "delay")
        ):
            raise ValueError("Invalid fault")
        if not 0 <= data.get("seconds", 3) <= 30:
            raise ValueError("Delay must be 0..30 seconds")
        with self._lock:
            self._pending[point] = data
        return {"armed": point}

    # Lấy và xóa lỗi trong cùng vùng khóa để hai yêu cầu không kích hoạt lỗi hai lần.
    def trigger(self, point: str) -> None:
        with self._lock:
            fault = self._pending.pop(point, None)
        if fault:
            if fault["mode"] == "crash":
                os._exit(86)
            time.sleep(fault.get("seconds", 3))
