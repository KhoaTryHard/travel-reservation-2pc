"""Gửi và nhận dữ liệu JSON qua HTTP giữa máy khách và các dịch vụ."""

import json
import os
import socket
from http.client import HTTPException
from http.server import ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import Request, urlopen

from .contracts import UpstreamError


class LoopbackHTTPServer(ThreadingHTTPServer):
    # Windows cho phép hai listener cùng cổng nếu cả hai bật SO_REUSEADDR.
    allow_reuse_address = os.name != 'nt'


class RpcError(Exception):
    pass


def _request(url: str, action: str, data: dict, timeout: float) -> dict:
    request = Request(
        url + '/' + action, json.dumps(data).encode(), {'Content-Type': 'application/json'}
    )
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def rpc(url: str, action: str, data: dict | None = None, timeout: float = 2) -> dict:
    """RPC cho tiến trình nghiệp vụ và CLI, giữ lỗi gốc khi mất kết nối."""
    try:
        result = _request(url, action, data or {}, timeout)
    except (OSError, ValueError, HTTPException) as exc:
        raise RpcError(str(exc)) from exc
    if not isinstance(result, dict):
        raise RpcError('RPC response must be an object')
    if 'error' in result:
        raise RpcError(result['error'])
    return result


def rpc_transport(url: str, action: str, data: dict, timeout: float) -> dict:
    """Phân biệt timeout, mất kết nối và lỗi giao thức cho dashboard."""
    try:
        result = _request(url, action, data, timeout)
    except (TimeoutError, socket.timeout) as exc:
        raise UpstreamError('timeout', str(exc)) from exc
    except URLError as exc:
        code = (
            'timeout' if isinstance(exc.reason, (TimeoutError, socket.timeout)) else 'unavailable'
        )
        raise UpstreamError(code, str(exc.reason)) from exc
    except (OSError, ValueError, HTTPException) as exc:
        raise UpstreamError('protocol_error', str(exc)) from exc
    if not isinstance(result, dict):
        raise UpstreamError('protocol_error', 'RPC response must be an object')
    if 'error' in result:
        raise UpstreamError('rpc_error', str(result['error']))
    return result
