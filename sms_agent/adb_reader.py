"""
ADB-based SMS reader.
Reads SMS messages from a connected Android device via ADB.
"""

import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone


class DeviceNotConnectedError(Exception):
    pass


class EmptyInboxError(Exception):
    pass


@dataclass
class SMSMessage:
    address: str
    body: str
    date: datetime
    read: bool


@dataclass
class Conversation:
    sender: str
    messages: list = field(default_factory=list)

    @property
    def message_count(self):
        return len(self.messages)

    @property
    def latest_date(self):
        return max(m.date for m in self.messages) if self.messages else None

    @property
    def earliest_date(self):
        return min(m.date for m in self.messages) if self.messages else None


def _run_adb(args: list[str], adb_path: str = "adb") -> str:
    result = subprocess.run(
        [adb_path] + args,
        capture_output=True,
        timeout=30,
    )
    return result.stdout.decode("utf-8", errors="replace")


def check_device(adb_path: str = "adb") -> None:
    """Raise DeviceNotConnectedError if no Android device is reachable via ADB."""
    output = _run_adb(["devices"], adb_path=adb_path)
    lines = [l.strip() for l in output.splitlines() if l.strip()]
    # First line is the "List of devices attached" header
    device_lines = [l for l in lines[1:] if l and not l.startswith("*")]
    if not device_lines:
        raise DeviceNotConnectedError(
            "No Android device found. Enable USB Debugging on your phone and reconnect."
        )


def _normalize_sender(address: str) -> str:
    """Strip formatting from phone numbers; keep alphanumeric names as-is."""
    if not address or address.lower() == "null":
        return "Unknown"
    # If it looks like a phone number (starts with + or digit), strip non-digits/+
    stripped = re.sub(r"[\s\-\(\)]", "", address)
    return stripped


def _parse_row(row_text: str) -> SMSMessage | None:
    """
    Parse a single ADB content-query row like:
      address=+9725012345, body=Hello, date=1712345678000, read=1

    The body field may contain ', ' (comma-space), so we split only on
    ', ' that is immediately followed by a known field name.
    """
    parts = re.split(r",\s+(?=address=|body=|date=|read=)", row_text)
    fields: dict[str, str] = {}
    for part in parts:
        eq = part.find("=")
        if eq == -1:
            continue
        key = part[:eq].strip()
        value = part[eq + 1 :].strip()
        fields[key] = value

    address = fields.get("address", "null")
    body = fields.get("body", "")
    date_ms_str = fields.get("date", "0")
    read_str = fields.get("read", "0")

    if body.lower() == "null":
        body = ""

    try:
        date_ms = int(date_ms_str)
    except ValueError:
        date_ms = 0

    date = datetime.fromtimestamp(date_ms / 1000, tz=timezone.utc)
    read = read_str.strip() == "1"

    return SMSMessage(
        address=address,
        body=body,
        date=date,
        read=read,
    )


def read_sms(limit: int = 500, adb_path: str = "adb") -> list[Conversation]:
    """
    Read SMS messages from the connected Android device inbox.
    Returns a list of Conversation objects, sorted by most recent message descending.
    """
    cmd = [
        "shell",
        "content",
        "query",
        "--uri",
        "content://sms/inbox",
        "--projection",
        "address:body:date:read",
    ]
    if limit > 0:
        cmd += ["--sort", f"date DESC LIMIT {limit}"]

    output = _run_adb(cmd, adb_path=adb_path)

    rows: list[SMSMessage] = []
    for line in output.splitlines():
        line = line.strip()
        # Each row starts with "Row: N "
        match = re.match(r"^Row:\s+\d+\s+(.+)$", line)
        if not match:
            continue
        row_data = match.group(1)
        msg = _parse_row(row_data)
        if msg:
            rows.append(msg)

    if not rows:
        raise EmptyInboxError("SMS inbox is empty or no messages were returned.")

    # Group by normalized sender
    conversations: dict[str, Conversation] = {}
    for msg in rows:
        sender = _normalize_sender(msg.address)
        if sender not in conversations:
            conversations[sender] = Conversation(sender=sender)
        conversations[sender].messages.append(msg)

    # Sort messages within each conversation chronologically
    for conv in conversations.values():
        conv.messages.sort(key=lambda m: m.date)

    # Sort conversations by most recent message, descending
    sorted_convs = sorted(
        conversations.values(),
        key=lambda c: c.latest_date,
        reverse=True,
    )
    return sorted_convs
