"""Booking qua hai RPC, giữ danh tính retry khi mất phản hồi."""

from travel2pc.shared.rpc import RpcError, rpc


# Gọi RPC 'begin' và 'end' để đặt vé máy bay và khách sạn. Giữ danh tính retry khi mất phản hồi.
def book(
    url: str, token: str, airline: str = "DEFAULT", hotel: str = "DEFAULT"
) -> dict:
    """Keep the retry identity even when either RPC response is lost."""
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
