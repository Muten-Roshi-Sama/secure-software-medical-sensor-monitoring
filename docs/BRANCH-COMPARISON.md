# Comparison of the four supplied ZIP snapshots

Review date: 1 November 2026. This compares the files supplied in this conversation,
not a live fetch of GitLab. Commit ancestry cannot be reconstructed from these
ZIPs alone.

| Snapshot | Observed content |
| --- | --- |
| `9-main.zip` | FastAPI + SQLModel hospital, auth/RBAC APIs, doctor CLI, 19 hospital test functions and DFD/STRIDE diagrams. |
| `9-flaskAPI.zip` | Every shared file is byte-for-byte identical to main; only main includes the four diagram files under docs. Despite the name, this is FastAPI. |
| `9-Attacker_Branch.zip` | Every shared file is byte-for-byte identical to main. `src/attacker/main.py` is empty in this upload. |
| `9-victor-smartphone-ble.zip` | Older skeleton; smartphone, BLE and hospital main.py are empty. The relay shown running earlier in chat is not present in this exported branch. |

The source of these observations is the per-file SHA-256 comparison of the
extracted archives. The delivery includes the baseline hashes used by its guarded
apply tool. Changes that remain only on Victor's laptop may be newer and must be
preserved before applying this work.

## Team implementation reused

Existing paths retained: `/api/auth/login`, `/api/auth/refresh`,
`/api/doctor/patients`, `/api/doctor/patient/{patient_id}/measurements`,
`/api/patient/me/measurements`, `/api/researcher/anonymized-data`.
Existing registrations retained: `sensor-abc-123`, `sensor-def-456`, `sensor-ghi-789`
and their existing sensor/patient and doctor/patient links.

`src/hospital/routes/ingest.py` and the README's sensor simulation were listed as
planned files, but were absent. They are supplied by this integration. The latest
team layout uses `src/sensor`; `src/ble/main.py` is now a compatibility entry point.

## Problems fixed alongside the connection

The input used a source-code JWT key, destructive dev routes enabled by default,
and tests that drop/reseed the same configured database as the app. These directly
undermine a secure or safe demonstration. The integration removes the fallback,
disables the routes by default and moves tests to temporary databases.

The input JWT tamper test changed the final Base64URL character, which can alter
unused padding bits without changing signature bytes. It now flips an actual
decoded signature byte. Existing behavior checks remain in place.

No audit chain was present despite a README claim. The documentation now states
that this remains group work. None of these observations asserts that teammates
have not made newer changes elsewhere.
