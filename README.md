# read-email

A Claude Code plugin for parsing `.eml` and `.msg` email files with token-optimized content extraction.

## Features

- Parse `.eml` (RFC 5322) and `.msg` (Outlook) email files
- Strip non-essential metadata (Received chains, DKIM, X-headers, MIME boundaries) to minimize token usage
- Extract and save attachments to disk separately
- Handle inline images as attachments
- Support RFC 2047 encoded headers and multi-charset emails

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Python 3.10+

## Installation

### Local development

```bash
claude --plugin-dir /path/to/read-email
```

### From GitHub (after publishing)

```bash
claude plugin marketplace add <owner>/read-email
claude plugin install read-email@<marketplace>
```

## Usage

In a Claude Code session:

```
/read-email /path/to/email.eml
```

Or naturally:

> "Help me read this email file at ~/Downloads/invoice.msg"

## Options

| Flag | Description | Default |
|------|-------------|---------|
| `--attachments-dir DIR` | Directory to save extracted attachments | `<filename>_attachments/` |
| `--no-attachments` | Skip saving attachments to disk | Off |
| `--max-body-size BYTES` | Max body text size before truncation | `102400` (100KB) |

## License

MIT
