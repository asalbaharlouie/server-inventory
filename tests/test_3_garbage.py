"""Bad input must get a polite 4xx answer, never a 500 crash."""

import socket

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

BAD_SERVERS = {
    "empty": {},
    "list": [],
    "null": None,
    "no-ip": {"name": "a"},
    "empty-name": {"name": "", "ip": "10.0.0.1"},
    "long-name": {"name": "x" * 101, "ip": "10.0.0.1"},
    "huge-name": {"name": "x" * 1_000_000, "ip": "10.0.0.1"},
    "zero-byte": {"name": "a\x00b", "ip": "10.0.0.1"},
    "bad-ip": {"name": "a", "ip": "999.1.1.1"},
    "number-ip": {"name": "a", "ip": 1},
    "long-ipv6": {"name": "a", "ip": "fe80::1%" + "x" * 100},
    "strange-ipv6": {"name": "a", "ip": "fe80::1%\x00"},
    "bad-status": {"name": "a", "ip": "10.0.0.1", "status": "on fire"},
    "long-text": {"name": "a", "ip": "10.0.0.1", "description": "x" * 501},
}
RAW = {
    "broken": b'{"name": ',
    "not-utf8": b"\xff\xfe\x00",
    "half-emoji": b'{"name": "\\ud800", "ip": "10.0.0.1"}',
    "nan": b'{"name": NaN, "ip": "10.0.0.1"}',
    "deep": b"[" * 100_000,
}


@pytest.mark.parametrize("data", BAD_SERVERS.values(), ids=BAD_SERVERS)
def test_bad_servers(admin, data):
    assert admin.post("/servers", json=data).status_code == 422


def test_zero_byte_in_username(admin):
    data = {"username": "abc\x00", "password": "long-enough"}
    assert admin.post("/users", json=data).status_code == 422


@pytest.mark.parametrize("body", RAW.values(), ids=RAW)
def test_broken_json(admin, body):
    answer = admin.post("/servers", content=body, headers={"Content-Type": "application/json"})
    assert answer.status_code in (400, 422)


@pytest.mark.parametrize("number", ["abc", "1.5", "0", "-1", "99999999999", "9" * 30])
def test_bad_ids(admin, number):
    assert admin.get(f"/servers/{number}").status_code in (404, 422)


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=x", "offset=-1", "offset=" + "9" * 30])
def test_bad_pages(admin, query):
    assert admin.get(f"/servers?{query}").status_code == 422


@pytest.mark.parametrize("name", ["سرور-۱", "🔥🔥🔥", "<script>alert(1)</script>", "a\nb", "../../etc/passwd"])
def test_strange_names_come_back_unchanged(admin, name):
    created = admin.post("/servers", json={"name": name, "ip": "::1"})
    assert created.status_code == 201
    assert admin.get(f"/servers/{created.json()['id']}").json()["name"] == name


anything = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(), inner, max_size=3),
    max_leaves=5,
)
fields = st.fixed_dictionaries(
    {},
    optional={
        "name": anything,
        "ip": anything | st.ip_addresses().map(str),
        "environment": anything | st.just("test"),
        "status": anything | st.just("off"),
        "description": anything,
    },
)


@settings(max_examples=300, deadline=None)
@given(data=fields | anything)
def test_random_servers(admin, data):
    assert admin.post("/servers", json=data).status_code in (201, 409, 422)


@settings(max_examples=300, deadline=None)
@given(data=fields | anything)
def test_random_changes(admin, data):
    first = admin.get("/servers", params={"limit": 1}).json()
    path = f"/servers/{first[0]['id']}" if first else "/servers/1"
    assert admin.patch(path, json=data).status_code in (200, 404, 409, 422)


def test_garbage_that_is_not_even_http(stack, guest):
    for junk in [b"\x00" * 1000, b"HELLO\r\n\r\n", b"GET / HTTP/9.9\r\n\r\n", b"POST /servers HTTP/1.1\r\n"]:
        with socket.create_connection(("127.0.0.1", stack.port)) as connection:
            connection.sendall(junk)
    assert guest.get("/health").status_code == 200
