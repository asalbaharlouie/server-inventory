"""Does the app do its normal job?"""


def test_create_read_update_delete(admin, new_name):
    created = admin.post("/servers", json={"name": new_name, "ip": "10.0.0.5"})
    assert created.status_code == 201
    path = f"/servers/{created.json()['id']}"

    assert admin.get(path).json()["name"] == new_name

    changed = admin.patch(path, json={"status": "off"}).json()
    assert changed == created.json() | {"status": "off"}

    assert admin.delete(path).status_code == 204
    assert admin.get(path).status_code == 404
    assert admin.delete(path).status_code == 404


def test_duplicate_name(admin, server):
    assert admin.post("/servers", json={"name": server["name"], "ip": "10.0.0.2"}).status_code == 409


def test_rename_to_a_taken_name(admin, server):
    other = admin.post("/servers", json={"name": server["name"] + "-b", "ip": "10.0.0.2"}).json()
    assert admin.patch(f"/servers/{other['id']}", json={"name": server["name"]}).status_code == 409
    assert admin.get(f"/servers/{other['id']}").json() == other


def test_pages_do_not_overlap(admin):
    for number in range(5):
        admin.post("/servers", json={"name": f"page-{number}", "ip": "10.0.0.1"})
    first = admin.get("/servers", params={"limit": 2}).json()
    second = admin.get("/servers", params={"limit": 2, "offset": 2}).json()
    ids = [item["id"] for item in first + second]
    assert len(ids) == 4 and ids == sorted(set(ids))


def test_docs_and_metrics(guest):
    assert guest.get("/docs").status_code == 200
    assert "http_requests_total" in guest.get("/metrics").text
