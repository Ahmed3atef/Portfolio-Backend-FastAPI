import pytest

pytestmark = pytest.mark.anyio

URL = "/api/contact/"
PAYLOAD = {
    "name": "Visitor Name",
    "email": "visitor@example.com",
    "message": "Hello, I would like to hire you. <script>alert(1)</script>",
}


# --- Ported from Django ----------------------------------------------------------


async def test_send_contact_email_success(client, mailer):
    response = await client.post(URL, json=PAYLOAD)
    assert response.status_code == 200
    assert response.json() == {"message": "ok"}
    assert len(mailer.outbox) == 1
    sent = mailer.outbox[0]
    body = sent.get_body(preferencelist=("plain",)).get_content()
    assert "visitor@example.com" in body
    assert "Visitor Name" in body


async def test_contact_invalid_email_rejected(client, mailer):
    response = await client.post(URL, json=PAYLOAD | {"email": "not-an-email-address"})
    assert response.status_code == 422  # Django returned 400; the frontend treats any error the same
    assert mailer.outbox == []


async def test_contact_missing_fields_rejected(client, mailer):
    response = await client.post(URL, json={"name": "Visitor Name"})
    assert response.status_code == 422
    assert mailer.outbox == []


# --- New behaviour -------------------------------------------------------------------


async def test_email_headers_and_html_escaping(client, mailer):
    await client.post(URL, json=PAYLOAD)
    sent = mailer.outbox[0]
    assert sent["Subject"] == "New Contact Message From Portfolio Website"
    assert sent["To"] == "owner@example.com"
    assert "visitor@example.com" in sent["Reply-To"]
    html = sent.get_body(preferencelist=("html",)).get_content()
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


async def test_smtp_failure_returns_generic_502_without_leaking(client, mailer):
    mailer.fail = True
    response = await client.post(URL, json=PAYLOAD)
    assert response.status_code == 502
    assert "hunter2" not in response.text
    assert "SMTP" not in response.text


async def test_honeypot_pretends_success_but_sends_nothing(client, mailer):
    response = await client.post(URL, json=PAYLOAD | {"website": "http://spam.example"})
    assert response.status_code == 200
    assert response.json() == {"message": "ok"}
    assert mailer.outbox == []


async def test_rate_limit(client, mailer):
    for _ in range(5):
        assert (await client.post(URL, json=PAYLOAD)).status_code == 200
    response = await client.post(URL, json=PAYLOAD)
    assert response.status_code == 429
    assert "retry-after" in response.headers
    assert len(mailer.outbox) == 5


async def test_header_injection_in_name_rejected(client, mailer):
    response = await client.post(URL, json=PAYLOAD | {"name": "Eve\r\nBcc: victim@example.com"})
    assert response.status_code == 422
    assert mailer.outbox == []


async def test_message_too_long_rejected(client):
    response = await client.post(URL, json=PAYLOAD | {"message": "x" * 5001})
    assert response.status_code == 422
