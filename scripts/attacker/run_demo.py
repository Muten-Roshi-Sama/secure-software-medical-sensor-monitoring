# scripts/attacker/run_demo.py
"""
Master Visual Attacker Showcase for Teacher Demonstration.

Runs positive (legitimate) flows AND negative (attack) scenarios across:
  - --suite top7      : The 7 recommended high-impact SR attacks (SR-A7, SR-C1, SR-C3, SR-A2, SR-A1)
  - --suite all       : Full coverage (Ingest + mTLS + Auth/JWT/RBAC/IDOR + Rate Limit + Audit Chain)
  - --suite ingest    : BLE Sensor -> Untrusted Smartphone -> Hospital Edge Ingest (/api/ingest)
  - --suite mtls      : Mutual TLS on the Main Hospital Server
  - --suite auth      : Authentication, JWT Integrity & RBAC / IDOR Authorization
  - --suite ratelimit : Brute-Force Protection (Account Throttle & IP Rate Limiting)

Usage (Self-hosted — starts real TLS/mTLS servers automatically, zero setup):
  python -u scripts/attacker/run_demo.py --suite top7 --step
  python -u scripts/attacker/run_demo.py
  python -u scripts/attacker/run_demo.py --step

Usage (Against already-running servers):
  python -u scripts/attacker/run_demo.py --live --hospital-url https://localhost:8443 --ingest-url https://localhost:8444
"""

import argparse
import socket
import ssl
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.hospital.ingest_app import app as ingest_app
from src.hospital.main import app as hospital_app
from src.hospital.security.audit import verify_log_chain
from src.hospital.security.generate_demo_certs import generate_certificates
from src.hospital.security.rate_limit import limiter
from scripts.attacker.attack_hospital import (
    run_auth_rbac_suite,
    run_mtls_suite,
    run_ratelimit_suite,
)
from scripts.attacker.attack_ingest import run_ingest_suite
from scripts.attacker.attack_top7 import run_top7_suite
from scripts.attacker.ui import CYAN, GREEN, RED, RESET, DemoTracker


