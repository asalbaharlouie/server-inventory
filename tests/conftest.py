import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parent.parent
SECRET = "test-secret-key-that-is-long-enough-123"
PASSWORD = "test-admin-password"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def postgres_bin():
    found = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    initdb = found[-1] if found else shutil.which("initdb")
    if not initdb:
        pytest.exit("PostgreSQL is not installed", returncode=1)
    return Path(initdb).parent


class Stack:
    """A private database and app on random ports, away from the real data."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.bin = postgres_bin()
        self.db_port = free_port()
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.log = self.folder / "app.log"
        self.app = None
        self.run("initdb", "-U", "tester", "--auth=trust", "--no-sync")

    def run(self, program, *args):
        command = [self.bin / program, "-D", self.folder / "db", *args]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL, timeout=30)

    def start_db(self):
        options = f"-F -p {self.db_port} -c listen_addresses=127.0.0.1 -c unix_socket_directories="
        self.run("pg_ctl", "-w", "-l", self.folder / "db.log", "-o", options, "start")

    def stop_db(self):
        self.run("pg_ctl", "-w", "-m", "immediate", "stop")

    def start_app(self):
        env = os.environ | {
            "DATABASE_URL": f"postgresql+asyncpg://tester@127.0.0.1:{self.db_port}/postgres",
            "SECRET_KEY": SECRET,
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": PASSWORD,
            "OTLP_ENDPOINT": "",
        }
        command = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(self.port)]
        with self.log.open("a") as log:
            self.app = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=log)
        for _ in range(100):
            try:
                if httpx.get(self.url + "/health", trust_env=False).status_code == 200:
                    return
            except httpx.TransportError:
                time.sleep(0.1)
        raise RuntimeError(self.log.read_text())

    def stop_app(self):
        self.app.terminate()
        self.app.wait(10)

    def client(self, username=None, password=PASSWORD):
        limits = httpx.Limits(max_connections=100)
        client = httpx.Client(base_url=self.url, trust_env=False, timeout=30, limits=limits)
        if username:
            answer = client.post("/auth/login", data={"username": username, "password": password})
            client.headers["Authorization"] = "Bearer " + answer.json()["access_token"]
        return client


@pytest.fixture(scope="module")
def stack():
    with tempfile.TemporaryDirectory() as folder:
        stack = Stack(folder)
        stack.start_db()
        try:
            stack.start_app()
            yield stack
        finally:
            if stack.app:
                stack.stop_app()
            stack.stop_db()


@pytest.fixture(scope="module")
def guest(stack):
    client = stack.client()
    yield client
    client.close()


@pytest.fixture(scope="module")
def admin(stack):
    client = stack.client("admin")
    yield client
    client.close()


@pytest.fixture(scope="module")
def viewer(stack, admin):
    data = {"username": "watcher", "password": "watcher-password"}
    assert admin.post("/users", json=data).status_code == 201
    client = stack.client(**data)
    yield client
    client.close()


@pytest.fixture
def new_name():
    return "srv-" + uuid.uuid4().hex


@pytest.fixture
def server(admin, new_name):
    return admin.post("/servers", json={"name": new_name, "ip": "10.0.0.1"}).json()
