"""Start only local demo services, with verified TLS for the hospital hop."""

import argparse
import os
import ssl
import sys

import uvicorn

from src.common.settings import load_hospital_secrets, runtime_root


def main() -> int:
    parser = argparse.ArgumentParser(description="Start een onderdeel van de lokale beveiligde demo.")
    parser.add_argument("component", choices=["hospital", "smartphone"])
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.port is not None and not 1024 <= args.port <= 65535:
        parser.error("Gebruik een lokale poort tussen 1024 en 65535.")
    root = runtime_root()
    if not (root / "READY").is_file():
        print("Voer eerst python -m scripts.setup_demo uit. De demo is nog niet volledig aangemaakt.", file=sys.stderr)
        return 1
    os.environ["ENV"] = "production"
    os.environ["ENABLE_DEV_ENDPOINTS"] = "0"
    common = dict(host="127.0.0.1", log_level="info", access_log=False,
                  limit_concurrency=64, timeout_keep_alive=5, timeout_graceful_shutdown=5)
    try:
        if args.component == "hospital":
            load_hospital_secrets()
            config = uvicorn.Config(
                "src.hospital.main:app", port=args.port or 8000,
                ssl_keyfile=str(root / "hospital" / "server.key"),
                ssl_certfile=str(root / "hospital" / "server.crt"),
                ssl_version=ssl.PROTOCOL_TLS_SERVER, **common,
            )
            config.load()
            config.ssl.minimum_version = ssl.TLSVersion.TLSv1_3
        else:
            config = uvicorn.Config("src.smartphone.main:app", port=args.port or 8001, **common)
        uvicorn.Server(config).run()
    except (RuntimeError, OSError, ValueError) as error:
        print(f"Starten mislukt: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
