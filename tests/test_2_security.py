"""Can someone get in, or do more than allowed?"""

import time

import jwt
import pytest
from conftest import PASSWORD, SECRET

PRIVATE = [
    ("GET", "/servers"),
    ("POST", "/servers"),
    ("GET", "/servers/1"),
    ("PATCH", "/servers/1"),
    ("DELETE", "/servers/1"),
    ("GET", "/users"),
    ("POST", "/users"),
]


def token(secret=SECRET, algorithm="HS256", **data):
    return jwt.encode({"sub": "admin", "exp": time.time() + 60} | data, secret, algorithm)


@pytest.mark.parametrize("method,path", PRIVATE)
def test_guest_is_stopped(guest, method, path):
    assert guest.request(method, path).status_code == 401


@pytest.mark.parametrize("method,path", [row for row in PRIVATE if row[0] != "GET" or row[1] == "/users"])
def test_viewer_cannot_change_anything(viewer, method, path):
    assert viewer.request(method, path, json={}).status_code == 403


def test_viewer_can_read(viewer, server):
    assert viewer.get(f"/servers/{server['id']}").json() == server


def test_a_correct_token_works(guest):
    assert guest.get("/servers", headers={"Authorization": "Bearer " + token()}).status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        "garbage",
        token(exp=time.time() - 1),
        token(secret="another-secret-key-that-is-long-enough"),
        token(secret="", algorithm="none"),
        token(sub="nobody"),
        jwt.encode({"sub": "admin"}, SECRET, "HS256"),
        token()[:-3] + "abc",
    ],
    ids=["garbage", "expired", "wrong-secret", "unsigned", "no-such-user", "no-expiry", "changed"],
)
def test_fake_tokens(guest, bad):
    assert guest.get("/servers", headers={"Authorization": "Bearer " + bad}).status_code == 401


@pytest.mark.parametrize("username", ["admin", "ghost", "' OR 1=1 --", "admin'--", "ADMIN", "admin\x00", "x" * 9999])
def test_wrong_logins(guest, username):
    data = {"username": username, "password": "' OR '1'='1"}
    assert guest.post("/auth/login", data=data).status_code == 401


def test_sql_injection_is_only_text(admin, new_name):
    name = f"{new_name}'; DROP TABLE servers; --"
    assert admin.post("/servers", json={"name": name, "ip": "10.0.0.1"}).json()["name"] == name
    assert admin.get("/servers").status_code == 200


def test_client_cannot_choose_the_id(admin, new_name):
    created = admin.post("/servers", json={"id": 999999, "name": new_name, "ip": "10.0.0.1"})
    assert created.json()["id"] != 999999


def test_rejected_password_is_not_repeated(admin):
    answer = admin.post("/users", json={"username": "x", "password": "private"})
    assert answer.status_code == 422 and "private" not in answer.text


def test_secrets_never_leak(stack, admin):
    admin.post("/users", json={"username": "leak-check", "password": "very-private-text"})
    stack.client("leak-check", "very-private-text").close()
    users = admin.get("/users").text
    assert "hash" not in users and "argon2" not in users
    everything = stack.log.read_text() + users + admin.get("/metrics").text
    for secret in ["very-private-text", PASSWORD, SECRET, admin.headers["Authorization"][7:]]:
        assert secret not in everything
