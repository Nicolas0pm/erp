from tests.conftest import Api, World


def test_health(client: Api) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-request-id"]


def test_login_and_me(client: Api, world: World) -> None:
    me = client.login("admin@a.test")
    assert me["user"]["email"] == "admin@a.test"
    assert me["active_company"]["id"] == str(world.company_a)
    assert "core.user.view" in me["permissions"]
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 200
