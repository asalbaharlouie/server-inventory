"""Things break in real life. Does the app come back?"""


def test_database_dies_and_returns(stack, admin, server):
    path = f"/servers/{server['id']}"
    stack.stop_db()
    try:
        assert admin.get("/health").status_code == 200
        answer = admin.get(path)
        assert answer.status_code >= 500
        assert "Traceback" not in answer.text and "sqlalchemy" not in answer.text
    finally:
        stack.start_db()
    assert admin.get(path).json() == server


def test_app_restarts_and_remembers(stack, admin, server):
    stack.stop_app()
    stack.start_app()
    assert admin.get(f"/servers/{server['id']}").json() == server
    assert [user["username"] for user in admin.get("/users").json()] == ["admin"]


def test_app_is_killed_without_warning(stack, admin, server):
    stack.app.kill()
    stack.app.wait(10)
    stack.start_app()
    assert admin.get(f"/servers/{server['id']}").json() == server
