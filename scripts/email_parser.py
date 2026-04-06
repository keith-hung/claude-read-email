#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["extract-msg>=0.50.0"]
# ///

"""
Email parser for Claude Code read-email skill.

Parses .eml and .msg files, strips non-essential metadata to minimize token usage,
and extracts attachments to a separate directory.

Usage:
    uv run email_parser.py <filepath> [--attachments-dir DIR] [--no-attachments] [--max-body-size BYTES]

Output: JSON on stdout, errors on stderr.
Exit codes: 0=success, 1=general error, 2=file not found, 3=parse error
"""

import argparse
import email
import email.header
import email.message
import email.utils
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class AttachmentInfo:
    filename: str
    size: int
    content_type: str
    saved_path: str | None = None
    content_id: str | None = None  # for inline images


@dataclass
class ParsedEmail:
    subject: str = ""
    from_address: str = ""
    to: str = ""
    cc: str = ""
    date: str = ""
    body_plain: str = ""
    body_html_as_text: str = ""
    attachments: list[AttachmentInfo] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# HTML tag stripper (stdlib only)
# ---------------------------------------------------------------------------

class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags and extract visible text content."""

    SKIP_TAGS = {"style", "script", "head", "meta", "link"}

    def __init__(self):
        super().__init__()
        self._output = StringIO()
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in self.SKIP_TAGS:
            self._skip_depth += 1
        elif tag.lower() in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6"):
            self._output.write("\n")

    def handle_endtag(self, tag):
        if tag.lower() in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag.lower() in ("p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6"):
            self._output.write("\n")

    def handle_data(self, data):
        if self._skip_depth == 0:
            self._output.write(data)

    def get_text(self) -> str:
        raw = self._output.getvalue()
        # Collapse multiple blank lines into one
        lines = raw.splitlines()
        collapsed: list[str] = []
        prev_blank = False
        for line in lines:
            stripped = line.strip()
            if not stripped:
                if not prev_blank:
                    collapsed.append("")
                prev_blank = True
            else:
                collapsed.append(stripped)
                prev_blank = False
        return "\n".join(collapsed).strip()


def strip_html(html: str) -> str:
    """Convert HTML to plain text."""
    extractor = _HTMLTextExtractor()
    try:
        extractor.feed(html)
    except Exception:
        # If HTML is too malformed, return as-is with tags stripped naively
        import re
        return re.sub(r"<[^>]+>", " ", html)
    return extractor.get_text()


# ---------------------------------------------------------------------------
# Encoding helpers
# ---------------------------------------------------------------------------

def _decode_payload(part: email.message.Message) -> str:
    """Decode a MIME part payload with charset fallback chain."""
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    charset = part.get_content_charset()
    for enc in [charset, "utf-8", "latin-1"]:
        if enc:
            try:
                return payload.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
    return payload.decode("utf-8", errors="replace")


def _decode_header(raw: str | None) -> str:
    """Decode RFC 2047 encoded header value."""
    if not raw:
        return ""
    decoded_parts = email.header.decode_header(raw)
    parts: list[str] = []
    for content, charset in decoded_parts:
        if isinstance(content, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(content.decode(enc))
            except (UnicodeDecodeError, LookupError):
                parts.append(content.decode("utf-8", errors="replace"))
        else:
            parts.append(content)
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Attachment saver
# ---------------------------------------------------------------------------

def _save_attachment(data: bytes, filename: str, attachments_dir: Path) -> str:
    """Save attachment to disk and return the saved path."""
    attachments_dir.mkdir(parents=True, exist_ok=True)

    # Sanitize filename
    safe_name = "".join(c if c.isalnum() or c in ".-_ " else "_" for c in filename)
    if not safe_name:
        safe_name = "unnamed_attachment"

    # Handle duplicates
    target = attachments_dir / safe_name
    if target.exists():
        stem = target.stem
        suffix = target.suffix
        counter = 1
        while target.exists():
            target = attachments_dir / f"{stem}_{counter}{suffix}"
            counter += 1

    target.write_bytes(data)
    return str(target)


# ---------------------------------------------------------------------------
# EML parser
# ---------------------------------------------------------------------------

def parse_eml(filepath: Path, attachments_dir: Path | None, max_body_size: int) -> ParsedEmail:
    """Parse a .eml file (RFC 5322 / MIME)."""
    with open(filepath, "rb") as f:
        msg = email.message_from_binary_file(f)

    result = ParsedEmail(
        subject=_decode_header(msg.get("Subject")),
        from_address=_decode_header(msg.get("From")),
        to=_decode_header(msg.get("To")),
        cc=_decode_header(msg.get("Cc")),
        date=_decode_header(msg.get("Date")),
    )

    for part in msg.walk():
        content_type = part.get_content_type()
        content_disposition = str(part.get("Content-Disposition", ""))
        filename = part.get_filename()
        content_id = part.get("Content-ID", "").strip("<>") or None

        # Skip multipart containers
        if part.get_content_maintype() == "multipart":
            continue

        # Attachment detection:
        # 1. Explicit "attachment" disposition
        # 2. Any non-text part with a filename (includes inline images)
        # 3. Inline parts with Content-ID (embedded images referenced in HTML)
        is_attachment = (
            "attachment" in content_disposition
            or (filename is not None and content_type not in ("text/plain", "text/html"))
            or (content_id is not None and content_type.startswith("image/"))
        )

        if is_attachment:
            decoded_filename = _decode_header(filename) if filename else None
            payload = part.get_payload(decode=True)
            size = len(payload) if payload else 0

            # Generate a filename for inline images that lack one
            if not decoded_filename and content_id:
                ext = content_type.split("/")[-1] if "/" in content_type else "bin"
                decoded_filename = f"inline_{content_id}.{ext}"
            elif not decoded_filename:
                ext = content_type.split("/")[-1] if "/" in content_type else "bin"
                decoded_filename = f"unnamed.{ext}"

            saved_path = None
            if attachments_dir is not None and payload:
                saved_path = _save_attachment(payload, decoded_filename, attachments_dir)

            result.attachments.append(AttachmentInfo(
                filename=decoded_filename,
                size=size,
                content_type=content_type,
                saved_path=saved_path,
                content_id=content_id,
            ))
            continue

        # Body text extraction
        if content_type == "text/plain" and not result.body_plain:
            text = _decode_payload(part)
            if len(text) > max_body_size:
                result.parse_warnings.append(
                    f"Plain text body truncated from {len(text)} to {max_body_size} bytes"
                )
                text = text[:max_body_size] + "\n... [truncated]"
            result.body_plain = text

        elif content_type == "text/html" and not result.body_html_as_text:
            html = _decode_payload(part)
            text = strip_html(html)
            if len(text) > max_body_size:
                result.parse_warnings.append(
                    f"HTML body (as text) truncated from {len(text)} to {max_body_size} bytes"
                )
                text = text[:max_body_size] + "\n... [truncated]"
            result.body_html_as_text = text

    return result


# ---------------------------------------------------------------------------
# MSG parser
# ---------------------------------------------------------------------------

def parse_msg(filepath: Path, attachments_dir: Path | None, max_body_size: int) -> ParsedEmail:
    """Parse a .msg file (Outlook format)."""
    import extract_msg

    msg = extract_msg.openMsg(str(filepath))
    try:
        result = ParsedEmail(
            subject=msg.subject or "",
            from_address=msg.sender or "",
            to=msg.to or "",
            cc=msg.cc or "",
            date=msg.date or "",
        )

        # Body extraction
        if msg.body:
            text = msg.body
            if len(text) > max_body_size:
                result.parse_warnings.append(
                    f"Plain text body truncated from {len(text)} to {max_body_size} bytes"
                )
                text = text[:max_body_size] + "\n... [truncated]"
            result.body_plain = text

        if msg.htmlBody:
            html = msg.htmlBody
            if isinstance(html, bytes):
                html = html.decode("utf-8", errors="replace")
            text = strip_html(html)
            if len(text) > max_body_size:
                result.parse_warnings.append(
                    f"HTML body (as text) truncated from {len(text)} to {max_body_size} bytes"
                )
                text = text[:max_body_size] + "\n... [truncated]"
            result.body_html_as_text = text

        # Attachments
        for att in msg.attachments:
            filename = att.longFilename or att.shortFilename or "unnamed"
            data = att.data
            size = len(data) if data else 0

            saved_path = None
            if attachments_dir is not None and data:
                saved_path = _save_attachment(data, filename, attachments_dir)

            result.attachments.append(AttachmentInfo(
                filename=filename,
                size=size,
                content_type=att.mimetype or "application/octet-stream",
                saved_path=saved_path,
            ))
    finally:
        msg.close()

    return result


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Parse .eml/.msg email files for Claude Code skill"
    )
    parser.add_argument("filepath", help="Path to .eml or .msg file")
    parser.add_argument(
        "--attachments-dir",
        help="Directory to save attachments (default: <filename>_attachments/ next to email file)",
    )
    parser.add_argument(
        "--no-attachments",
        action="store_true",
        help="Skip saving attachments to disk (metadata still reported)",
    )
    parser.add_argument(
        "--max-body-size",
        type=int,
        default=102400,
        help="Max body text size in bytes before truncation (default: 100KB)",
    )
    args = parser.parse_args()

    filepath = Path(args.filepath).resolve()

    if not filepath.exists():
        print(json.dumps({"success": False, "error": f"File not found: {filepath}"}), file=sys.stderr)
        sys.exit(2)

    # Determine attachments directory
    att_dir: Path | None = None
    if not args.no_attachments:
        if args.attachments_dir:
            att_dir = Path(args.attachments_dir).resolve()
        else:
            att_dir = filepath.parent / f"{filepath.stem}_attachments"

    ext = filepath.suffix.lower()
    try:
        if ext == ".eml":
            result = parse_eml(filepath, att_dir, args.max_body_size)
        elif ext == ".msg":
            result = parse_msg(filepath, att_dir, args.max_body_size)
        else:
            print(
                json.dumps({"success": False, "error": f"Unsupported file format: {ext}. Only .eml and .msg are supported."}),
                file=sys.stderr,
            )
            sys.exit(3)
    except Exception as e:
        print(
            json.dumps({"success": False, "error": f"Parse error: {type(e).__name__}: {e}"}),
            file=sys.stderr,
        )
        sys.exit(3)

    output = {"success": True, "data": asdict(result)}
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
