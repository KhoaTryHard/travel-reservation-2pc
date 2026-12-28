"""Đặt vé và phòng qua hai lệnh RPC begin và end."""

from travel2pc.shared.rpc import RpcError, rpc


def book(
    url: str, token: str, airline: str = "DEFAULT", hotel: str = "DEFAULT"
) -> dict:
    """Giữ mã và nội dung yêu cầu để có thể gửi lại nếu mất phản hồi ở một trong hai bước."""
    payload = {"airline": airline, "hotel": hotel}
    tx = None
    try:
        begun = rpc(url, "begin", {"token": token, **payload}, timeout=30)
        tx = begun["tx"]
        return rpc(url, "end", {"tx": tx}, timeout=30)
    except RpcError as exc:
        return {
            "error": str(exc),
            "token": token,
            "payload": payload,
            "tx": tx,
            "outcome_unknown": True,
            "hint": "Retry using the SAME token and payload or query status; do not assume abort.",
        }
