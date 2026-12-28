"""Many people at the same moment."""

from concurrent.futures import ThreadPoolExecutor


def together(function, items, workers=50):
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(function, items))


def test_only_one_wins_the_same_name(admin, new_name):
    data = {"name": new_name, "ip": "10.0.0.1"}
    codes = together(lambda _: admin.post("/servers", json=data).status_code, range(50))
    assert codes.count(201) == 1 and codes.count(409) == 49


def test_nothing_is_lost(admin, new_name):
    def create(number):
        return admin.post("/servers", json={"name": f"{new_name}-{number}", "ip": "10.0.0.1"})

    answers = together(create, range(300))
    assert {answer.status_code for answer in answers} == {201}
    assert len({answer.json()["id"] for answer in answers}) == 300


def test_change_and_delete_at_the_same_time(admin, new_name):
    for round_number in range(20):
        data = {"name": f"{new_name}-{round_number}", "ip": "10.0.0.1"}
        path = f"/servers/{admin.post('/servers', json=data).json()['id']}"

        def attack(number):
            if number % 2:
                return admin.delete(path).status_code
            return admin.patch(path, json={"description": str(number)}).status_code

        assert set(together(attack, range(10), 10)) <= {200, 204, 404}
        assert admin.get(path).status_code == 404


def test_reading_under_load(admin):
    codes = together(lambda _: admin.get("/servers").status_code, range(1000))
    assert set(codes) == {200}


def test_many_logins_do_not_block_the_app(stack, guest):
    data = {"username": "admin", "password": "wrong"}
    with ThreadPoolExecutor(40) as pool:
        logins = [pool.submit(guest.post, "/auth/login", data=data) for _ in range(80)]
        slowest = max(guest.get("/health").elapsed.total_seconds() for _ in range(20))
    assert {login.result().status_code for login in logins} == {401}
    assert slowest < 1
