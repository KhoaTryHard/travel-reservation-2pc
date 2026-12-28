"""Persistent exclusive resource locks and tentative reservations.
PREPARED survives restart. No participant timeout may unilaterally abort it.
"""

from pathlib import Path

from travel2pc.shared.database import EVENTS, db, event
from travel2pc.shared.rpc import RpcError, rpc

from . import inventory


class Participant:
    def __init__(self, path: str | Path, capacity: int = 5) -> None:
        self.path = path
        with db(path) as c:
            c.execute(EVENTS)
            c.execute(
                "CREATE TABLE IF NOT EXISTS inventory(resource TEXT PRIMARY KEY, available INTEGER CHECK(available>=0))"  # tính nhất quán
            )
            c.execute(
                "CREATE TABLE IF NOT EXISTS reservations(tx TEXT PRIMARY KEY, resource TEXT, state TEXT)"
            )
            c.execute(
                "CREATE TABLE IF NOT EXISTS locks(resource TEXT PRIMARY KEY, tx TEXT UNIQUE)"
            )  # tinh nhất quán: 1 resource chỉ có thể bị khóa bởi 1 tx, 1 tx chỉ có thể giữ 1 resource
            c.execute(
                "INSERT OR IGNORE INTO inventory VALUES (?,?)", ("DEFAULT", capacity)
            )

    def prepared_transactions(self) -> set[str]:
        """READY trong 2PC tương ứng với PREPARED trên đĩa."""
        with db(self.path) as c:
            return {
                row["tx"]
                for row in c.execute(
                    "SELECT tx FROM reservations WHERE state='PREPARED'"
                )
            }

    def recover(self, coordinator: str, pending: set[str]) -> set[str]:
        """Hỏi quyết định cho các tx còn dở lúc restart. Không giữ SQLite khi gọi RPC."""
        for tx in pending & self.prepared_transactions():
            try:
                reply = rpc(coordinator, "status", {"tx": tx})
            except RpcError:
                continue
            if reply.get("tx") != tx:
                continue
            # ACTIVE, PREPARING hay mất kết nối đều chưa cho phép nhả khóa.
            if reply.get("state") == "COMMITTED":
                self.commit(tx)
            elif reply.get("state") == "ABORTED":
                self.abort(tx)
        # Replay từ Coordinator có thể đã hoàn tất song song với truy vấn.
        return pending & self.prepared_transactions()

    # xử lý các yêu cầu từ coordinator
    def handle(self, action: str, d: dict) -> dict:
        if action == "snapshot":
            with db(self.path) as c:
                return {
                    t: [dict(r) for r in c.execute("SELECT * FROM " + t)]
                    for t in ["inventory", "reservations", "locks", "events"]
                }
        tx = d.get("tx")
        if not isinstance(tx, str) or not tx or len(tx) > 128:
            raise ValueError("tx is required")
        if action not in ("prepare", "commit", "abort", "status"):
            raise ValueError("Unknown participant action")

        if action == "prepare":
            return self.prepare(tx, d.get("resource", "DEFAULT"))
        if action == "commit":
            return self.commit(tx)
        if action == "abort":
            return self.abort(tx)
        with db(self.path) as c:
            old = c.execute(
                "SELECT state FROM reservations WHERE tx=?", (tx,)
            ).fetchone()
            return {"state": old["state"] if old else "UNKNOWN"}

    def prepare(self, tx: str, resource: str) -> dict:
        """Ghi khóa và PREPARED cùng lúc, trước khi trả phiếu YES."""
        with db(self.path) as c:
            old = c.execute("SELECT * FROM reservations WHERE tx=?", (tx,)).fetchone()
            if not isinstance(resource, str) or not resource or len(resource) > 128:
                raise ValueError("Invalid resource")
            if old:
                if old["resource"] not in (None, resource):
                    raise ValueError("tx reused with different resource")
                return {
                    "state": old["state"],
                    "vote": old["state"] in ("PREPARED", "COMMITTED"),
                }

            state = "PREPARED" if inventory.can_reserve(c, resource) else "ABORTED"
            c.execute("INSERT INTO reservations VALUES (?,?,?)", (tx, resource, state))
            if state == "PREPARED":
                inventory.lock(c, resource, tx)  # giữ khóa cho đến khi COMMIT hay ABORT
            event(c, tx, state)
            return {"state": state, "vote": state == "PREPARED"}

    def commit(self, tx: str) -> dict:
        return self._finalize(tx, "COMMITTED")

    def abort(self, tx: str) -> dict:
        return self._finalize(tx, "ABORTED")

    # phía RM trả ACk về
    def _finalize(self, tx: str, target: str) -> dict:
        """Replay cùng quyết định chỉ trả ACK, không trừ tồn lần nữa."""
        with db(self.path) as c:
            old = c.execute("SELECT * FROM reservations WHERE tx=?", (tx,)).fetchone()
            if old and old["state"] in ("COMMITTED", "ABORTED"):
                if old["state"] != target:
                    raise ValueError("Conflicting final decision")
                return {"state": target}
            if target == "COMMITTED":
                if not old or old["state"] != "PREPARED":
                    raise ValueError("Commit requires PREPARED")
                inventory.consume(c, old["resource"])
                c.execute("UPDATE reservations SET state=? WHERE tx=?", (target, tx))
            elif old:
                c.execute("UPDATE reservations SET state=? WHERE tx=?", (target, tx))
            else:
                # Tombstone prevents a delayed PREPARE from resurrecting an aborted tx.
                c.execute("INSERT INTO reservations VALUES (?,NULL,?)", (tx, target))
            inventory.release(c, tx)
            event(c, tx, target)
            return {"state": target}
