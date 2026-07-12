from fastapi.testclient import TestClient

from app.main import create_app


def test_health_and_pages_smoke():
    app = create_app()
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["db"] is True

        assert client.get("/login").status_code == 200

        # Неавторизованный доступ к настройкам → редирект на /access-denied
        denied = client.get("/settings", follow_redirects=False)
        assert denied.status_code == 303
        assert "/access-denied" in denied.headers["location"]

        # GET на вебхук отвечает информацией
        info = client.get("/get_sertificate_file")
        assert info.status_code == 200

        # Вебхук без данных о сделке → 400
        bad = client.post("/get_sertificate_file", json={"foo": "bar"})
        assert bad.status_code == 400


def test_login_flow_and_settings_access():
    app = create_app()
    with TestClient(app) as client:
        response = client.post(
            "/login",
            data={"username": "admin", "password": "test-password", "next": "/settings"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/settings"
        assert client.get("/settings").status_code == 200


def test_login_rejects_bad_password():
    app = create_app()
    with TestClient(app) as client:
        response = client.post(
            "/login",
            data={"username": "admin", "password": "wrong", "next": ""},
            follow_redirects=False,
        )
        assert response.status_code == 200  # страница логина с ошибкой
        assert "admin_session" not in response.cookies