@contextmanager
def _start_uvicorn_tls(app, certs_dir: Path, require_client_cert: bool):
    """Starts a real uvicorn HTTPS server on an OS-assigned localhost port."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = uvicorn.Config(
            app,
            ssl_certfile=str(certs_dir / "hospital.crt"),
            ssl_keyfile=str(certs_dir / "hospital.key"),
            ssl_ca_certs=str(certs_dir / "ca.crt") if require_client_cert else None,
            ssl_cert_reqs=ssl.CERT_REQUIRED if require_client_cert else ssl.CERT_NONE,
            log_level="critical",
            lifespan="on",
            timeout_keep_alive=1,
            timeout_graceful_shutdown=1,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            if not server.started:
                raise RuntimeError("Failed to start embedded HTTPS server.")
            yield f"https://localhost:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def _check_audit_chain(tracker: DemoTracker) -> None:
    tracker.section(5, "TAMPER-EVIDENT AUDIT LOG INTEGRITY", "SQLite AuditLog Hash Chain")
    tracker.case_header(
        "5.1", "POSITIVE", "Verify Cryptographic Audit Log Hash Chain",
        "Confirms every legitimate action & blocked attack was logged without tampering.",
    )
    ok, msg = verify_log_chain()
    tracker.detail("Chain status", msg, GREEN if ok else RED)
    tracker.record("AUDIT", "Audit log hash chain intact", "POSITIVE", ok, msg)


def main() -> int:
    parser = argparse.ArgumentParser(description="Visual positive & negative security demo.")
    parser.add_argument(
        "--suite",
        choices=["all", "top7", "ingest", "mtls", "auth", "ratelimit"],
        default="all",
        help="Which security layer(s) to demonstrate (default: all)",
    )
    parser.add_argument("--step", action="store_true", help="Wait for [Enter] after each scenario (ideal for teacher demo)")
    parser.add_argument("--live", action="store_true", help="Target already-running servers instead of auto-starting them")
    parser.add_argument("--hospital-url", default="https://localhost:8443", help="Live main Hospital mTLS URL")
    parser.add_argument("--ingest-url", default="https://localhost:8444", help="Live Hospital Ingest TLS URL")
    parser.add_argument("--smartphone-url", default=None, help="Optional live Smartphone BLE relay URL (e.g. http://127.0.0.1:8001)")
    parser.add_argument("--certs-dir", default=str(ROOT_DIR / ".tls/mtls"), help="Certs folder when using --live")
    args = parser.parse_args()

    tracker = DemoTracker(step_mode=args.step)
    tracker.banner(
        "REMOTE PATIENT MONITORING — VISUAL SECURITY & ATTACKER DEMO",
        f"Mode: {'LIVE SERVERS' if args.live else 'SELF-HOSTED (Real mTLS + Edge Ingest TLS)'} | Suite: {args.suite.upper()}",
    )

    if args.live:
        certs_dir = Path(args.certs_dir)
        with tempfile.TemporaryDirectory(prefix="rogue-ca-") as rogue_tmp:
            untrusted_dir = Path(rogue_tmp) / "untrusted"
            generate_certificates(untrusted_dir)

            ca_crt = str(certs_dir / "ca.crt") if args.hospital_url.startswith("https") else False
            doc_cert = (str(certs_dir / "doctor.crt"), str(certs_dir / "doctor.key")) if args.hospital_url.startswith("https") else None
            ingest_verify = str(certs_dir / "ca.crt") if args.ingest_url.startswith("https") else False

            if args.suite == "top7":
                run_top7_suite(tracker, args.hospital_url, args.ingest_url, certs_dir)
            if args.suite in ("all", "ingest"):
                run_ingest_suite(tracker, args.ingest_url, verify=ingest_verify, smartphone_url=args.smartphone_url)
            if args.suite in ("all", "mtls") and args.hospital_url.startswith("https"):
                run_mtls_suite(tracker, args.hospital_url, certs_dir, untrusted_dir)
            if args.suite in ("all", "auth"):
                run_auth_rbac_suite(tracker, args.hospital_url, ca_crt, doc_cert)
            if args.suite in ("all", "ratelimit"):
                run_ratelimit_suite(tracker, args.hospital_url, ca_crt, doc_cert)
            _check_audit_chain(tracker)
        return tracker.print_summary()

    # Self-hosted mode: generate ephemeral trusted + rogue CAs and boot real servers
    with tempfile.TemporaryDirectory(prefix="hospital-demo-") as tmp_dir:
        tmp = Path(tmp_dir)
        trusted_dir = tmp / "trusted"
        untrusted_dir = tmp / "untrusted"
        generate_certificates(trusted_dir)
        generate_certificates(untrusted_dir)

        ca_crt = str(trusted_dir / "ca.crt")
        doc_cert = (str(trusted_dir / "doctor.crt"), str(trusted_dir / "doctor.key"))

        print(f"  {CYAN}Starting embedded TLS Edge Ingest server (no client cert) and mTLS Hospital server...{RESET}")
        limiter.reset()

        with (
            _start_uvicorn_tls(ingest_app, trusted_dir, require_client_cert=False) as ingest_url,
            _start_uvicorn_tls(hospital_app, trusted_dir, require_client_cert=True) as hospital_url,
        ):
            if args.suite == "top7":
                run_top7_suite(tracker, hospital_url, ingest_url, trusted_dir, reset_limiter_fn=limiter.reset)
            if args.suite in ("all", "ingest"):
                run_ingest_suite(tracker, ingest_url, verify=ca_crt, smartphone_url=args.smartphone_url)
            if args.suite in ("all", "mtls"):
                run_mtls_suite(tracker, hospital_url, trusted_dir, untrusted_dir)
            if args.suite in ("all", "auth"):
                run_auth_rbac_suite(tracker, hospital_url, ca_crt, doc_cert)
            if args.suite in ("all", "ratelimit"):
                run_ratelimit_suite(tracker, hospital_url, ca_crt, doc_cert, reset_limiter_fn=limiter.reset)
            _check_audit_chain(tracker)

    return tracker.print_summary()


if __name__ == "__main__":
    sys.exit(main())