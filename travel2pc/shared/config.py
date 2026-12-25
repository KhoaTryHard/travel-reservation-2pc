"""Cấu hình cố định của ba node trên cùng máy."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HOST = '127.0.0.1'
NAMES = ('coordinator', 'airline', 'hotel')
START_ORDER = ('airline', 'hotel', 'coordinator')
ACTIONS = ('start', 'stop', 'restart')
# name -> (server.py role, default port, database file inside the data directory)
SERVICES = {
    'coordinator': ('coordinator', 8000, 'coordinator.db'),
    'airline': ('participant', 8001, 'airline.db'),
    'hotel': ('participant', 8002, 'hotel.db'),
}

DEFAULT_URLS = {name: f'http://{HOST}:{SERVICES[name][1]}' for name in NAMES}
FAULT_POINTS = {
    'coordinator': ('after_votes', 'after_decision', 'after_ack_airline'),
    'airline': ('before_prepare', 'after_prepare', 'before_commit', 'after_commit'),
    'hotel': ('before_prepare', 'after_prepare', 'before_commit', 'after_commit'),
}
