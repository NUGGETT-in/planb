"""
the one email this product sends, and an honest answer when it cannot.

plan B is read-only towards a customer's systems, and that is not what this
touches: nothing here reaches a campaign platform, and nothing here is sent on
its own initiative. exactly one message exists - "an admin of this
organisation invited you" - it goes only to an address an admin typed into the
team page, and it is sent only on that click.

the design point is the failure case. a notification layer that quietly does
nothing is worse than no notification layer, because the admin believes the
person was told. so `send_invite` always returns why: configured or not, sent
or not, and the reason. the team page prints that verdict and shows the link
either way, so the human always knows whether they still have to message
someone themselves. that is the same instinct as `could_not_verify` in the
check engine - never silently pass.

configuration is five environment variables. with none of them set this is
not an error state, it is the normal state of a laptop: the invite link is
the product, the email is a convenience on top of it.

    SMTP_HOST       smtp.gmail.com, smtp.resend.com, ...
    SMTP_PORT       587 (starttls, default) or 465 (implicit tls)
    SMTP_USER       the login
    SMTP_PASSWORD   an app password, never the account password
    MAIL_FROM       plan B <no-reply@yourdomain>
"""

import os
import smtplib
import ssl
from email.message import EmailMessage

TIMEOUT = 15


def configured() -> bool:
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("MAIL_FROM"))


def _body(org_name: str, role: str, link: str, invited_by: str) -> tuple[str, str]:
    """plain text and html. lowercase copy, no exclamation marks, per CLAUDE.md."""
    role_line = "as an admin" if role == "admin" else "as a member"
    text = (
        f"{invited_by} invited you to join {org_name} on plan B, {role_line}.\n\n"
        f"open this link to accept:\n{link}\n\n"
        "you will need to sign in, or create an account, using the email address "
        "this was sent to. the invite expires in 14 days.\n\n"
        "plan B checks lifecycle campaigns before they send, and reports what "
        "broken sends cost. it never edits or sends anything itself.\n"
    )
    html = f"""<div style="font:15px/1.55 system-ui,-apple-system,'Segoe UI',sans-serif;color:#1a1a1a;max-width:520px">
  <p style="font-size:19px;font-weight:600;margin:0 0 18px">plan <span style="color:#028090">B</span></p>
  <p>{_e(invited_by)} invited you to join <strong>{_e(org_name)}</strong> on plan B, {role_line}.</p>
  <p style="margin:24px 0">
    <a href="{_e(link)}" style="background:#028090;color:#fff;text-decoration:none;
       padding:11px 18px;border-radius:6px;display:inline-block;font-weight:600">accept the invite</a>
  </p>
  <p style="color:#555;font-size:13px">you will need to sign in, or create an account, using the
  email address this was sent to. the invite expires in 14 days.</p>
  <p style="color:#777;font-size:12px;margin-top:26px;border-top:1px solid #e6e6e6;padding-top:14px">
  plan B checks lifecycle campaigns before they send, and reports what broken sends cost.
  it never edits or sends anything itself.</p>
</div>"""
    return text, html


def _e(value: str) -> str:
    from html import escape
    return escape(value or "")


def send_invite(to_email: str, org_name: str, role: str, link: str,
                invited_by: str = "a teammate") -> dict:
    """returns {sent: bool, detail: str}. never raises: a failed notification
    must not undo an invite that is already written."""
    if not configured():
        return {"sent": False, "detail": "no mail server configured, so nothing was emailed"}

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ["MAIL_FROM"]

    text, html = _body(org_name, role, link, invited_by)
    message = EmailMessage()
    message["Subject"] = f"you have been invited to {org_name} on plan B"
    message["From"] = sender
    message["To"] = to_email
    message.set_content(text)
    message.add_alternative(html, subtype="html")

    try:
        context = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=context) as server:
                if user:
                    server.login(user, password)
                server.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=TIMEOUT) as server:
                server.starttls(context=context)
                if user:
                    server.login(user, password)
                server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        return {"sent": False, "detail": f"{host} rejected the login. for gmail this must be an "
                                         "app password, not the account password"}
    except (smtplib.SMTPException, OSError, ssl.SSLError) as error:
        return {"sent": False, "detail": f"{host} did not accept the message "
                                         f"({type(error).__name__}: {str(error)[:120]})"}
    return {"sent": True, "detail": f"emailed to {to_email}"}
