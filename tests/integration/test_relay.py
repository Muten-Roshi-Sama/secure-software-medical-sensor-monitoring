"""Protocol relay checks; external networking is replaced by a mock hospital."""

import asyncio
import json
import time

import httpx
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.common.http_limits import BodyLimitMiddleware
from src.common.protocol import MeasurementPayload, encrypt_measurement, make_receipt
from src.smartphone.main import MAX_BODY_BYTES, create_app


@pytest.fixture
def message_and_receipt():
    key = AESGCM.generate_key(bit_length=256)
    packet = encrypt_measurement(
        key, "sensor-abc-123", 1,
        MeasurementPayload(sensor_type="heart_rate", value="76", measured_at=int(time.time())),
    )
    return packet, make_receipt(key, packet)


def phone_request(handler, *, body=None, content=None, headers=None, path="/receive_ble_data", method="POST"):
    async def run():
        app = create_app(transport=httpx.MockTransport(handler))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://phone.test") as client:
                return await client.request(method, path, json=body, content=content, headers=headers)
    return asyncio.run(run())


def test_relay_forwards_only_envelope_and_returns_actual_receipt(message_and_receipt):
    packet, receipt = message_and_receipt
    seen = []

    def hospital(request):
        seen.append(request)
        assert request.method == "POST"
        assert str(request.url) == "https://localhost:8000/ingest"
        assert json.loads(request.content) == packet.model_dump()
        assert "authorization" not in request.headers
        assert "cookie" not in request.headers
        assert "x-forwarded-for" not in request.headers
        return httpx.Response(201, json=receipt.model_dump())

    response = phone_request(
        hospital, body=packet.model_dump(),
        headers={"Authorization": "Bearer should-not-be-forwarded", "Cookie": "private=never-forward", "X-Forwarded-For": "attacker"},
    )
    assert response.status_code == 200
    assert response.json() == receipt.model_dump()
    assert len(seen) == 1


