# Connect the encrypted sensor relay to the team hospital

The current main has no working sensor-to-hospital ingestion path. This branch
connects **Sensor → Smartphone → Hospital → SQLite**, while preserving the
doctor/patient/researcher APIs and their authorization checks. Sensor data stays
encrypted through the phone; only committed measurements receive an authenticated
receipt. The branch also includes the small readability refactor from `7dac603`.

## Scope and latest branch check

Reviewed on 5 November 2026 against fetched `origin/main` (`a101e5e`). The complete
merge changes **47 files: 32 added, 15 modified, none deleted**. The MR Changes tab
provides the complete diff. This review round updates only this existing note;
no additional application changes or dependencies were needed.

`origin/flaskAPI` advanced to `765dbab`, which is already in this branch.
`origin/Attacker_Branch` remains at `75933c3`. Neither contains unique missing
commits or tests. Both requested updates from `origin/victor/smartphone-ble` and
`origin/main` reported `Already up to date`; there were no merge conflicts.
The initially clean branch was backed up to a verified, ignored local Git bundle.

## File responsibilities for the presentation

| Files | Explain this responsibility |
| --- | --- |
| `src/sensor/main.py`, `device.py`; BLE/`simulate_ingest.py` entry points | Generate a measurement, commit a fresh counter, encrypt, send once and verify the receipt. Compatibility entry points keep existing commands working. |
| `src/common/protocol.py` | Define strict messages, AES-GCM with authenticated headers, and packet-bound HMAC receipts. |
| `src/smartphone/main.py` | Forward opaque envelopes to a configured, verified HTTPS hospital; bound concurrency, time and responses. |
| `src/common/http_limits.py`, `settings.py` | Bound request bodies and validate private configuration without default secrets. |
| `src/hospital/main.py`, `routes/ingest.py`, `storage.py` | Authenticate incoming data, reject replays, atomically store protected values and counter, then issue the receipt. |
| `src/hospital/database.py`, `models.py` | Keep the five existing models; add `SensorReplayState`, private database location, foreign-key enforcement and durable writes. |
| `src/hospital/dependencies.py`, `routes/auth.py`, `routes/doctor.py`, `routes/patient.py`, `routes/researcher.py` | Validate JWTs and current database roles/ownership; decrypt only after authorization. |
| `src/doctor/main.py` | Use the existing APIs over verified TLS with a hidden password prompt. |
| `scripts/setup_demo.py`, `run.py`, `demo_security.py` | Provision fresh private state, start local services and demonstrate the real flow and rejected attacks. |
| `tests/conftest.py`, `tests/hospital/`, `tests/integration/` | Isolate databases and keys; retain hospital behavior tests and add protocol, relay and storage attacks. |

The remaining diff is README/security documentation, the dependency lockfile,
`.gitignore` and package initializers. See [SYSTEM-EXPLANATION.md](SYSTEM-EXPLANATION.md)
for the detailed file map and [CODE-SIMPLIFICATION.md](CODE-SIMPLIFICATION.md) for
the two focused refactors. No generic framework was introduced.

The less immediate parts are canonical crypto bytes/HKDF, atomic counter and
measurement commits, async streaming limits, certificate provisioning and Windows
demo-process cleanup. These protect specific failure cases and remain explicit.
`create_app` groups startup/routes; the long `run_demo` deliberately follows the
attack scenarios in presentation order. Shortening them further was not needed
for this integration review.

## Fresh validation

Windows / Python 3.11.2, existing `.venv`, source commit `7dac603`:

- `.\.venv\Scripts\python.exe -m pytest tests -q`: **169 passed, 1 warning in 24.54s**, exit 0. The warning is the existing Starlette/HTTPX TestClient deprecation.
- `.\.venv\Scripts\python.exe -m scripts.demo_security`: **27/27 live checks**, exit 0, including actual verified TLS, hospital restart, persistent replay rejection and cleanup.
- `python -m pip check`: no broken requirements. `git diff --check origin/main...HEAD`: passed.
- Structural comparison: all five existing model definitions and all ten existing hospital route decorators retained; only the replay model and ingest route added.
- Reviewed merge files and credential patterns: no new private keys, real credentials, token literals, databases or runtime files found. Existing seed/test fixture passwords are unchanged; normal setup generates private random account passwords.

## Explicit hospital/database review request

**Hospital and database owners: please review and approve these changes before
the group merges. Keep the MR in draft until that review is complete.**

- [ ] Review `database.py`, `models.py` and `routes/ingest.py`: existing registrations/relationships, atomic replay/store transaction and receipt only after commit.
- [ ] Review `dependencies.py`, `routes/auth.py`, role read routes and fixtures: private JWT key, strict token validation and decryption after existing authorization.
- [ ] Agree on the changed startup/data procedure: startup no longer silently seeds, destructive dev routes are disabled by default, and demo provisioning creates fresh private state outside Git.
- [ ] Confirm that existing data must not be overwritten: old plaintext rows are rejected, not automatically migrated. Any migration or removal needs a separate agreed procedure.
- [ ] Reproduce the tests/demo, check any later changes to main and record group approval before marking the MR ready and merging manually.

The historically tracked `src/hospital/hospital.db` is **not in the merge diff**:
its blob is identical in main, this branch and the working tree
(`dfc28b95e56c32d70ea32895f055feb7e4e765ce`). It has not been opened, modified or
removed during this review. `.gitignore` does not remove its existing history.

Audit logging, full database rollback/authorization-metadata integrity, key
lifecycle and OS isolation, broader account/DoS controls, Docker and demonstrated
research anonymity remain group work. Passing this review does not mean those
unfinished assignment requirements are complete. BLE remains simulated loopback
HTTP; the hospital connection uses verified TLS 1.3.

This technical review was assisted by Codex. Human group approval is still pending;
no automatic merge or change to main is authorized by this note.
