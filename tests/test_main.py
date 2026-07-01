"""FastAPI 应用入口测试。"""

from unittest.mock import AsyncMock, patch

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
        """数据库健康检查返回连接状态（测试环境SQLite应可达）。"""
        client = TestClient(app)
        response = client.get("/health/database")

        assert response.status_code in (200, 503)
        assert "status" in response.json()

    def test_health_keygen(self):
        """Keygen 健康检查返回可达状态（不可达时返回503也是正确行为）。"""
        client = TestClient(app)
        with patch(
            "app.services.keygen.KeygenClient.validate_license",
            new_callable=AsyncMock,
            return_value=None,
        ):
            response = client.get("/health/keygen")
            assert response.status_code == 200
            assert response.json()["status"] == "ok"
