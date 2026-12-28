"""Các lệnh tồn kho dùng chung transaction với reservation và event."""

from sqlite3 import Connection


# khóa đông thời gian PREPARE, COMMIT, ABORT để tránh race condition
def can_reserve(c: Connection, resource: str) -> bool:
    item = c.execute(
        "SELECT available FROM inventory WHERE resource=?", (resource,)
    ).fetchone()
    locked = c.execute("SELECT 1 FROM locks WHERE resource=?", (resource,)).fetchone()
    return bool(item and item[0] > 0 and not locked)


def lock(c: Connection, resource: str, tx: str) -> None:
    c.execute("INSERT INTO locks VALUES (?,?)", (resource, tx))


def consume(c: Connection, resource: str) -> None:
    c.execute(
        "UPDATE inventory SET available=available-1 WHERE resource=?", (resource,)
    )


def release(c: Connection, tx: str) -> None:
    c.execute("DELETE FROM locks WHERE tx=?", (tx,))
