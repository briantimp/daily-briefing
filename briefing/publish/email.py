"""Send the briefing by email: Microsoft Graph if configured, else SMTP, else just render it.

Microsoft Graph (app registration with Mail.Send application permission):
    GRAPH_TENANT_ID, GRAPH_CLIENT_ID, GRAPH_CLIENT_SECRET, GRAPH_SENDER
SMTP:
    SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, EMAIL_FROM
Recipients, comma-separated:
    EMAIL_TO_<EDITION ID> (e.g. EMAIL_TO_EUC), else EMAIL_TO
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any

import httpx

from ..common import OUT, log
from .render import env


def render(cfg: dict[str, Any], ed: dict[str, Any], record: dict[str, Any]) -> tuple[str, str, str]:
    subject = f"{ed['title']} · {record['date']}: {record['title']}"
    html = env().get_template("email.html").render(cfg=cfg, ed=ed, b=record)
    text_lines = [record["title"], "", record["tldr"], ""]
    for s in record["stories"]:
        text_lines += [f"- {s['headline']}", f"  {s['takeaway']}", f"  {s['url']}", ""]
    if record.get("podcast"):
        text_lines.append(f"Listen: {record['podcast']['url']}")
    return subject, html, "\n".join(text_lines)


def _send_graph(subject: str, html: str, to: list[str]) -> None:
    tenant, sender = os.environ["GRAPH_TENANT_ID"], os.environ["GRAPH_SENDER"]
    tok = httpx.post(
        f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        data={"grant_type": "client_credentials", "client_id": os.environ["GRAPH_CLIENT_ID"],
              "client_secret": os.environ["GRAPH_CLIENT_SECRET"], "scope": "https://graph.microsoft.com/.default"},
        timeout=30,
    )
    tok.raise_for_status()
    r = httpx.post(
        f"https://graph.microsoft.com/v1.0/users/{sender}/sendMail",
        headers={"Authorization": f"Bearer {tok.json()['access_token']}"},
        json={"message": {"subject": subject, "body": {"contentType": "HTML", "content": html},
                          "toRecipients": [{"emailAddress": {"address": a}} for a in to]},
              "saveToSentItems": False},
        timeout=30,
    )
    r.raise_for_status()


def _send_smtp(subject: str, html: str, text: str, to: list[str]) -> None:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, os.environ["EMAIL_FROM"], ", ".join(to)
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=30) as s:
        s.starttls()
        if os.environ.get("SMTP_USER"):
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(msg)


def send(cfg: dict[str, Any], ed: dict[str, Any], record: dict[str, Any]) -> None:
    subject, html, text = render(cfg, ed, record)
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"email-{ed['id']}.html"
    out.write_text(html, encoding="utf-8")
    var = f"EMAIL_TO_{ed['id'].upper().replace('-', '_')}"
    raw = os.environ.get(var) or os.environ.get("EMAIL_TO", "")
    to = [a.strip() for a in raw.split(",") if a.strip()]
    if not to:
        log.info("Email: %s / EMAIL_TO not set; rendered %s only", var, out.relative_to(OUT.parent))
        return
    if os.environ.get("GRAPH_TENANT_ID"):
        _send_graph(subject, html, to)
        via = "Microsoft Graph"
    elif os.environ.get("SMTP_HOST"):
        _send_smtp(subject, html, text, to)
        via = "SMTP"
    else:
        log.info("Email: no Graph or SMTP settings; rendered %s only", out.relative_to(OUT.parent))
        return
    log.info("Email sent via %s to %d recipient(s)", via, len(to))
