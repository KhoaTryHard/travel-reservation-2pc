"""Chạy dashboard cùng ba node 2PC trên loopback. Restart dùng lại SQLite."""

import argparse
import hashlib
import os
import signal
import sys
from datetime import datetime
from pathlib import Path

from travel2pc.dashboard.api import DashboardAPI
from travel2pc.dashboard.http_server import create_http_server
from travel2pc.lifecycle.manager import ProcessManager
from travel2pc.shared.config import NAMES, START_ORDER
from travel2pc.shared.contracts import LifecycleError

ROOT = Path(__file__).resolve().parent


def build_manager(args):
    ports = {name: args.base_port + i for i, name in enumerate(NAMES)}
    data_dir = ROOT / (args.data_dir or 'data')
    log_dir = ROOT / (args.log_dir or 'logs')
    if args.fresh:
        run = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        data_dir, log_dir = data_dir / run, log_dir / run
        # Không bao giờ mở lại hay xóa DB của lượt cũ khi yêu cầu lượt mới.
        data_dir.mkdir(parents=True, exist_ok=False)
        if log_dir != data_dir:
            log_dir.mkdir(parents=True, exist_ok=False)
    return ProcessManager(root=ROOT, ports=ports, data_dir=data_dir, log_dir=log_dir)


def announce(message: str) -> None:
    """Lỗi ghi ra terminal (pipe đóng, bảng mã cũ) không được ngắt vòng đời cụm."""
    try:
        print(message, flush=True)
    except (OSError, ValueError):  # ValueError bao gồm UnicodeEncodeError và stream đã đóng
        pass


def autostart(manager, stopping=lambda: False) -> None:
    manager.check_ports()
    for name in START_ORDER:
        if stopping():
            return
        manager.control(name, 'start')
        announce(f'[dashboard] {name}: đã chạy')


def force_utf8_output() -> None:
    # Khi stdout bị chuyển hướng ra tệp/pipe, Windows dùng bảng mã cp1252 và print tiếng Việt sẽ lỗi.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass


def main() -> int:
    force_utf8_output()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--port', type=int, default=8080, help='cổng dashboard (mặc định 8080)')
    parser.add_argument(
        '--base-port',
        type=int,
        default=8000,
        help='cổng Coordinator; Airline = +1, Hotel = +2 (mặc định 8000)',
    )
    parser.add_argument('--data-dir', help='thư mục chứa ba SQLite DB (mặc định: data/)')
    parser.add_argument('--log-dir', help='thư mục log từng dịch vụ (mặc định: logs/)')
    parser.add_argument(
        '--fresh',
        '--reset',
        action='store_true',
        help='tạo lượt demo mới trong hai thư mục con riêng, giữ nguyên DB và log cũ',
    )
    parser.add_argument(
        '--no-autostart', action='store_true', help='không tự chạy ba dịch vụ khi khởi động'
    )
    args = parser.parse_args()

    if not 0 <= args.port <= 65535 or not 1 <= args.base_port <= 65533:
        parser.error('Cổng không hợp lệ. --base-port phải nằm trong khoảng 1–65533.')
    if args.port in range(args.base_port, args.base_port + 3):
        parser.error('Cổng dashboard phải khác ba cổng dịch vụ.')

    # Chỉ đánh dấu. Ctrl+C lặp lại không thể ngắt Popen hay close_all giữa chừng.
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for sig_name in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            signal.signal(sig, stop)
    try:
        with build_manager(args) as manager:
            api = DashboardAPI(manager.urls, manager=manager)
            try:
                # Cùng DB giữ yêu cầu để retry khi restart. Lượt mới dùng bản lưu web riêng.
                path = os.path.normcase(str(manager.data_dir.resolve()))
                data_id = hashlib.sha256(path.encode()).hexdigest()
                server = create_http_server(
                    api, args.port, static_dir=ROOT / 'web', data_id=data_id
                )
            except OSError as exc:
                print(
                    f'[dashboard] Không mở được cổng {args.port}. Dừng dashboard cũ hoặc đổi --port. {exc}',
                    file=sys.stderr,
                )
                return 1
            try:
                announce(f'[dashboard] DB: {manager.data_dir}\n[dashboard] Log: {manager.log_dir}')
                if not args.no_autostart:
                    autostart(manager, lambda: stopping)
                if not stopping:
                    announce(f'Dashboard: http://127.0.0.1:{server.server_port}')
                server.timeout = 0.2
                while not stopping:
                    server.handle_request()
            finally:
                server.server_close()
                announce('[dashboard] Đang dừng các dịch vụ (giữ nguyên DB)…')
    except (OSError, LifecycleError) as exc:
        print(f'[dashboard] {exc}', file=sys.stderr)
        return 1
    announce('[dashboard] Đã dừng và giải phóng các cổng.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
