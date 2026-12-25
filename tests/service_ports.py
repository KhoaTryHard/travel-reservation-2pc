"""Cấp cổng riêng cho cả cụm trong các test tích hợp."""

import socket
from contextlib import ExitStack

from travel2pc.shared.config import NAMES


def service_ports() -> dict[str, int]:
    # Keep earlier sockets bound so the OS cannot reuse a port within this set.
    with ExitStack() as stack:
        ports = {}
        for name in NAMES:
            sock = stack.enter_context(socket.socket())
            sock.bind(('127.0.0.1', 0))
            ports[name] = sock.getsockname()[1]
        return ports
