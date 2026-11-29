# /hospital/main.py
import os
from contextlib import asynccontextmanager
from html import escape
# libs
from fastapi import FastAPI, Depends, HTTPException, APIRouter
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select
# db
from .database import (
    engine, init_db_and_seed, seed_db, drop_db,
    AuditLog,
)
# routes
from .routes import auth, doctor, researcher
# security
from .security.audit import verify_log_chain
from .security.rate_limit import register_rate_limiting




@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db_and_seed()
    yield


# --------------------------------------------------------------
app = FastAPI(title="Hospital Secure Server", lifespan=lifespan)

register_rate_limiting(app)          # register redis rate limiting, the routes below implement it.

app.include_router(auth.router)
app.include_router(doctor.router)
# app.include_router(patient.router)     # migrated to TLS server
app.include_router(researcher.router)

# ================== Dev Router ============================
@app.get("/")
def health_check():
    return {"status": "healthy", "service": "Hospital API"}


dev_router = APIRouter(prefix="/api/dev", tags=["Development"])
def verify_dev_mode():
    if os.getenv("ENV", "dev").lower() == "production":
        raise HTTPException(status_code=403, detail="Dev endpoints disabled.")


dev_router.dependencies.append(Depends(verify_dev_mode))




# ============================ DEV ROUTES ONLY ===============================
@dev_router.post("/seed")
def dev_seed_database():
    seed_db()
    return {"message": "Database seeded successfully (or already contained data)."}

@dev_router.delete("/delete")
def dev_delete_database():
    drop_db()
    return {"message": "Database deleted (all tables dropped)."}

@dev_router.post("/reset")
def dev_reset_database():
    drop_db()
    seed_db()
    return {"message": "Database reset (dropped and re-seeded)."}


# ------------------- Log chain verification -------------------
@dev_router.get("/audit/verify")
def dev_audit_verify():
    ok, message = verify_log_chain()
    return {"ok": ok, "message": message}



# ---------------- CONSULT LOGS -------------
def verify_audit_view_enabled():
    if os.getenv("DEMO_AUDIT_VIEW") != "1":
        verify_dev_mode()


@app.get("/api/dev/audit", response_class=HTMLResponse, dependencies=[Depends(verify_audit_view_enabled)])
def dev_audit_view():
    """Renders the audit log as a color-coded HTML table with chain status."""
    ok, message = verify_log_chain()

    with Session(engine) as session:
        entries = session.exec(select(AuditLog).order_by(AuditLog.id.desc())).all()

    colors = {
        "success": "#d4edda",
        "failure": "#fff3cd",
        "denied":  "#f8d7da",
    }

    rows = ""
    for e in entries:
        bg = colors.get(e.result, "#f5f5f5")
        rows += f"""
        <tr style="background:{bg}">
            <td>{e.id}</td>
            <td>{e.timestamp}</td>
            <td>{escape(e.actor_username)}</td>
            <td>{escape(e.action)}</td>
            <td>{escape(e.resource_type or '')}</td>
            <td>{e.resource_id if e.resource_id is not None else ''}</td>
            <td><b>{escape(e.result)}</b></td>
            <td>{escape(e.details or '')}</td>
            <td style="font-family:monospace;font-size:11px">{e.entry_hash[:12]}…</td>
        </tr>
        """

    banner_bg = "#d4edda" if ok else "#f8d7da"
    banner_text = f"✅ {message}" if ok else f"❌ {message}"

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Audit Log — Hospital Secure Server</title>
        <meta http-equiv="refresh" content="3">
        <style>
            body {{ font-family: -apple-system, sans-serif; padding: 24px; max-width: 1400px; margin: auto; }}
            h1 {{ margin: 0 0 16px 0; }}
            .banner {{ padding: 14px; border-radius: 8px; font-weight: bold; margin-bottom: 16px; background: {banner_bg}; }}
            .meta {{ color: #666; margin-bottom: 12px; }}
            table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
            th, td {{ border: 1px solid #ddd; padding: 6px 8px; text-align: left; }}
            th {{ background: #2c3e50; color: white; position: sticky; top: 0; }}
            tr:hover {{ outline: 2px solid #2c3e50; }}
        </style>
    </head>
    <body>
        <h1>Audit Log</h1>
        <div class="banner">{banner_text}</div>
        <div class="meta">{len(entries)} entries · auto-refresh every 3s</div>
        <table>
            <thead>
                <tr>
                    <th>ID</th><th>Timestamp</th><th>Actor</th><th>Action</th>
                    <th>Resource</th><th>Res ID</th><th>Result</th>
                    <th>Details</th><th>Hash</th>
                </tr>
            </thead>
            <tbody>{rows}</tbody>
        </table>
    </body>
    </html>
    """




app.include_router(dev_router)
