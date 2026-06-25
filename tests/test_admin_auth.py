"""管理后台 JWT 认证测试。"""

from fastapi.testclient import TestClient
from jose import jwt

from app.config import get_settings
from app.main import app


class TestAdminAuth:
    """管理后台 JWT 认证测试。"""

    def test_orders_endpoint_requires_token(self):
        """未提供 token 时返回 401。"""
        client = TestClient(app)
        response = client.get("/api/orders")
        assert response.status_code == 401

    def test_orders_endpoint_rejects_invalid_token(self):
        """无效 token 返回 401。"""
        client = TestClient(app)
        response = client.get(
            "/api/orders", headers={"Authorization": "Bearer invalid_token"}
        )
        assert response.status_code == 401

    def test_statistics_endpoint_requires_auth(self):
        """统计端点需要认证。"""
        client = TestClient(app)
        response = client.get("/api/statistics")
        assert response.status_code == 401

    def test_login_success(self):
        """正确用户名密码返回 JWT。"""
        client = TestClient(app)
        settings = get_settings()
        response = client.post(
            "/api/auth/login",
            json={
                "username": settings.admin_username,
                "password": settings.admin_password,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

        payload = jwt.decode(
            data["access_token"], settings.admin_jwt_secret, algorithms=["HS256"]
        )
        assert payload["sub"] == settings.admin_username

    def test_login_failure(self):
        """错误密码返回 401。"""
        client = TestClient(app)
        response = client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "wrong_password"},
        )
        assert response.status_code == 401
