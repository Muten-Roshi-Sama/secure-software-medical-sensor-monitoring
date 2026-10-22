# src/hospital/main.py
import sqlite3
import os
from fastapi import FastAPI

# Initialize the FastAPI app
app = FastAPI(
    title="Hospital Secure Server",
    description="Backend for the Remote Patient Monitoring PoC",
    version="0.1.0"
)

# Define the absolute path for the SQLite database
# This ensures the DB is created inside the /src/hospital/ folder regardless of where you run the command
DB_PATH = os.path.join(os.path.dirname(__file__), "hospital.db")

def init_db():
    """Initializes the SQLite database and creates the basic tables."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Table for storing encrypted measurements
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS measurements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()

@app.on_event("startup")
def startup_event():
    """Runs automatically when the server starts."""
    print("[*] Starting Hospital Server...")
    init_db()
    print(f"[*] SQLite Database initialized at: {DB_PATH}")

@app.get("/")
def health_check():
    """Basic endpoint to verify the server is running and reachable."""
    return {
        "status": "healthy",
        "service": "Hospital API"
    }