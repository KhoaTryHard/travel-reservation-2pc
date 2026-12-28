"""Chạy từng đợt tải ở chế độ nền và lưu kết quả của 20 đợt gần nhất."""

import copy
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from travel2pc.shared.contracts import ApiError


class LoadManager:
    def __init__(self, book: Callable[[dict], dict]) -> None:
        self.book = book
        self.loads: dict[str, dict] = {}
        self.load_lock = threading.Lock()
        self.active_load: str | None = None

    def start_load(self, data: dict) -> dict:
        count, workers = data.get('count', 10), data.get('workers', 4)
        if type(count) is not int or not 1 <= count <= 50:
            raise ApiError(400, 'invalid_input', 'count must be an integer, 1..50')
        if type(workers) is not int or not 1 <= workers <= 8:
            raise ApiError(400, 'invalid_input', 'workers must be an integer, 1..8')
        with self.load_lock:
            if self.active_load is not None:
                raise ApiError(409, 'load_busy', 'A load run is already active')
            while len(self.loads) >= 20:
                del self.loads[next(iter(self.loads))]
            run_id = secrets.token_hex(16)
            self.loads[run_id] = {
                'run_id': run_id,
                'state': 'running',
                'count': count,
                'workers': workers,
                'processed': 0,
                'results': [],
            }
            self.active_load = run_id
        threading.Thread(target=self._run_load, args=(run_id, count, workers), daemon=True).start()
        return {'run_id': run_id}

    def _run_load(self, run_id: str, count: int, workers: int) -> None:
        def one(index: int) -> None:
            token = f'load:{run_id}:{index}'
            try:
                result = {
                    'token': token,
                    'result': self.book({'token': token, 'airline': 'DEFAULT', 'hotel': 'DEFAULT'}),
                }
            except ApiError as exc:
                result = {'token': token, **exc.body()}
            except Exception:
                # Vẫn ghi nhận tiến độ khi chưa biết quyết định cuối của giao dịch.
                result = {
                    'token': token,
                    'outcome_unknown': True,
                    'error': {'code': 'internal_error', 'message': 'Load request failed'},
                }
            with self.load_lock:
                self.loads[run_id]['results'].append(result)
                self.loads[run_id]['processed'] += 1

        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(one, range(count)))
        finally:
            with self.load_lock:
                self.loads[run_id]['state'] = 'complete'
                self.active_load = None

    def load_status(self, run_id: str) -> dict:
        with self.load_lock:
            if run_id not in self.loads:
                raise ApiError(404, 'not_found', 'Unknown load run')
            return copy.deepcopy(self.loads[run_id])
