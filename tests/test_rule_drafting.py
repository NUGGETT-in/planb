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
    # a malformed reply gets one more attempt, so "invalid rule" needs two.
    errors = [httpx.ConnectError("private connection detail"), httpx.ReadTimeout("private key"),
              httpx.Response(200, content=b"not json"), httpx.Response(200, content=b"not json"),
              httpx.Response(200, content=b"x" * 65537)]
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


def _replies(monkeypatch, contents):
    real = httpx.Client
    queue = list(contents)
    def respond(request):
        return httpx.Response(200, json={"message": {"content": queue.pop(0)}})
    monkeypatch.setattr(rd.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    return queue


def test_a_reply_wrapped_in_a_markdown_fence_is_still_read(monkeypatch):
    fence = "`" * 3
    left = _replies(monkeypatch, [fence + "json\n" + json.dumps(ready()) + "\n" + fence])
    assert rd.draft_rule("a request")["rule"]["value"] == "Terms apply"
    assert not left


def test_one_malformed_reply_gets_one_more_attempt(monkeypatch):
    left = _replies(monkeypatch, ['{"status": "ready"', json.dumps(ready())])
    assert rd.draft_rule("a request")["status"] == "ready"
    assert not left


def test_two_malformed_replies_are_reported_not_guessed_around(monkeypatch):
    left = _replies(monkeypatch, ["not json", json.dumps({**ready(), "script": "x"}), json.dumps(ready())])
    with pytest.raises(ValueError, match="invalid rule"):
        rd.draft_rule("a request")
    assert len(left) == 1, "exactly two attempts, never a third"


@pytest.mark.parametrize("statuses", [(503, 200), (200, 503)])
def test_outages_and_invalid_json_share_one_retry_budget(monkeypatch, statuses):
    real = httpx.Client
    calls = []
    def respond(request):
        calls.append(request)
        assert request.extensions["timeout"]["read"] == 30
        return httpx.Response(statuses[len(calls) - 1], content=b"invalid json")
    monkeypatch.setattr(rd.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(respond), **kw))
    monkeypatch.setattr(rd, "sleep", lambda seconds: None)
    with pytest.raises(ValueError):
        rd.draft_rule("require terms in sms")
    assert len(calls) == 2
    assert rd._slots.acquire(False) and rd._slots.acquire(False)
    rd._slots.release()
    rd._slots.release()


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


def test_a_saved_rule_is_confirmed_by_name_and_can_be_found(client, monkeypatch):
    """the bug behind "it did not create the rule": the save worked, but the page
    came back on the folder it was left on (sms), the new email rule was hidden
    there, and nothing said it had been saved."""
    rule = {**ready()["rule"], "channels": "email", "severity": "high", "effect": "block", "enabled": "on"}
    response = client.post("/checks/save", data=rule, follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/checks?saved=")
    saved_id = location.split("saved=")[1].split("#")[0]
    page = client.get(location.split("#")[0]).text
    assert 'id="rule-saved"' in page and f'data-saved="{saved_id}"' in page
    assert "rule added." in page and "Terms apply" in page
    assert f'id="rule-{saved_id}"' in page


def test_a_new_version_is_confirmed_as_a_new_version(client):
    rule = {**ready()["rule"], "channels": "sms", "severity": "high", "effect": "block", "enabled": "on"}
    first = client.post("/checks/save", data=rule, follow_redirects=False).headers["location"]
    saved_id = first.split("saved=")[1].split("#")[0]
    again = client.post("/checks/save", data={**rule, "id": saved_id, "value": "T&C apply"}, follow_redirects=False)
    page = client.get(again.headers["location"].split("#")[0]).text
    assert "new version saved." in page and "T&amp;C apply" in page


@pytest.mark.parametrize("saved", ["not-a-rule", "00000000-0000-0000-0000-000000000000", "<script>"])
def test_an_unknown_saved_rule_shows_no_confirmation(client, saved):
    response = client.get("/checks", params={"saved": saved})
    assert response.status_code == 200
    # an unknown id is not echoed anywhere, so it cannot inject markup either
    assert 'id="rule-saved"' not in response.text and "&lt;script&gt;" not in response.text


def test_a_draft_opens_for_review_and_says_it_is_not_saved(client, monkeypatch):
    monkeypatch.setattr(rd, "draft_rule", lambda description: rd.DraftAnswer.model_validate(ready()).model_dump())
    page = client.post("/checks/draft", data={"description": "require terms in sms"}).text
    assert '<details id="manual-rule-editor" style="margin-bottom:24px" open>' in page
    assert '<details id="rule-fields" open>' in page
    assert "review your draft · not saved yet" in page
    assert 'class="draft-note ready"' in page


@pytest.mark.parametrize("status,heading", [("clarify", "the assistant needs one more detail."),
                                            ("unsupported", "this can’t be checked automatically yet.")])
def test_a_question_from_the_assistant_looks_like_a_question(client, monkeypatch, status, heading):
    """an answer with no rule used to render as plain body text, easy to read
    past as if a rule had been drafted."""
    monkeypatch.setattr(rd, "draft_rule", lambda d: {"status": status, "message": "which field?", "rule": None})
    page = client.post("/checks/draft", data={"description": "check my campaign"}).text
    assert f'class="draft-note {status}"' in page and heading in page and "which field?" in page
    assert "review your draft" not in page


def test_the_page_script_reveals_the_saved_rule_and_keeps_the_summary_while_testing():
    from pathlib import Path
    script = (Path(__file__).resolve().parent.parent / "templates" / "checks.html").read_text(encoding="utf-8")
    assert 'document.getElementById("rule-saved")' in script
    assert 'if (savedRow.hidden) { search.value = ""; select("all", true); }' in script
    # typing a test sample must not hide the summary of the drafted rule
    assert 'ruleFields.addEventListener("input"' in script
    assert 'form.addEventListener("input"' not in script
