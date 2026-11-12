"""Small bounded-body ASGI middleware shared by phone and hospital.

The body is checked before FastAPI/Pydantic parses it. This also bounds bodies
without Content-Length, including chunked HTTP requests. It is not a complete
DoS defence: the server must also limit concurrent connections.
"""

import anyio


class BodyLimitMiddleware:
    def __init__(self, app, max_body_bytes: int = 16_384, read_timeout: float = 10.0):
        if max_body_bytes < 1 or read_timeout <= 0:
            raise ValueError("Body size and timeout must be positive.")
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.read_timeout = read_timeout

    @staticmethod
    async def reject(send, status: int, detail: str):
        # Details are fixed messages, never request bodies or supplied headers.
        body = ('{"detail":"' + detail + '"}').encode("ascii")
        await send({
            "type": "http.response.start", "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = scope.get("headers", [])
        lengths = [value for name, value in headers if name.lower() == b"content-length"]
        transfer_encoded = any(name.lower() == b"transfer-encoding" for name, _ in headers)
        declared = None
        if lengths:
            # Duplicated/conflicting framing is rejected, even when values match.
            if len(lengths) != 1 or transfer_encoded or not lengths[0].isdigit():
                await self.reject(send, 400, "Invalid request framing.")
                return
            if len(lengths[0]) > 20:
                await self.reject(send, 413, "Request body too large.")
                return
            declared = int(lengths[0])
            if declared > self.max_body_bytes:
                await self.reject(send, 413, "Request body too large.")
                return

        buffered = bytearray()
        try:
            with anyio.fail_after(self.read_timeout):
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    if event["type"] != "http.request":
                        await self.reject(send, 400, "Invalid request framing.")
                        return
                    chunk = event.get("body", b"")
                    if len(buffered) + len(chunk) > self.max_body_bytes:
                        await self.reject(send, 413, "Request body too large.")
                        return
                    buffered.extend(chunk)
                    if not event.get("more_body", False):
                        break
        except TimeoutError:
            await self.reject(send, 408, "Request body timed out.")
            return

        if declared is not None and declared != len(buffered):
            await self.reject(send, 400, "Invalid request framing.")
            return

        delivered = False

        async def limited_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(buffered), "more_body": False}
            return await receive()

        # No rejection can happen after the application starts its response.
        await self.app(scope, limited_receive, send)
