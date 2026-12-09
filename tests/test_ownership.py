"""Sessiya sahibliyi: layihəni yalnız onu yaradan brauzer görə bilər."""
from fastapi.testclient import TestClient

from app import db
from app.db import SessionRow
from app.main import app, OWNER_COOKIE


def _new(client: TestClient) -> str:
    r = client.post("/sessions", json={"consent": True, "language": "az"})
    assert r.status_code == 200
    return r.json()["session_id"]


def test_cookie_is_httponly_and_not_in_body():
    a = TestClient(app)
    r = a.post("/sessions", json={"consent": True, "language": "az"})
    cookie = r.headers["set-cookie"].lower()
    assert OWNER_COOKIE in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert "owner" not in r.text


def test_other_browser_cannot_read_or_change_session():
    a, b = TestClient(app), TestClient(app)
    sid = _new(a)
    assert a.get(f"/sessions/{sid}/state").status_code == 200
    for method, path, kw in [
        ("get", f"/sessions/{sid}/state", {}),
        ("get", f"/sessions/{sid}/summary", {}),
        ("get", f"/sessions/{sid}/files", {}),
        ("post", f"/sessions/{sid}/messages", {"json": {"text": "salam"}}),
        ("get", f"/sessions/{sid}/download", {}),
        ("delete", f"/sessions/{sid}", {}),
    ]:
        r = getattr(b, method)(path, **kw)
        assert r.status_code == 404, (method, path)
        assert r.json()["detail"]["code"] == "session_not_found"
    assert a.get(f"/sessions/{sid}/state").status_code == 200  # silinmədi


def test_wrong_cookie_rejected():
    a, c = TestClient(app), TestClient(app)
    sid = _new(a)
    c.cookies.set(OWNER_COOKIE, "x" * 43)
    assert c.get(f"/sessions/{sid}/state").status_code == 404


def test_same_browser_keeps_all_its_projects():
    a = TestClient(app)
    s1, s2 = _new(a), _new(a)
    assert s1 != s2
    assert a.get(f"/sessions/{s1}/state").status_code == 200
    assert a.get(f"/sessions/{s2}/state").status_code == 200


def test_legacy_session_without_owner_stays_open():
    with db._Session() as s:
        row = SessionRow(language="az", state={})
        s.add(row)
        s.commit()
        sid = row.id
    assert TestClient(app).get(f"/sessions/{sid}/state").status_code == 200


def test_missing_session_is_plain_404():
    assert TestClient(app).get("/sessions/does-not-exist/state").status_code == 404
