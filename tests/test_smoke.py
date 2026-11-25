import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from app import app as flask_app

@pytest.fixture()
def client(tmp_path):
    flask_app.config.update(TESTING=True, SECRET_KEY="test-secret", DATABASE=str(tmp_path/"test.sqlite3"))
    with flask_app.test_client() as c:
        yield c

def csrf(c):
    c.get("/")
    with c.session_transaction() as s:
        return s["_csrf"]

def test_public_pages(client):
    assert client.get("/").status_code == 200
    assert client.get("/marketplace").status_code == 200

def test_csrf_required(client):
    assert client.post("/login", data={"email":"a","password":"b"}).status_code == 400

def test_register_login(client):
    t=csrf(client)
    r=client.post("/register", data={"_csrf":t,"company":"Buyer Co","email":"buyer@example.com","role":"buyer","password":"StrongPass123!"}, follow_redirects=True)
    assert r.status_code == 200
    t=csrf(client)
    r=client.post("/login", data={"_csrf":t,"email":"buyer@example.com","password":"StrongPass123!"}, follow_redirects=True)
    assert r.status_code == 200
    assert b"Dashboard" in r.data
