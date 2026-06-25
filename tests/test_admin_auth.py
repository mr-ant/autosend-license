"""管理后台 JWT 认证测试。"""

from fastapi.testclient import TestClient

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
