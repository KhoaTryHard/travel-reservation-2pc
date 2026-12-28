"""Mỗi dịch vụ có cơ sở dữ liệu SQLite riêng, dùng WAL và lưu sự kiện trong bảng events."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def db(path: str | Path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path, timeout=10)
    c.row_factory = sqlite3.Row  # tính bền vững
    c.execute(
        "PRAGMA journal_mode=WAL"
    )  # ghi xuống đĩa ngay lập tức, tránh mất dữ liệu khi crash (file db wal)
    c.execute(
        "PRAGMA synchronous=FULL"
    )  # đảm bảo dữ liệu được ghi vào đĩa trước khi trả kết quả
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()


def event(c: sqlite3.Connection, tx: str, state: str) -> None:
    c.execute("INSERT INTO events(tx,state) VALUES (?,?)", (tx, state))


EVENTS = "CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, tx TEXT, state TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)"
