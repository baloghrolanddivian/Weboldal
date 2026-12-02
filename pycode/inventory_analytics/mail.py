"""Prepare HTML email drafts and open them locally without sending mail."""

import json
import os
import subprocess
from email import policy
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from pathlib import Path
from uuid import uuid4


def load_order_email_settings(path: Path) -> tuple[dict[str, str], str]:
    """Read optional server-local recipient defaults and a trusted HTML signature."""
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, ""
    if not isinstance(settings, dict):
        return {}, ""
    addresses = settings.get("supplier_emails")
    recipients = {name: address for name, address in addresses.items()
                  if isinstance(address, str)} if isinstance(addresses, dict) else {}
    signature = settings.get("signature_html")
    return recipients, signature if isinstance(signature, str) else ""


def build_order_draft(recipient: str, subject: str, body: str) -> bytes:
    recipient, subject = recipient.strip(), subject.strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in recipient + subject):
        raise ValueError("A címzett vagy a tárgy tiltott vezérlőkaraktert tartalmaz.")
    try:
        address = Address(addr_spec=recipient)
        if not address.username or not address.domain:
            raise ValueError()
    except (ValueError, IndexError, HeaderParseError) as exc:
        raise ValueError("Adj meg egy érvényes címzett email-címet.") from exc
    if not subject or len(subject) > 200:
        raise ValueError("A tárgy 1–200 karakter hosszú lehet.")
    if not body.strip() or len(body.encode("utf-8")) > 1024 * 1024:
        raise ValueError("A levél szövege nem lehet üres, és legfeljebb 1 MB lehet.")
    message = EmailMessage(policy=policy.SMTP)
    message["To"] = address
    message["Subject"] = subject
    message["X-Unsent"] = "1"
    message.set_content(body, subtype="html", charset="utf-8")
    return message.as_bytes()


def find_thunderbird() -> Path | None:
    if os.name != "nt":
        return None
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                 os.environ.get("LOCALAPPDATA")):
        if base:
            executable = Path(base) / "Mozilla Thunderbird" / "thunderbird.exe"
            if executable.is_file():
                return executable
    return None


def open_order_draft(payload: bytes, directory: Path) -> None:
    executable = find_thunderbird()
    if executable is None:
        raise ValueError("A Thunderbird nem található ezen a gépen.")
    directory.mkdir(parents=True, exist_ok=True)
    draft = directory / f"rendeles-{uuid4().hex}.eml"
    draft.write_bytes(payload)
    subprocess.Popen([str(executable), str(draft.resolve())], shell=False)
