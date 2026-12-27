import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

MB = 1024 * 1024
ROUTE_CAPS: list[tuple[str, re.Pattern, int]] = [
    ("POST", re.compile(r"^/api/v1/projects/[^/]+/bulk/process-flow/validate$"), 2 * MB),
    ("POST", re.compile(r"^/api/v1/projects/[^/]+/bulk/[^/]+/(validate|check)$"), 10 * MB),
]


def cap_for(method: str, path: str, default_cap: int) -> int:
    for m, pattern, cap in ROUTE_CAPS:
        if m == method and pattern.match(path):
            return cap
    return default_cap


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, default_cap: int) -> None:
        self.app, self.default_cap = app, default_cap

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cap = cap_for(scope["method"], scope["path"], self.default_cap)
        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length")
        if length is not None and length.isdigit() and int(length) > cap:
            return await _too_large(send)
        if cap > self.default_cap and not headers.get(b"authorization", b"").lower().startswith(b"bearer "):
            return await _refuse(send, 401, b'{"detail":"Not authenticated"}')

        chunks, seen = [], 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            body = message.get("body", b"")
            seen += len(body)
            if seen > cap:
                return await _too_large(send)
            chunks.append(body)
            if not message.get("more_body", False):
                break
        whole, chunks = b"".join(chunks), None
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": whole, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


async def _too_large(send: Send) -> None:
    await _refuse(send, 413, b'{"detail":"The request is too large."}')


async def _refuse(send: Send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