def test_relay_preserves_retry_after(message_and_receipt):
    packet, _ = message_and_receipt
    response = phone_request(
        lambda request: httpx.Response(429, headers={"Retry-After": "30"}),
        body=packet.model_dump(),
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "30"


@pytest.mark.parametrize("destination", [
    "http://127.0.0.1:8000/ingest",
    "https://user:secret@127.0.0.1:8000/ingest",
    "https://127.0.0.1:8000/ingest#fragment",
    "https://127.0.0.1:8000/ingest?target=other",
    "file:///tmp/hospital",
    "https://127.0.0.1:99999/ingest",
])
def test_unsafe_hospital_configuration_is_rejected(destination):
    with pytest.raises(ValueError):
        create_app(hospital_url=destination)


def test_real_transport_refuses_start_without_trusted_ca(tmp_path):
    async def run():
        app = create_app(ca_file=tmp_path / "missing-ca.crt")
        with pytest.raises(RuntimeError, match="CA certificate missing"):
            async with app.router.lifespan_context(app):
                pytest.fail("Startup must require the configured trusted CA")
    asyncio.run(run())


@pytest.mark.parametrize("changes", [
    {"counter": "1"},
    {"counter": True},
    {"hospital_url": "https://attacker.invalid/collect"},
    {"patient_name": "PRIVATE-MEDICAL-INPUT"},
])
def test_bad_input_is_not_forwarded_or_echoed(message_and_receipt, changes):
    packet, _ = message_and_receipt

    def unexpected(request):
        pytest.fail("Invalid input reached the hospital")

    response = phone_request(unexpected, body={**packet.model_dump(), **changes})
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid sensor envelope."}
    assert "PRIVATE-MEDICAL-INPUT" not in response.text


@pytest.mark.parametrize("status", [400, 401, 403, 409, 413, 422, 429])
def test_hospital_rejections_remain_rejections_without_private_detail(message_and_receipt, status):
    packet, _ = message_and_receipt
    response = phone_request(
        lambda request: httpx.Response(status, json={"private-medical-data": "must never be relayed"}),
        body=packet.model_dump(),
    )
    assert response.status_code == status
    assert response.json() == {"detail": "Hospital rejected the message."}


@pytest.mark.parametrize("status", [301, 302, 307, 404, 500, 503])
def test_redirects_and_unexpected_upstream_status_do_not_report_success(message_and_receipt, status):
    packet, _ = message_and_receipt
    calls = []

    def hospital(request):
        calls.append(request)
        return httpx.Response(status, headers={"Location": "https://attacker.invalid/collect"})

    response = phone_request(hospital, body=packet.model_dump())
    assert response.status_code == 502
    assert len(calls) == 1


@pytest.mark.parametrize("error,status", [(httpx.ConnectError, 502), (httpx.ReadTimeout, 504)])
def test_connection_and_timeout_errors_are_generic(message_and_receipt, error, status):
    packet, _ = message_and_receipt

    def hospital(request):
        raise error("PRIVATE-INTERNAL-DIAGNOSTICS", request=request)

    response = phone_request(hospital, body=packet.model_dump())
    assert response.status_code == status
    assert "PRIVATE-INTERNAL-DIAGNOSTICS" not in response.text


@pytest.mark.parametrize("body", [{"status": "forwarded"}, {"status": "stored"}, {}, "invalid"])
def test_http_success_without_real_receipt_is_not_a_success(message_and_receipt, body):
    packet, _ = message_and_receipt
    response = phone_request(lambda request: httpx.Response(200, json=body), body=packet.model_dump())
    assert response.status_code == 502


def test_receipt_for_another_counter_is_not_forwarded(message_and_receipt):
    packet, receipt = message_and_receipt
    wrong_receipt = {**receipt.model_dump(), "counter": packet.counter + 1}
    response = phone_request(lambda request: httpx.Response(200, json=wrong_receipt), body=packet.model_dump())
    assert response.status_code == 502


class RawChunks(httpx.AsyncByteStream):
    def __init__(self, *chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


def test_oversized_streaming_hospital_receipt_is_rejected(message_and_receipt):
    packet, _ = message_and_receipt
    response = phone_request(
        lambda request: httpx.Response(200, stream=RawChunks(b"x" * MAX_BODY_BYTES, b"x")),
        body=packet.model_dump(),
    )
    assert response.status_code == 502


def test_compressed_hospital_receipt_is_rejected_before_decompression(message_and_receipt):
    packet, _ = message_and_receipt
    response = phone_request(
        lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=RawChunks(b"not-gzip")),
        body=packet.model_dump(),
    )
    assert response.status_code == 502


def test_large_phone_request_is_rejected_before_upstream():
    def unexpected(request):
        pytest.fail("Oversized input reached the hospital")
    response = phone_request(unexpected, content=b"x" * (MAX_BODY_BYTES + 1), headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def middleware_exchange(headers, chunks, *, limit=8):
    async def run():
        messages = []
        reached = []
        events = iter([
            {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
            for index, chunk in enumerate(chunks)
        ])

        async def receive():
            return next(events)

        async def send(message):
            messages.append(message)

        async def downstream(scope, receive, send):
            reached.append(await receive())
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        await BodyLimitMiddleware(downstream, max_body_bytes=limit)(
            {"type": "http", "headers": headers}, receive, send
        )
        return messages, reached
    return asyncio.run(run())


@pytest.mark.parametrize("headers", [
    [(b"content-length", b"-1")],
    [(b"content-length", b"+1")],
    [(b"content-length", b"abc")],
    [(b"content-length", b"1"), (b"content-length", b"1")],
    [(b"content-length", b"1"), (b"transfer-encoding", b"chunked")],
])
def test_malformed_or_ambiguous_request_framing_is_rejected(headers):
    messages, reached = middleware_exchange(headers, [b"x"])
    assert [m["status"] for m in messages if m["type"] == "http.response.start"] == [400]
    assert reached == []


def test_chunked_request_limit_is_checked_without_content_length():
    messages, reached = middleware_exchange([(b"transfer-encoding", b"chunked")], [b"1234", b"56789"])
    assert [m["status"] for m in messages if m["type"] == "http.response.start"] == [413]
    assert reached == []


def test_body_at_exact_limit_is_delivered_once():
    messages, reached = middleware_exchange([(b"content-length", b"8")], [b"1234", b"5678"])
    assert [m["status"] for m in messages if m["type"] == "http.response.start"] == [204]
    assert reached == [{"type": "http.request", "body": b"12345678", "more_body": False}]


def test_false_content_length_is_rejected():
    messages, reached = middleware_exchange([(b"content-length", b"3")], [b"1234"])
    assert [m["status"] for m in messages if m["type"] == "http.response.start"] == [400]
    assert reached == []


def test_excess_simultaneous_request_gets_503_without_a_waiting_queue(message_and_receipt):
    packet, receipt = message_and_receipt

    async def run():
        entered = asyncio.Event()
        release = asyncio.Event()

        async def hospital(request):
            entered.set()
            await release.wait()
            return httpx.Response(201, json=receipt.model_dump())

        app = create_app(transport=httpx.MockTransport(hospital), max_inflight=1)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://phone.test") as client:
                first = asyncio.create_task(client.post("/receive_ble_data", json=packet.model_dump()))
                await entered.wait()
                second = await client.post("/receive_ble_data", json=packet.model_dump())
                assert second.status_code == 503
                release.set()
                assert (await first).status_code == 200
    asyncio.run(run())


@pytest.mark.parametrize("failure, expected_status", [
    ("rejected", 401),
    ("unavailable", 502),
    ("invalid_receipt", 502),
    ("timeout", 504),
])
def test_relay_accepts_next_request_after_upstream_failure(message_and_receipt, failure, expected_status):
    """An upstream error must not leave the relay's only slot occupied."""
    packet, receipt = message_and_receipt

    async def run():
        calls = 0

        def hospital(request):
            nonlocal calls
            calls += 1
            if calls == 1:
                if failure == "timeout":
                    raise httpx.ReadTimeout("Upstream timed out", request=request)
                if failure == "rejected":
                    return httpx.Response(401)
                if failure == "unavailable":
                    return httpx.Response(503)
                return httpx.Response(200, json={})
            return httpx.Response(201, json=receipt.model_dump())

        app = create_app(transport=httpx.MockTransport(hospital), max_inflight=1)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://phone.test") as client:
                failed = await client.post("/receive_ble_data", json=packet.model_dump())
                assert failed.status_code == expected_status
                recovered = await client.post("/receive_ble_data", json=packet.model_dump())
                assert recovered.status_code == 200
                assert recovered.json() == receipt.model_dump()
                assert calls == 2
    asyncio.run(run())
