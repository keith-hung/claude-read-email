---
name: read-email
description: "This skill should be used when the user asks to \"read an email file\", \"parse an .eml file\", \"open a .msg file\", \"extract email content\", \"get attachments from an email\", \"show me what's in this email\", or provides a file path ending in .eml or .msg."
version: 0.1.0
user-invokable: true
argument-hint: "<file-path> [--no-attachments] [--attachments-dir DIR]"
---

# Read Email Skill

Parse `.eml` and `.msg` email files with token-optimized content extraction. Strip non-essential metadata (Received chains, DKIM, X-headers, MIME boundaries) and present only the meaningful content. Save attachments to disk separately.

## Prerequisites

- **uv** must be installed ([install guide](https://docs.astral.sh/uv/getting-started/installation/))
- Python 3.10+

## How to Use

Run the parser script via Bash:

```bash
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/email_parser.py <filepath> [options]
```

### Options

| Flag | Description | Default |
|------|-------------|---------|
| `--attachments-dir DIR` | Directory to save extracted attachments | `<filename>_attachments/` next to the email file |
| `--no-attachments` | Skip saving attachments to disk (metadata still reported) | Off |
| `--max-body-size BYTES` | Max body text size before truncation | `102400` (100KB) |

### Examples

Parse a single .eml file:

```bash
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/email_parser.py /path/to/email.eml
```

Parse a .msg file without saving attachments:

```bash
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/email_parser.py /path/to/email.msg --no-attachments
```

Parse with custom attachments directory:

```bash
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/email_parser.py /path/to/email.eml --attachments-dir /tmp/email_attachments
```

## Output Format

The script outputs JSON to stdout:

```json
{
  "success": true,
  "data": {
    "subject": "Meeting Tomorrow",
    "from_address": "alice@example.com",
    "to": "bob@example.com",
    "cc": "",
    "date": "Mon, 06 Apr 2026 10:00:00 +0800",
    "body_plain": "Hi Bob, let's meet tomorrow at 3pm.",
    "body_html_as_text": "Hi Bob, let's meet tomorrow at 3pm.",
    "attachments": [
      {
        "filename": "agenda.pdf",
        "size": 45231,
        "content_type": "application/pdf",
        "saved_path": "/path/to/email_attachments/agenda.pdf",
        "content_id": null
      }
    ],
    "parse_warnings": []
  }
}
```

## Presenting Results

After parsing, present the email content to the user in a readable format:

1. Show header info: **From**, **To**, **CC** (if present), **Date**, **Subject**
2. Show the body text — prefer `body_plain` when available; fall back to `body_html_as_text`
3. If attachments exist, list them with filename, size, and saved path
4. If `parse_warnings` is non-empty, mention them briefly

Do NOT dump the raw JSON to the user. Format it as a natural email summary.

## Error Handling

Errors are output as JSON to stderr with non-zero exit codes:

| Exit Code | Meaning |
|-----------|---------|
| 0 | Success |
| 1 | General error |
| 2 | File not found |
| 3 | Parse error or unsupported format |

When an error occurs, report the error message to the user and suggest possible fixes (e.g., check file path, verify file format).

## Batch Processing

To parse multiple email files, invoke the script once per file. Example workflow:

```bash
for f in /path/to/emails/*.eml; do
  uv run ${CLAUDE_PLUGIN_ROOT}/scripts/email_parser.py "$f" --attachments-dir /tmp/all_attachments
done
```

## What Gets Stripped (Token Optimization)

The parser removes the following from the output to save tokens:

- **Received headers** (mail routing chain)
- **DKIM/SPF/DMARC signatures**
- **X-headers** (X-Mailer, X-Spam-Score, etc.)
- **MIME boundaries and Content-Type details**
- **Message-ID, In-Reply-To, References**
- **HTML tags** (converted to plain text)
- **CSS/JavaScript blocks**
- **Base64-encoded attachment content** (saved to files instead)

Only essential headers (From, To, CC, Subject, Date) and body text are preserved.
