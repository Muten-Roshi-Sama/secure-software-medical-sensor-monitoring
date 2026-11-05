# Verification of the supplied integration

Latest rerun: **5 November 2026**, Windows / Python 3.11.2, source commit
`ef23b1c`. `python -m pytest tests -q`: **165 passed, 1 warning in 25.91 s**,
exit 0. `python -m scripts.demo_security`: **27/27 live checks passed**, exit 0
outside the execution sandbox. The initial sandbox attempt passed 25 checks but
failed during Windows process restart/cleanup (exit 1); its remaining owned
processes and temporary directory were subsequently cleaned up. No code change
was required. All 36 applicable locked dependencies already matched the venv,
and `pip check` passed. See [PROJECT-STATUS.md](PROJECT-STATUS.md) for the current
GitLab comparison, requirement assessment and remaining group work.

## Historical baseline

Date: 1 November 2026. Execution environment: Linux, Python 3.12.14. Dependency
versions are recorded in `requirements-lock.txt`; their declared Python version
requirements also accept the user's Python 3.11.2. This is not a claim that the
suite has already been executed on the user's Windows machine.

## Automated suite

Command: `python -m pytest tests -q`

Observed: **165 passed, 1 warning, in 20.43 seconds**.

| Group | Passed cases |
| --- | ---: |
| Existing hospital behavior tests | 19 |
| Sensor / protocol / authenticated receipts | 75 |
| Smartphone relay / body limits / errors | 44 |
| New hospital ingestion / storage / replay integration | 27 |

The warning is a Starlette testclient deprecation advisory about a future HTTPX
backend change. It did not skip or fail a test. The test setup creates a temporary
private database and keys before any hospital module is imported. The inherited
destructive fixture is therefore isolated from the developer database.

Coverage includes cryptographic round trips, malformed and tampered packets,
authenticated header modification, incorrect keys, stale/future data, replay and
concurrent duplicates, server-controlled patient assignment, forged/swapped
receipts, persistent/unique sensor counters, crash-before-encryption reservation,
missing/corrupt state, invalid storage metadata, wrong-row ciphertext, transaction
rollback on storage failure, resource limits, redirects, compressed responses,
timeouts, safe configuration, and the existing role/object access checks.

## Live loopback demonstration

Command: `python -m scripts.demo_security`

Observed: **27/27 live checks passed**. It creates fresh isolated state, starts
real separate Uvicorn processes on free local ports and uses actual verified TLS.
It stops the processes and removes temporary state on exit.

1. Hospital reachable with verified TLS 1.3.
2. Smartphone relay reachable.
3. Untrusted hospital certificate refused.
4. TLS 1.2 connection refused.
5. Valid encrypted measurement forwarded through the phone.
6. Sensor verifies the hospital receipt for that exact packet.
7. Forged receipt rejected.
8. Replay rejected.
9. Changed ciphertext rejected.
10. Changed counter plus matching nonce rejected.
11. Changed sensor identity rejected.
12. Unknown sensor rejected.
13. Message made with another key rejected.
14. Rejected forgeries do not advance replay state.
15. Authentic expired measurement rejected.
16. Malformed message rejected.
17. Oversized message rejected by phone.
18. Oversized message rejected by hospital independently.
19. Destructive dev reset route disabled.
20. Doctor API without token rejected.
21. Existing doctor API reads an actually ingested measurement.
22. Doctor blocked from an unassigned patient.
23. Existing patient API reads its own ingested measurement.
24. Research API returns the new value without direct IDs.
25. Medical values encrypted in both hospital tables.
26. Replay still rejected after an actual hospital process restart.
27. Actual sensor sender verifies a new receipt after restart.

## Scope

Delivery checks also passed: the guarded updater applied every reviewed file to a
copy of the supplied main with Victor's old empty BLE placeholder, and refused a
conflicting new teammate file before changing any tracked file. The original
uploaded hospital database remained byte-for-byte unchanged. `git diff --check`
passed, and the Python sources parse with Python 3.11 grammar.

These results demonstrate the implemented path under the documented trusted
sensor-state and trusted hospital-host assumptions. They do not certify resistance
to every attack, OS account isolation, hardware BLE, full database rollback,
audit-log integrity, research anonymity or large-scale operation. The integrated
code is matched to the supplied main snapshot; newer remote commits require review
and revalidation. See `SMARTPHONE-BLE.md` for remaining team responsibilities.

## Actual Windows verification ? 1 November 2026

Executed from `C:\Users\victor\Projects\9` using `.venv\Scripts\python.exe`, Python 3.11.2. Fetched origin and fast-forward merged origin/main (`a101e5e`) on victor/smartphone-ble. All manifest baseline hashes matched the current main, flaskAPI and Attacker_Branch. The guarded updater applied 44 reviewed files without bypassing checks. Existing local requirements/relay are backed up outside Git in Downloads/team9-local-backup-20261101; main already includes httpx.

- `python -m pytest tests -q`: **165 passed, 1 warning in 19.35 s**, exit 0. Final rerun after corrections: **165 passed, 1 warning in 17.65 s**, exit 0. The warning is the existing Starlette HTTPX testclient deprecation.
- `python -m scripts.demo_security`: initial two executions and a diagnostic execution each passed 27 checks but exited 1 during Windows temporary-directory cleanup (WinError 32, surfaced as WinError 267 at hospital.log). A static review also identified the unclosed SQLite inspection connection.
- Fixed explicit SQLite connection closure and Windows process-tree termination: the virtualenv launcher can have a separate server child that survives termination of its parent. Only the Popen-owned disposable process tree is targeted.
- After these fixes: **27/27 live checks passed, exit 0**, including genuine hospital restart, persistent replay rejection, verified certificate handling, authorized API reads and temporary-directory cleanup.
- `python -m pip check`: no broken requirements. Existing tracked hospital.db is unchanged. No existing runtime keys/counters/databases were reset.

A separate static review covered protocol, sensor persistence, relay/TLS, ingest/storage, rights and Windows lifecycle. Its actionable connection-cleanup finding was fixed. Remaining scope limitations above still apply.
