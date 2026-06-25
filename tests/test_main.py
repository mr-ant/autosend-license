"""FastAPI 应用入口测试。"""

from fastapi.testclient import TestClient

from app.main import app


class TestHealthEndpoints:
    """健康检查端点测试。"""

    def test_health(self):
        """基础健康检查返回 ok。"""
        client = TestClient(app)
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_health_database(self):
        """数据库健康检查返回连接状态。"""
        client = TestClient(app)
        response = client.get("/health/database")

        assert response.status_code == 200
        assert "status" in response.json()

    def test_health_keygen(self):
        """Keygen 健康检查返回可达状态。"""
        client = TestClient(app)
        response = client.get("/health/keygen")

        assert response.status_code == 200
        assert "status" in response.json()
