"""Versioned, organisation-owned checks with a bounded, declarative vocabulary."""
import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from psycopg.types.json import Jsonb

from app.extraction import dotted_get

FIELDS = {
    "campaign_name": "campaign name", "subject": "subject / title", "body": "message body",
    "links": "links", "target_audience": "audience / segment", "send_time": "send time",
    "sms_sender": "sms sender", "email_from": "email from address", "template_name": "template name",
}
CHANNELS = ("push", "sms", "email", "whatsapp", "inapp")
OPERATORS = {"required": "must be present", "contains": "must contain", "not_contains": "must not contain",
             "equals": "must equal", "max_length": "maximum length", "min_length": "minimum length",
             "matches_brief": "must match the sheet"}


class CheckDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=3, max_length=100)
    field: str
    operator: str
    value: str = Field(default="", max_length=1000)
    channels: list[str] = Field(default_factory=list, max_length=5)
    # optional: only run on campaigns whose name contains this text. blank runs everywhere.
    campaign: str = Field(default="", max_length=200)
    severity: str = "high"
    effect: str = "block"
    enabled: bool = True

    @field_validator("field")
    @classmethod
    def known_field(cls, v):
        if v not in FIELDS:
            raise ValueError("choose a supported campaign field")
        return v

    @field_validator("operator")
    @classmethod
    def known_operator(cls, v):
        if v not in OPERATORS:
            raise ValueError("choose a supported check")
        return v

    @field_validator("channels")
    @classmethod
    def known_channels(cls, v):
        if any(c not in CHANNELS for c in v):
            raise ValueError("choose push, sms, email, whatsapp or inapp")
        return sorted(set(v))

    @field_validator("severity", "effect")
    @classmethod
    def known_choice(cls, v, info):
        allowed = ("high", "medium", "low") if info.field_name == "severity" else ("block", "advise")
        if v not in allowed:
            raise ValueError("invalid choice")
        return v

    @model_validator(mode="after")
    def operand(self):
        if self.operator in ("contains", "not_contains", "equals") and not self.value:
            raise ValueError("enter the text this check should look for")
        if self.operator in ("min_length", "max_length"):
            if not self.value.isdigit() or not 1 <= int(self.value) <= 100000:
                raise ValueError("length must be a whole number from 1 to 100000")
        return self


def list_checks(conn, org_id, include_archived=False):
    rows = conn.execute("SELECT id, version, created_by, definition, archived FROM custom_check WHERE org_id=%s AND (%s OR NOT archived) ORDER BY created_at, id", (org_id, include_archived)).fetchall()
    return [dict(r["definition"], id=str(r["id"]), version=r["version"], archived=r["archived"], created_by=str(r["created_by"])) for r in rows]


def save_check(conn, org_id, user_id, definition, check_id=None):
    data = CheckDefinition.model_validate(definition).model_dump()
    if check_id:
        row = conn.execute("UPDATE custom_check SET definition=%s, version=version+1 WHERE org_id=%s AND id=%s AND NOT archived RETURNING id",
                           (Jsonb(data), org_id, check_id)).fetchone()
        if not row:
            raise ValueError("check not found in this organisation")
    else:
        row = conn.execute("INSERT INTO custom_check(org_id,created_by,definition) VALUES (%s,%s,%s) RETURNING id",
                           (org_id, user_id, Jsonb(data))).fetchone()
    return str(row["id"])


