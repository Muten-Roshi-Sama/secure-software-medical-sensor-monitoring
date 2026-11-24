import json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

with open('data/sensors.json') as f:
    sensors = json.load(f)
with open('data/seed.json') as f:
    seed = json.load(f)

for s in seed['sensors']:
    uuid = s['sensor_uuid']
    priv = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(sensors[uuid]['ed25519_private_key_hex']))
    derived_pub = priv.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()
    expected_pub = s['ed25519_public_key_hex']
    status = '✓' if derived_pub == expected_pub else '✗ MISMATCH'
    print(f'{status} {uuid}')
