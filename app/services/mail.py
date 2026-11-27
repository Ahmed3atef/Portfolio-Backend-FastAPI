"""Outgoing email: aiosmtplib transport plus Jinja-rendered templates."""

import logging
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Annotated, Protocol

import aiosmtplib
from fastapi import Depends
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import settings
from app.paths import TEMPLATES_DIR

logger = logging.getLogger(__name__)

_email_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR / "emails"),
    autoescape=select_autoescape(enabled_extensions=("html",), default=False),
)

CONTACT_SUBJECT = "New Contact Message From Portfolio Website"


class Mailer(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class SMTPMailer:
    async def send(self, message: EmailMessage) -> None:
        implicit_tls = settings.mail_port == 465
        await aiosmtplib.send(
            message,
            hostname=settings.mail_host,
            port=settings.mail_port,
            username=settings.mail_host_user or None,
            password=settings.mail_host_password.get_secret_value() or None,
            use_tls=implicit_tls,
            start_tls=settings.mail_use_tls and not implicit_tls,
            timeout=settings.mail_timeout_seconds,
        )


def get_mailer() -> Mailer:
    return SMTPMailer()


MailerDep = Annotated[Mailer, Depends(get_mailer)]


def build_contact_email(*, name: str, email: str, message: str) -> EmailMessage:
    timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
    context = {"name": name, "email": email, "message": message, "timestamp": timestamp}

    msg = EmailMessage()
    msg["Subject"] = CONTACT_SUBJECT
    msg["From"] = formataddr(("Portfolio Contact Form", settings.sender_address))
    msg["To"] = settings.contact_to
    msg["Reply-To"] = formataddr((name, email))
    msg["Message-ID"] = make_msgid(domain="portfolio.local")
    msg.set_content(_email_env.get_template("contact_me.txt").render(context))
    msg.add_alternative(
        _email_env.get_template("contact_me.html").render(context),
        subtype="html",
    )
    return msg