def evaluate(checks, fields, brief):
    """No eval or user regex. Missing evidence is explicit; every applied rule is snapshotted."""
    results, findings, unknown = [], [], []
    for check in checks:
        if not check["enabled"]:
            continue
        channel = str(fields.get("channel", "")).lower()
        if check["channels"] and channel and channel not in check["channels"]:
            continue
        scope = " ".join(str(check.get("campaign") or "").casefold().split())
        name = fields.get("campaign_name")
        if scope and name and scope not in " ".join(str(name).casefold().split()):
            continue
        rid = f"custom_{check['id']}_v{check['version']}"
        result = {"rule_id": rid, "name": check["name"], "version": check["version"],
                  "definition": check, "status": "passed"}
        actual = dotted_get(fields, check["field"])
        expected = check["value"]
        op = check["operator"]
        reason = ""
        if not channel and check["channels"]:
            reason = "channel was not captured, so applicability is unknown"
        elif scope and not name:
            reason = "campaign name was not captured, so applicability is unknown"
        elif actual is None:
            reason = f"{check['field']} was not captured"
        elif op == "matches_brief":
            aliases = {"segment_description": "target_audience", "scheduled_at": "send_time"}
            expected = (brief or {}).get("expectations", {}).get(aliases.get(check["field"], check["field"]))
            if expected in (None, "", []):
                reason = "the matched sheet row does not specify this field"
        if reason:
            result.update(status="could_not_verify", reason=reason)
            unknown.append({"rule_id": rid, "reason": check["name"] + ": " + reason})
        else:
            text = " ".join(map(str, actual)) if isinstance(actual, list) else str(actual)
            # Literal custom text: do not collapse different template tokens into
            # one placeholder (the built-in copy similarity rules do that).
            a, b = " ".join(text.casefold().split()), " ".join(str(expected).casefold().split())
            passed = {
                "required": lambda: bool(text.strip()), "contains": lambda: b in a,
                "not_contains": lambda: b not in a, "equals": lambda: a == b,
                "max_length": lambda: len(text) <= int(expected),
                "min_length": lambda: len(text) >= int(expected), "matches_brief": lambda: a == b,
            }[op]()
            result.update(status="passed" if passed else "failed", actual=actual, expected=expected)
            if not passed:
                findings.append({"rule_id": rid, "severity": check["severity"],
                                 "determinism": "strict" if check["effect"] == "block" else "advisory",
                                 "message": f"{check['name']}: {FIELDS[check['field']]} {OPERATORS[op]} {expected or ''}".strip(),
                                 "evidence": {"actual": actual, "expected": expected, "check_version": check["version"]},
                                 "where": "custom checks", "estimated_saving_paise": 0})
        results.append(result)
    fingerprint = hashlib.sha256(json.dumps(checks, sort_keys=True).encode()).hexdigest()[:16]
    return {"results": results, "findings": findings, "not_verified": unknown,
            "passed": sum(r["status"] == "passed" for r in results), "fingerprint": fingerprint}


def builtin_settings(conn, org_id):
    return {r["rule_id"]: {"state": r["state"], "version": r["version"]}
            for r in conn.execute("SELECT rule_id,state,version FROM builtin_check_setting WHERE org_id=%s ORDER BY rule_id", (org_id,)).fetchall()}


def builtin_catalog(conn, org_id):
    from app.check_engine import load_rulepack
    settings = builtin_settings(conn, org_id)
    return [dict(rule, state=settings.get(rule["id"], {}).get("state", "enabled"))
            for rule in load_rulepack()["rules"]]


def change_state(conn, org_id, user_id, kind, check_id, state):
    if state not in ("enabled", "disabled", "removed"):
        raise ValueError("choose enable, disable or remove")
    if kind == "builtin":
        from app.check_engine import load_rulepack
        if check_id not in {r["id"] for r in load_rulepack()["rules"]}:
            raise ValueError("built-in check not found")
        conn.execute("""INSERT INTO builtin_check_setting(org_id,rule_id,state,updated_by) VALUES (%s,%s,%s,%s)
            ON CONFLICT (org_id,rule_id) DO UPDATE SET state=excluded.state, updated_by=excluded.updated_by,
            version=builtin_check_setting.version+1, updated_at=now()""", (org_id,check_id,state,user_id))
    elif kind == "custom":
        import uuid
        check_id = str(uuid.UUID(check_id))
        row = conn.execute("""UPDATE custom_check SET archived=%s,
            definition=jsonb_set(definition, '{enabled}', %s), version=version+1
            WHERE org_id=%s AND id=%s RETURNING id""",
            (state == "removed", Jsonb(state == "enabled"), org_id,check_id)).fetchone()
        if not row:
            raise ValueError("check not found in this organisation")
    else:
        raise ValueError("unknown check type")
