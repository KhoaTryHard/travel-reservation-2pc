"""Demo 2PC có kiểm chứng. Mặc định sử dụng cơ sở dữ liệu tạm."""

import argparse
import json
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

from run_dashboard import force_utf8_output
from travel2pc.dashboard.api import DashboardAPI
from travel2pc.dashboard.http_server import create_http_server
from travel2pc.lifecycle.manager import ProcessManager, server_python
from travel2pc.shared.config import NAMES, PROJECT_ROOT, START_ORDER
from travel2pc.shared.rpc import rpc


def settled(urls, tx, state, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = rpc(urls['coordinator'], 'status', {'tx': tx})
        if result['complete']:
            assert result['state'] == state, result
            for name in ('airline', 'hotel'):
                assert rpc(urls[name], 'status', {'tx': tx})['state'] == state
                assert not any(lock['tx'] == tx for lock in rpc(urls[name], 'snapshot')['locks'])
            return result
        time.sleep(0.1)
    raise AssertionError(f'{tx}: still waiting for ACK; outcome is not verified')


def inventory(urls):
    return {
        name: rpc(urls[name], 'snapshot')['inventory'][0]['available']
        for name in ('airline', 'hotel')
    }


def check_participants(manager):
    """Kiểm tra đặt chỗ, gửi lại cùng mã yêu cầu và khởi động lại Hotel."""
    urls = manager.urls
    before = inventory(urls)
    token = 'demo-' + str(uuid.uuid4())
    payload = {'token': token, 'airline': 'DEFAULT', 'hotel': 'DEFAULT'}
    begun = rpc(urls['coordinator'], 'begin', payload)
    rpc(urls['coordinator'], 'end', {'tx': begun['tx']})
    settled(urls, begun['tx'], 'COMMITTED')
    expected = {name: value - 1 for name, value in before.items()}
    assert inventory(urls) == expected
    print('PASS: 2PC COMMITTED, ACK 2/2, tồn giảm đúng một đơn vị mỗi RM')
    duplicate = rpc(urls['coordinator'], 'begin', payload)
    assert duplicate['tx'] == begun['tx']
    rpc(urls['coordinator'], 'end', {'tx': duplicate['tx']})
    assert inventory(urls) == expected
    print('PASS: retry cùng token giữ nguyên tx và tồn kho')
    manager.control('hotel', 'restart')
    assert inventory(urls) == expected
    print('PASS: restart Hotel giữ dữ liệu và giải phóng cổng/log đúng cách')
    return expected


def check_retry(request, urls, expected):
    token = 'api-' + str(uuid.uuid4())
    booking = book_combo(request, token)
    settled(urls, booking['tx'], 'COMMITTED')
    expected = {name: value - 1 for name, value in expected.items()}
    assert inventory(urls) == expected
    command = [
        server_python(),
        str(PROJECT_ROOT / 'client.py'),
        'book',
        '--url',
        urls['coordinator'],
        '--token',
        token,
    ]
    retry = subprocess.run(command, capture_output=True, text=True, timeout=40, check=True)
    assert json.loads(retry.stdout)['tx'] == booking['tx']
    assert inventory(urls) == expected
    print('PASS: API booking và CLI retry cùng token không đặt trùng')
    return expected


def check_crash(request, manager, expected):
    urls = manager.urls
    request('/api/faults', {'service': 'hotel', 'point': 'after_prepare', 'mode': 'crash'})
    aborted = book_combo(request, 'fault-' + str(uuid.uuid4()))
    assert aborted['state'] == 'ABORTED'
    manager.control('hotel', 'start')
    settled(urls, aborted['tx'], 'ABORTED')
    assert inventory(urls) == expected
    print('PASS: Hotel crash sau PREPARED, restart và phục hồi ABORT giữ nguyên tồn')


def check_timeout(request, urls, expected):
    request(
        '/api/faults',
        {'service': 'hotel', 'point': 'before_prepare', 'mode': 'delay', 'seconds': 3},
    )
    timeout = book_combo(request, 'timeout-' + str(uuid.uuid4()))
    settled(urls, timeout['tx'], 'ABORTED')
    time.sleep(1.3)  # Đợi prepare đến muộn sau khi RPC hết hạn ở giây thứ 2.
    settled(urls, timeout['tx'], 'ABORTED')
    assert inventory(urls) == expected
    print('PASS: timeout khi prepare, không tạo lại khóa hoặc trừ tồn')


def check_load(request, urls, expected):
    run_id = request('/api/load', {'count': 3, 'workers': 2})['run_id']
    deadline = time.monotonic() + 40
    while True:
        load = request('/api/load/' + run_id)
        if load['state'] == 'complete':
            break
        if time.monotonic() >= deadline:
            raise AssertionError('Load chưa hoàn tất; không kết luận thành công')
        time.sleep(0.1)
    assert len(load['results']) == 3
    committed = 0
    for row in load['results']:
        result = row.get('result')
        assert result and result['state'] in ('COMMITTED', 'ABORTED'), row
        settled(urls, result['tx'], result['state'])
        committed += result['state'] == 'COMMITTED'
    assert inventory(urls) == {name: value - committed for name, value in expected.items()}
    print(f'PASS: load 3/2, {committed} COMMITTED, tồn đối chiếu khớp')


def book_combo(request, token):
    return request('/api/bookings', {'token': token, 'airline': 'DEFAULT', 'hotel': 'DEFAULT'})


def team_scenarios(manager, port, expected):
    urls = manager.urls
    api = DashboardAPI(urls, manager=manager)
    server = create_http_server(api, port=port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'

    def request(path, data=None):
        body = None if data is None else json.dumps(data).encode()
        headers = {'Content-Type': 'application/json'}
        if data is not None:
            headers['X-Session-Token'] = session
        with urlopen(Request(base + path, data=body, headers=headers), timeout=35) as response:
            return json.load(response)

    try:
        session = request('/api/session')['session_token']
        expected = check_retry(request, urls, expected)
        check_crash(request, manager, expected)
        check_timeout(request, urls, expected)
        check_load(request, urls, expected)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def main(argv=None):
    force_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--participant-only', action='store_true', help='Chỉ chạy demo Resource Manager của Hữu'
    )
    parser.add_argument(
        '--base-port', type=int, default=8000, help='Cổng Coordinator, hai RM dùng +1 và +2'
    )
    parser.add_argument('--port', type=int, default=8080, help='Cổng HTTP cho demo nhóm')
    parser.add_argument('--data-dir', help='Thư mục DB riêng để giữ kết quả sau demo')
    args = parser.parse_args(argv)
    if not __debug__:
        parser.error('Cần chạy Python không có -O để kiểm chứng kết quả demo.')
    ports = {name: args.base_port + i for i, name in enumerate(NAMES)}
    with tempfile.TemporaryDirectory(prefix='htpt-demo-') as temporary:
        with ProcessManager(
            ports=ports,
            data_dir=args.data_dir or Path(temporary) / 'data',
            log_dir=Path(temporary) / 'logs',
        ) as manager:
            for name in START_ORDER:
                manager.control(name, 'start')
            expected = check_participants(manager)
            if not args.participant_only:
                team_scenarios(manager, args.port, expected)
    print('PASS: Đã kiểm tra xong và dừng các tiến trình của demo.')


if __name__ == '__main__':
    main()
