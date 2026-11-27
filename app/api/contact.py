import logging

from fastapi import APIRouter, HTTPException, Request, status

from app.config import settings
from app.schemas import ContactRequest, ContactResponse, DetailResponse
from app.services.mail import MailerDep, build_contact_email
from app.services.rate_limit import RateLimiter, client_ip

logger = logging.getLogger(__name__)

router = APIRouter(tags=["contact"])

contact_limiter = RateLimiter(
    limit=settings.contact_rate_limit,
    window_seconds=settings.contact_rate_window_seconds,
)


@router.post(
    "/contact/",
    response_model=ContactResponse,
    responses={
        429: {"model": DetailResponse},
        502: {"model": DetailResponse},
    },
    summary="Send a message from the contact form",
)
async def send_contact_message(payload: ContactRequest, request: Request, mailer: MailerDep):
    ip = client_ip(request)
    if contact_limiter.is_limited(ip):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many messages. Please try again later.",
            headers={"Retry-After": str(contact_limiter.retry_after(ip))},
        )
    contact_limiter.hit(ip)

    if payload.website:
        # Honeypot was filled: a bot. Pretend success and send nothing.
        logger.info("Contact honeypot triggered from %s", ip)
        return ContactResponse()

    message = build_contact_email(
        name=payload.name,
        email=str(payload.email),
        message=payload.message,
    )
    try:
        await mailer.send(message)
    except Exception:
        # Log the details server-side only; never send SMTP errors to the client.
        logger.exception("Failed to send contact email")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail="Could not send your message right now. Please try again later.",
        ) from None
    return ContactResponse()
