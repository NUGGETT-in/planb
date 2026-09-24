"""
the first-run checklist a new account lands on after creating its workspace.

every step's "done" is read from what the organisation actually has - a brief
on file, a check in history, a custom rule, a teammate - never from a flag a
click sets. a step that only looks finished would be the checklist's own
version of a silent pass, so the extension step says plainly that it ticks
when the first capture arrives, because that is the only evidence the server
ever gets that it is installed.

`setup_steps` takes plain facts rather than a connection so it can be tested
without a database; `workspace_facts` is the one place that reads them.
"""

from psycopg import Connection

from app.store import latest_brief, list_runs


def workspace_facts(conn: Connection, org_id: str, is_admin: bool) -> dict:
    from app.custom_checks import list_checks
    real_runs = [r for r in list_runs(conn, org_id, limit=50) if r["vendor"] != "demo"]
    members = conn.execute("SELECT count(*) AS n FROM org_members(%s)", (org_id,)).fetchone()["n"]
    invites = 0
    if is_admin:
        # org_invite's own RLS already limits this to an admin; asking only as
        # one keeps a member's page from quietly counting zero.
        invites = conn.execute("SELECT count(*) AS n FROM org_invite WHERE org_id = %s",
                               (org_id,)).fetchone()["n"]
    return {
        "has_brief": latest_brief(conn, org_id, "moengage") is not None,
        "has_run": bool(real_runs),
        "custom_checks": sum(c["enabled"] for c in list_checks(conn, org_id)),
        "teammates": max(0, members - 1),
        "invites": invites,
        "has_demo": latest_brief(conn, org_id, "demo") is not None,
        "is_admin": is_admin,
    }


def setup_steps(facts: dict) -> dict:
    """the ordered steps, each with its state, plus the progress summary.

    optional steps are shown but do not count towards "ready": a workspace
    that checks against a brief is fully useful without custom rules or a
    second person in it.
    """
    steps = [
        {"key": "workspace", "title": "create your workspace", "done": True, "optional": False,
         "body": "your organisation exists and you are in it.",
         "href": "/team", "cta": "see your team"},
        {"key": "brief", "title": "load your campaign brief", "done": facts["has_brief"], "optional": False,
         "body": "connect google sheets or upload the plan your campaigns are meant to follow. "
                 "every check compares the campaign against it.",
         "href": "/connections", "cta": "connect a sheet"},
        {"key": "extension", "title": "install the browser extension", "done": facts["has_run"], "optional": False,
         "body": "download it, load it in chrome, and stay signed in here in the same profile. "
                 "this ticks when your first capture arrives.",
         "href": "/extension/download", "cta": "download extension"},
        {"key": "check", "title": "run your first check", "done": facts["has_run"], "optional": False,
         "body": "open a saved campaign in moengage, open the waffled panel and run the checks. "
                 "nothing is sent or changed in moengage.",
         "href": "/history" if facts["has_run"] else "https://dashboard.moengage.com",
         "cta": "see your checks" if facts["has_run"] else "open moengage"},
        {"key": "standards", "title": "add your own standards", "done": facts["custom_checks"] > 0,
         "optional": True,
         "body": f"{facts['custom_checks']} custom checks active. add rules your team always applies, "
                 "alongside the built-in ones.",
         "href": "/checks", "cta": "custom checks"},
    ]
    if facts["is_admin"]:
        steps.append({"key": "team", "title": "invite your team",
                      "done": facts["teammates"] > 0 or facts["invites"] > 0, "optional": True,
                      "body": "bring in the people who build and approve campaigns, so every check "
                              "lands in one shared history.",
                      "href": "/team", "cta": "invite teammates"})

    required = [s for s in steps if not s["optional"]]
    done = sum(s["done"] for s in required)
    current = next((s["key"] for s in steps if not s["done"]), "")
    return {"steps": steps, "done": done, "total": len(required),
            "ready": done == len(required), "current": current,
            "percent": round(100 * done / len(required))}
