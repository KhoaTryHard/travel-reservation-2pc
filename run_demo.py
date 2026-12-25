"""Cụm RPC cho CLI. Dùng run_dashboard.py để quan sát và restart từng node."""

import time

from travel2pc.lifecycle.manager import ProcessManager
from travel2pc.shared.config import START_ORDER


def main() -> None:
    with ProcessManager() as manager:
        for name in START_ORDER:
            manager.control(name, 'start')
            print(name, manager.urls[name], flush=True)
        try:
            while all(node['state'] == 'running' for node in manager.snapshot().values()):
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
