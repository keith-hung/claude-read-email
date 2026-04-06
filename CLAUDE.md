# Read Email Skill - Claude Code Plugin

## Overview

A Claude Code plugin that parses `.eml` and `.msg` email files with token-optimized content extraction.

## Repository Structure

```
read-email-skill/
├── .claude-plugin/
│   └── plugin.json          # Plugin manifest
├── skills/
│   └── read-email/
│       └── SKILL.md         # Skill definition and usage instructions
├── scripts/
│   └── email_parser.py      # Core parser (Python, uv inline runner)
└── CLAUDE.md                # This file
```

## Architecture

- **email_parser.py**: Single Python script using PEP 723 inline metadata for `uv run` auto-dependency management
  - `.eml` parsing: Python stdlib `email` module
  - `.msg` parsing: `extract-msg` package (auto-installed by uv)
  - HTML stripping: stdlib `html.parser`
  - Output: JSON on stdout, errors on stderr

## Running the Parser

```bash
uv run scripts/email_parser.py <filepath> [--attachments-dir DIR] [--no-attachments] [--max-body-size BYTES]
```

## Exit Codes

- 0: Success
- 1: General error
- 2: File not found
- 3: Parse error / unsupported format
