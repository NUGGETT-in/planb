"""Model output is untrusted content; drafting never activates a rule."""
import json

import httpx
import pytest

from app import rule_drafting as rd


def ready(**changes):
    return {"status": "ready", "message": "require terms in sms messages", "rule": {
        "name": "sms terms required", "field": "body", "operator": "contains",
        "value": "Terms apply", "channels": ["sms"], **changes}}


@pytest.fixture(autouse=True)
def local_config(monkeypatch):
    for key in ("PROVIDER", "URL", "MODEL", "KEY"):
        monkeypatch.delenv("WAFFLED_RULE_LLM_" + key, raising=False)
    monkeypatch.setenv("WAFFLED_RULE_LLM_PROVIDER", "ollama")


def model(monkeypatch, answer, status=200):
    seen = []
    real = httpx.Client
    def respond(request):
        seen.append(request)
        return httpx.Response(status, json={"message": {"content": json.dumps(answer)}})
    monkeypatch.setattr(rd.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    return seen


def test_local_model_receives_only_description_and_schema(monkeypatch):
    seen = model(monkeypatch, ready())
    result = rd.draft_rule('Every SMS must include "Terms apply"')
    assert result["rule"]["channels"] == ["sms"]
    assert result["rule"]["enabled"] is True
    request = seen[0]
    assert str(request.url) == "http://127.0.0.1:11434/api/chat"
    payload = json.loads(request.content)
    assert payload["messages"][1] == {"role": "user", "content": 'Every SMS must include "Terms apply"'}
    assert payload["format"]["additionalProperties"] is False
    assert "authorization" not in request.headers
    assert payload["stream"] is False


@pytest.mark.parametrize("change", [{"operator": "eval"}, {"field": "__class__"},
    {"value": ""}, {"operator": "max_length", "value": "-1"}, {"channels": ["telegram"]},
    {"sql": "delete from custom_check"}, {"effect": "ignore"}])
def test_invalid_rules_never_escape_validation(monkeypatch, change):
    model(monkeypatch, ready(**change))
    with pytest.raises(ValueError, match="invalid rule"):
        rd.draft_rule("a request")


@pytest.mark.parametrize("status", ["clarify", "unsupported"])
def test_clarification_contains_no_rule(monkeypatch, status):
    model(monkeypatch, {"status": status, "message": "which field?", "rule": None})
    assert rd.draft_rule("check my campaign")["rule"] is None


@pytest.mark.parametrize("answer", [{"status": "ready", "message": "ok"},
    {**ready(), "status": "unsupported"}, {**ready(), "script": "alert(1)"}])
def test_inconsistent_and_extra_model_output_rejected(monkeypatch, answer):
    model(monkeypatch, answer)
    with pytest.raises(ValueError, match="invalid rule"):
        rd.draft_rule("a request")


def test_model_failures_release_capacity(monkeypatch):
    real = httpx.Client
    errors = [httpx.ConnectError("private connection detail"), httpx.ReadTimeout("private key"),
              httpx.Response(200, content=b"not json"), httpx.Response(200, content=b"x" * 65537)]
    def respond(request):
        result = errors.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(rd.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    for message in ("could not connect", "too long", "invalid rule", "too large"):
        with pytest.raises(ValueError, match=message) as exc:
            rd.draft_rule("a request")
        assert "private" not in str(exc.value)


def test_missing_model_and_busy_service_are_actionable(monkeypatch):
    model(monkeypatch, {}, 404)
    with pytest.raises(ValueError, match="not installed"):
        rd.draft_rule("a request")
    assert rd._slots.acquire(False) and rd._slots.acquire(False)
    try:
        with pytest.raises(ValueError, match="busy"):
            rd.draft_rule("a request")
    finally:
        rd._slots.release()
        rd._slots.release()


@pytest.mark.parametrize("status,message", [(401, "api key"), (403, "permissions"), (429, "quota"), (500, "could not draft")])
def test_provider_errors_are_actionable_without_exposing_response(monkeypatch, status, message):
    model(monkeypatch, {"error": "private provider payload"}, status)
    with pytest.raises(ValueError, match=message) as exc:
        rd.draft_rule("a request")
    assert "private provider payload" not in str(exc.value)


@pytest.mark.parametrize("recovers", [True, False])
def test_provider_unavailable_has_one_bounded_retry(monkeypatch, recovers):
    real = httpx.Client
    statuses = [503, 200 if recovers else 503]
    def respond(request):
        return httpx.Response(statuses.pop(0), json={"message": {"content": json.dumps(ready())}})
    monkeypatch.setattr(rd.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    monkeypatch.setattr(rd, "sleep", lambda seconds: None)
    if recovers:
        assert rd.draft_rule("a request")["status"] == "ready"
    else:
        with pytest.raises(ValueError, match="temporarily unavailable"):
            rd.draft_rule("a request")
    assert not statuses


@pytest.mark.parametrize("url", ["http://example.com", "https://127.0.0.1", "http://user:secret@localhost", "http://localhost?secret=x"])
def test_local_provider_cannot_send_to_external_server(monkeypatch, url):
    monkeypatch.setenv("WAFFLED_RULE_LLM_URL", url)
    with pytest.raises(ValueError):
        rd.configuration()


@pytest.mark.parametrize("base,model_name", [("https://model.example.test/v1", "test-model"),
    ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.1-flash-lite")])
def test_hosted_model_uses_server_key_and_validates_response(monkeypatch, base, model_name):
    monkeypatch.setenv("WAFFLED_RULE_LLM_PROVIDER", "openai-compatible")
    monkeypatch.setenv("WAFFLED_RULE_LLM_URL", base)
    monkeypatch.setenv("WAFFLED_RULE_LLM_MODEL", model_name)
    with pytest.raises(ValueError, match="server-side api key"):
        rd.configuration()
    monkeypatch.setenv("WAFFLED_RULE_LLM_KEY", "test-only-key")
    real = httpx.Client
    def respond(request):
        assert str(request.url) == base + "/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-only-key"
        assert "test-only-key" not in request.content.decode()
        assert json.loads(request.content).get("reasoning_effort") == ("minimal" if model_name.startswith("gemini") else None)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(ready())}}]})
    monkeypatch.setattr(rd.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    assert rd.draft_rule("require terms in sms")["status"] == "ready"


def test_review_does_not_save_until_confirmed(client, monkeypatch):
    answer = rd.DraftAnswer.model_validate(ready()).model_dump()
    monkeypatch.setattr(rd, "draft_rule", lambda description: dict(answer))
    before = client.get("/api/custom-checks").json()
    response = client.post("/checks/draft", data={"description": 'every sms must include "Terms apply"'})
    assert response.status_code == 200
    assert "confirm and add rule" in response.text and "nothing has been saved" in response.text
    assert 'id="draft-interpretation"' in response.text
    assert client.get("/api/custom-checks").json() == before
    response = client.post("/checks/save", data={**answer["rule"], "enabled": "on"}, follow_redirects=False)
    assert response.status_code == 303
    after = client.get("/api/custom-checks").json()
    assert len(after["checks"]) == len(before["checks"]) + 1
    assert after["checks"][-1]["value"] == "Terms apply"


def test_draft_requires_admin_and_same_origin(client, org, monkeypatch):
    from app import server
    client.headers.pop("Authorization")
    monkeypatch.setattr(rd, "draft_rule", lambda description: pytest.fail("unauthorized model call"))
    assert client.post("/checks/draft", data={"description": "require terms"}, headers={"Origin": "https://attacker.test"}).status_code == 403
    monkeypatch.setattr(server, "list_memberships", lambda uid: [{"id": org["org_id"], "name": "workspace", "role": "member"}])
    assert client.post("/checks/draft", data={"description": "require terms"}).status_code == 403


def test_draft_errors_and_clarification_preserve_text_without_saving(client, monkeypatch):
    description = 'check <script>alert(1)</script> tone'
    before = client.get("/api/custom-checks").json()
    for answer in ({"status": "unsupported", "message": "tone is not supported", "rule": None}, None):
        def respond(text):
            if answer is None:
                raise ValueError("model unavailable")
            return dict(answer)
        monkeypatch.setattr(rd, "draft_rule", respond)
        response = client.post("/checks/draft", data={"description": description})
        assert response.status_code == 200 and "nothing has been saved" in response.text
        assert description not in response.text and "&lt;script&gt;" in response.text
        assert 'id="draft-interpretation"' not in response.text
    assert client.get("/api/custom-checks").json() == before
