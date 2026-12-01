# Brandevegen for Claude

The Claude-native build of Brandevegen: a skill folder you can install in Claude (Skills, Projects, or Claude Code) without the multi-vendor setup files.

## Install

- **Claude app or web:** upload `brandevegen.skill` (or zip the `brandevegen/` folder) in Settings, Skills.
- **Claude Code:** copy `brandevegen/` into `~/.claude/skills/` or your project's `.claude/skills/`.

## What is inside

```
brandevegen/
├── SKILL.md            # name, trigger description, run loop, rules (88 lines)
├── scripts/            # brandevegen_lint.py, offline checks, no dependencies
├── references/         # command table, playbooks, templates, source PDFs
├── assets/             # state.json and MEMORY_TEMPLATE.md for /save and /load
└── evals/              # trigger-queries.json for description tuning
```

Claude loads only the name and description first, then `SKILL.md` when a request matches, then reference files as needed.

## Differences from the universal repo

- No `AGENTS.md`, adapters or Gemini and ChatGPT steps.
- `docs/`, `templates/` and `memory/` are folded into `references/` and `assets/`.
- Same rules, gates, word limits and linter as the universal build.

## Honest note

The plan gives structure, real proof and steady outreach. It cannot guarantee a job or a client.
