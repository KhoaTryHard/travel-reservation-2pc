"""Cấp cổng riêng cho các dịch vụ trong từng lần kiểm thử."""

import socket
from contextlib import ExitStack

from travel2pc.shared.config import NAMES


def service_ports() -> dict[str, int]:
    # Giữ các cổng đã cấp để hệ điều hành không chọn trùng cổng.
    with ExitStack() as stack:
        ports = {}
        for name in NAMES:
            sock = stack.enter_context(socket.socket())
            sock.bind(('127.0.0.1', 0))
            ports[name] = sock.getsockname()[1]
        return ports
