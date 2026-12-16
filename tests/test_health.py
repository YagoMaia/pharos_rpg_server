"""Testes do endpoint /health com identificação da versão em execução."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


class HealthEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_health_exposes_default_build_version(self) -> None:
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "ok", "version": settings.PHAROS_BUILD_SHA},
        )

    def test_health_exposes_injected_build_sha(self) -> None:
        sha = "3f4f007fe7d39a0c5e9340be8dab6dd93bfca1b4"
        with patch.object(settings, "PHAROS_BUILD_SHA", sha):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "version": sha})
