"""Контракт API: форма відповідей, статуси, формат помилки, знімок OpenAPI."""

import json
import os
from pathlib import Path

os.environ["LLM_PROVIDER"] = "mock"
os.environ["LLM_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import ERRORS, app  # noqa: E402

client = TestClient(app)
SNAPSHOT = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"


def test_health_shape_and_types():
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert isinstance(body["documents"], int) and body["documents"] > 0
    assert body["mode"] == body["provider"] == "mock"
    assert isinstance(body["ai_enabled"], bool)
    assert isinstance(body["uptime_s"], int)


def test_ask_success_shape():
    body = client.post("/api/ask", json={"question": "Скільки днів можна повернути товар?"}).json()
    assert set(body) >= {"answer", "found", "sources", "provider_kind"}
    assert isinstance(body["found"], bool) and isinstance(body["sources"], list)


def test_validation_error_uses_contract_format_and_request_id():
    response = client.post("/api/ask", json={"question": "   "},
                           headers={"X-Request-ID": "abc123"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["kind"] == "validation"
    assert error["retryable"] is False
    assert error["request_id"] == "abc123"
    assert response.headers["X-Request-ID"] == "abc123"


def test_request_id_is_generated_when_missing():
    response = client.get("/health")
    assert len(response.headers["X-Request-ID"]) == 16


def test_unknown_route_uses_contract_format():
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert response.json()["error"]["kind"] == "not_found"


def test_openapi_matches_saved_snapshot():
    # Падає, якщо змінився контракт. Оновлення — окремий свідомий коміт:
    #   python -c "import json; from app.main import app; print(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True))" > docs/openapi.json
    current = json.loads(json.dumps(app.openapi(), sort_keys=True))
    saved = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert current == saved


def test_every_error_kind_has_status_retryable_and_message():
    for kind, (status, retryable, message) in ERRORS.items():
        assert 400 <= status < 600, kind
        assert isinstance(retryable, bool), kind
        assert message, kind
