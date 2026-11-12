"""Forward opaque sensor envelopes to the hospital over mTLS.

BLE is simulated with HTTP on loopback. The relay holds its client certificate
and key, but no sensor keys. The sensor checks the hospital's receipt, because
a compromised phone cannot be trusted to report success honestly.
"""

from contextlib import asynccontextmanager
import os
from pathlib import Path
import ssl
from urllib.parse import urlsplit

import anyio
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from src.common.http_limits import BodyLimitMiddleware
from src.common.protocol import Envelope, Receipt

MAX_BODY_BYTES = 16_384
REJECTION_STATUSES = {400, 401, 403, 409, 413, 422, 429}


def validate_hospital_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except (TypeError, ValueError):
        raise ValueError("HOSPITAL_URL must be a valid HTTPS URL.") from None
    if (
        parsed.scheme != "https" or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
        or parsed.fragment or parsed.query or not parsed.path
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("HOSPITAL_URL must use HTTPS without credentials, query or fragment.")
    return value


async def _read_bounded_response(response: httpx.Response) -> bytes:
    # Do not decompress arbitrary upstream data into an unbounded buffer.
    encoding = response.headers.get("content-encoding", "identity").lower()
    if encoding not in {"", "identity"}:
        raise HTTPException(502, "Hospital returned an invalid receipt.")
    length = response.headers.get("content-length")
    if length is not None and (not length.isascii() or not length.isdigit() or len(length) > 20):
        raise HTTPException(502, "Hospital returned an invalid receipt.")
    if length is not None and int(length) > MAX_BODY_BYTES:
        raise HTTPException(502, "Hospital returned an invalid receipt.")
    if response.is_stream_consumed:
        # Mock/custom transports can supply an already-buffered response.
        result = response.content
        if len(result) > MAX_BODY_BYTES:
            raise HTTPException(502, "Hospital returned an invalid receipt.")
        return result
    result = bytearray()
    async for chunk in response.aiter_raw():
        if len(result) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(502, "Hospital returned an invalid receipt.")
        result.extend(chunk)
    return bytes(result)


async def _forward_to_hospital(client: httpx.AsyncClient, destination: str, message: Envelope) -> Receipt:
    """Forward one envelope and check the reply; the sensor checks its MAC."""
    try:
        # A total deadline also stops a peer that keeps sending tiny chunks.
        with anyio.fail_after(10.0):
            async with client.stream("POST", destination, json=message.model_dump()) as response:
                if response.status_code in REJECTION_STATUSES:
                    headers = {}
                    retry = response.headers.get("Retry-After", "")
                    if response.status_code == 429 and retry.isascii() and retry.isdigit():
                        headers["Retry-After"] = retry
                    raise HTTPException(response.status_code, "Hospital rejected the message.", headers=headers)
                if not 200 <= response.status_code < 300:
                    raise HTTPException(502, "Hospital returned an unexpected response.")
                raw = await _read_bounded_response(response)
                try:
                    receipt = Receipt.model_validate_json(raw)
                except ValidationError:
                    raise HTTPException(502, "Hospital returned an invalid receipt.") from None
                # Only the sensor has the secret required to verify the MAC.
                if receipt.sensor_id != message.sensor_id or receipt.counter != message.counter:
                    raise HTTPException(502, "Hospital returned an invalid receipt.")
                return receipt
    except (httpx.TimeoutException, TimeoutError):
        raise HTTPException(504, "Hospital did not respond in time.") from None
    except httpx.RequestError:
        raise HTTPException(502, "Hospital is not reachable.") from None


def create_app(
    *,
    hospital_url: str | None = None,
    ca_file: str | Path | None = None,
    client_cert: str | Path | None = None,
    client_key: str | Path | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    max_inflight: int = 16,
) -> FastAPI:
    """Build a relay; transport injection exists for isolated tests only."""
    destination = validate_hospital_url(
        hospital_url or os.getenv("HOSPITAL_URL", "https://localhost:8000/ingest")
    )
    if max_inflight < 1:
        raise ValueError("max_inflight must be positive.")
    tls_dir = Path(os.getenv("HOSPITAL_TLS_DIR", ".tls/mtls"))
    ca_path = Path(ca_file or tls_dir / "ca.crt")
    cert_path = Path(client_cert or tls_dir / "smartphone.crt")
    key_path = Path(client_key or tls_dir / "smartphone.key")

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if ca_path.is_file():
            context = ssl.create_default_context(cafile=str(ca_path))
        elif transport is not None:
            # A mock transport does not create TLS sockets. Keep verification on.
            context = ssl.create_default_context()
        else:
            raise RuntimeError("Hospital CA certificate missing; prepare demo certificates first.")
        if transport is None:
            context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        application.state.admission = anyio.Semaphore(max_inflight)
        async with httpx.AsyncClient(
            verify=context,
            transport=transport,
            timeout=httpx.Timeout(5.0),
            follow_redirects=False,
            trust_env=False,
            headers={"Accept-Encoding": "identity"},
            limits=httpx.Limits(max_connections=max_inflight, max_keepalive_connections=max_inflight),
        ) as client:
            application.state.hospital_client = client
            yield
            application.state.hospital_client = None

    application = FastAPI(title="Smartphone relay", lifespan=lifespan)
    application.add_middleware(BodyLimitMiddleware, max_body_bytes=MAX_BODY_BYTES)

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "Invalid sensor envelope."})

    @application.get("/health")
    async def health():
        return {"status": "ok", "component": "smartphone"}

    @application.post("/receive_ble_data", response_model=Receipt)
    async def receive_ble_data(message: Envelope, request: Request):
        """Admit one request, forward it, and always release its capacity slot."""
        client = getattr(request.app.state, "hospital_client", None)
        if client is None:
            raise HTTPException(503, "Smartphone relay is not ready.")
        admission = request.app.state.admission
        try:
            admission.acquire_nowait()
        except anyio.WouldBlock:
            raise HTTPException(503, "Smartphone relay is busy.") from None
        try:
            return await _forward_to_hospital(client, destination, message)
        finally:
            admission.release()

    return application


app = create_app()
