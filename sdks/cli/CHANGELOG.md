# Changelog

## 0.1.1 (unreleased)

- Project links point to the public repository, `github.com/Callmodal/callmodal-cli`.

## 0.1.0 (2026-12-21)

First release of `callmodal-cli`, the `cm` command line (specs/26 §4); `va` is installed as an alias.

- Core: profiles in a private TOML config (`cm auth login|logout|whoami|profiles`), flag > environment > profile
  resolution, `--json` output on every command, Rich tables otherwise, exit codes 0/1/2, shell completion
  (`cm completion show|install`), `cm usage`.
- `cm calls send|list|get|stop|watch|recording`: send from flags or `@file` JSON, live event tailing, recording
  downloads.
- `cm batches create|list|get|stop|logs`.
- `cm pathways list|get|pull|push|publish|test` and `cm pathways tests run` (exit 1 on a failed run).
- `cm tools list|get|create|test`, `cm kb list|create|upload|crawl|chat`, `cm voices list|clone|preview`.
- `cm numbers search|buy|list|configure|release`.
- `cm webhooks listen`: forwards the org's live events to a local URL, re-signed with the caller's CLI secret
  (`GET /v1/webhooks/cli-secret`, `whsec_cli_...`).
- `cm mcp stdio`: the CallModal MCP server on stdin/stdout with the resolved credentials (extra
  `callmodal-cli[mcp]`, Python 3.12).
- `cm doctor`: checks versions, the config file, credentials and the API; exit 1 when a check fails.
- `cm auth login` trims a pasted key, remembers `$CALLMODAL_BASE_URL` in the profile it stores, and reports an unwritable
  config file without a traceback. `$CALLMODAL_CONFIG` in an existing directory no longer changes that directory's mode.
- Tables print `[...]` in data literally instead of reading it as markup.
- Install paths: `uv tool install`, `pipx install`, and `npx @callmodal/cli` (a launcher in `sdks/cli-npm`).
- `cm calls send`, `cm batches create` and `cm numbers buy` say what they are about to do (the number to call, how many
  recipients, the number to buy and that it is billed monthly) and ask before they spend money. `--yes`/`-y` skips the
  question; without it they refuse with exit code 2 when stdin is not a terminal, so scripts and CI jobs need `--yes`.
  `cm batches create --test-mode` dials nobody and does not ask.
