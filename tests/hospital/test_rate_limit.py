# tests/hospital/test_rate_limit.py
from tests.hospital.conftest import DOCTOR_SMITH, client





def test_login_rate_limit():
    # Hit the endpoint 5 times (the limit)
    for _ in range(5):
        res = client.post("/api/auth/login", json=DOCTOR_SMITH)
        assert res.status_code == 200
    
    # The 6th request should be blocked
    res = client.post("/api/auth/login", json=DOCTOR_SMITH)
    assert res.status_code == 429
    assert "Rate limit exceeded" in res.text