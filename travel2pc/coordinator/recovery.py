"""Phục hồi từ quyết định bền vững và phát lại cho RM thiếu ACK."""

import json
from pathlib import Path
from sqlite3 import Connection
from typing import Callable

from travel2pc.shared.database import db, event
from travel2pc.shared.rpc import RpcError, rpc


# hủy các giao dịch chưa có quyết định bền vững (ACTIVE, PREPARING) sang ABORTED
def abort_undecided(connection: Connection) -> None:
    """Chỉ gọi lúc khởi động, trước khi nhận RPC mới."""
    rows = connection.execute(
        "SELECT tx FROM transactions WHERE state IN ('ACTIVE','PREPARING')"
    ).fetchall()
    for row in rows:
        connection.execute(
            "UPDATE transactions SET state='ABORTED' WHERE tx=?", (row[0],)
        )
        event(connection, row[0], "ABORTED")


# coordinator gửi commit or abort, nhận phản hồi và lưu ACK
def deliver_decision(
    path: Path, participants: dict[str, str], result: dict, hook: Callable[[str], None]
) -> None:
    """Chỉ ghi ACK khi RM trả đúng quyết định đã lưu trên đĩa."""
    tx = result["tx"]
    action = "commit" if result["state"] == "COMMITTED" else "abort"
    for name, url in participants.items():
        if name in result["ack"]:
            continue
        try:
            reply = rpc(url, action, {"tx": tx})
        except RpcError:
            continue
        if reply["state"] != result["state"]:
            continue
        result["ack"].append(name)
        with db(path) as c:
            c.execute(
                "UPDATE transactions SET ack=? WHERE tx=?",
                (json.dumps(result["ack"]), tx),
            )
        hook("after_ack_" + name)
