"""Build a plain-text Gmail reply, without granting automatic send authority."""
import base64
import re
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import parseaddr


ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z")


def recipient_from_header(value: str) -> str:
    if not isinstance(value, str) or "\n" in value or "\r" in value:
        raise ValueError("Invalid recipient")
    _, email = parseaddr(value)
    if not ADDRESS.fullmatch(email):
        raise ValueError("Invalid recipient email address")
    return email


def build_raw_email(from_header: str, original_subject: str, approved_draft: str,
                    *, message_id: str = "", references: str = "") -> tuple[str, str, str]:
    """Returns (base64url MIME, destination, subject); original From is never spoofed."""
    to = recipient_from_header(from_header)
    if not isinstance(approved_draft, str) or not approved_draft.strip() or len(approved_draft) > 20000:
        raise ValueError("Approved reply must be 1 to 20000 characters")
    subject = "Re: " + re.sub(r"^(?:Re:\s*)+", "", original_subject.strip(), flags=re.I)
    body = approved_draft.strip()
    if body.lower().startswith("subject:"):
        first, separator, remainder = body.partition("\n")
        if not separator:
            raise ValueError("Reply has a subject but no body")
        subject = first[8:].strip()
        body = remainder.strip()
    if not body or not subject or len(subject) > 250 or "\r" in subject or "\n" in subject:
        raise ValueError("Reply subject/body is invalid")
    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    if message_id and "\r" not in message_id and "\n" not in message_id:
        message["In-Reply-To"] = message_id
        ref = (references.strip() + " " + message_id).strip()
        if len(ref) <= 800 and "\r" not in ref and "\n" not in ref:
            message["References"] = ref
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes(policy=SMTP)).decode("ascii")
    return raw, to, subject
