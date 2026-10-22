# Secure Software Project : Remote Patient Monitoring System.




### Architecture & Stack
- Language: Python 3.11+ 
- Hospital server: FastAPI (or Flask if you prefer something even simpler) 
- Database: SQLite (single file, no setup, easy to inspect) 
- Crypto: cryptography library (AES-GCM, secure random, etc.) 
- Password hashing: passlib with Argon2 or bcrypt 
- Validation: Pydantic (comes with FastAPI) 
- Containerisation: Docker Compose (optional but nice for team consistency) 
- Diagrams: Mermaid 



### Project Structure
```bash
/Diagrams        <- .mmd files
/ThreatModel     <- Excel or Markdown with assumptions, threats, requirements
/Report          <- Typst file, one per team, or shared
README.md        <- one paragraph on what the project is + how to run (TBD for now)
.gitignore       <- Python, Typst build artifacts, .venv, etc.
```




--- end