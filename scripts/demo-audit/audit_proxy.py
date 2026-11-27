"""
Tiny HTTP->mTLS proxy for the audit viewer.

Why this exists: mTLS requires a client certificate, which browsers only
support via painful PKCS#12 imports. This proxy does the mTLS handshake
using the doctor cert, then serves the resulting HTML over plain HTTP.

Run in a second terminal:
    python scripts/demo-audit/audit_proxy.py

Then open in any browser:
    http://localhost:9001
"""
import os
import requests
import urllib3
import uvicorn
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = Path(__file__).resolve().parents[2]   # 2 levels up from scripts/demo-audit/
TLS_DIR = Path(os.getenv("HOSPITAL_TLS_DIR", ROOT / ".tls/mtls"))
CA = str(TLS_DIR / "ca.crt")
CERT = (str(TLS_DIR / "doctor.crt"), str(TLS_DIR / "doctor.key"))
TARGET = os.getenv("HOSPITAL_PORTAL_URL", "https://localhost:8000")

app = FastAPI()

@app.get("/", response_class=HTMLResponse)
def index():
    # Redirect to the audit page for convenience
    return '<meta http-equiv="refresh" content="0; url=/api/dev/audit">'

@app.get("/api/dev/audit")
def proxy():
    """Fetch the audit viewer with the doctor certificate."""
    try:
        r = requests.get(
            f"{TARGET}/api/dev/audit",
            verify=CA,
            cert=CERT,
            timeout=10,
        )
        return Response(
            content=r.content,
            status_code=r.status_code,
            media_type=r.headers.get("content-type", "application/octet-stream"),
        )
    except requests.exceptions.SSLError as e:
        return HTMLResponse(
            f"<h1>TLS Error</h1><pre>{e}</pre>"
            f"<p>Certs may be expired. Regenerate: "
            f"<code>python -m src.hospital.security.generate_demo_certs</code></p>",
            status_code=502,
        )
    except requests.exceptions.ConnectionError:
        return HTMLResponse(
            f"<h1>Cannot reach {TARGET}</h1>"
            f"<p>Is the portal server running?</p>",
            status_code=502,
        )

if __name__ == "__main__":
    print(f"[*] Audit proxy running at http://localhost:9001")
    print(f"[*] Proxying to {TARGET} (mTLS with doctor cert)")
    print(f"[*] Open in browser: http://localhost:9001/api/dev/audit\n")
    uvicorn.run(app, host="127.0.0.1", port=9001, log_level="warning")
