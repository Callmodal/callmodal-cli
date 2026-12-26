# callmodal-cli — the `cm` command line

Command-line access to the CallModal API, built on the `callmodal` Python SDK (Python 3.11+). It installs two
equivalent commands: `cm` and `va`.

## Install

| With | Command | Needs |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | `uv tool install callmodal-cli` | uv (it fetches Python by itself) |
| [pipx](https://pipx.pypa.io/) | `pipx install callmodal-cli` | Python 3.11 or later |
| pip | `pip install callmodal-cli` | Python 3.11 or later, ideally in a virtual environment |
| npx, no install | `npx @callmodal/cli --help` | Node.js 20 or later, plus uv or pipx |

The npm package is a small launcher: it runs the Python CLI through `uvx` or `pipx run`, says so before the first
download, and stops with instructions when neither tool is present. To add the MCP server, install
`'callmodal-cli[mcp]'` on Python 3.12 exactly (`uv tool install --python 3.12 'callmodal-cli[mcp]'`).

Upgrade with `uv tool upgrade callmodal-cli` or `pipx upgrade callmodal-cli`; `cm --version` prints what you have.

## First steps

```bash
cm auth login                 # prompts for an API key (hidden), checks it with GET /v1/me, stores a profile
cm auth whoami
cm usage --by meter
cm doctor                     # checks versions, config file, credentials and the API
cm completion install         # tab completion for bash, zsh or fish
```

When something does not work, start with `cm doctor`. It contacts only the configured API (`GET /v1/health` and
`GET /v1/me`), shows where the API key came from (never the key), and exits 1 when a check fails. `--json` prints the
report for scripts and support requests.

## Profiles

`cm auth login` reads the key from a hidden prompt. In scripts, set `CALLMODAL_API_KEY` instead of storing a profile;
`--api-key` works too, but leaves the key in your shell history. A profile remembers the API it was checked against
(`--base-url`, else `$CALLMODAL_BASE_URL`).

Profiles live in `~/.config/callmodal/config.toml` (or `$XDG_CONFIG_HOME/callmodal/config.toml`, or the file named
by `$CALLMODAL_CONFIG`), written with mode 0600:

```toml
default_profile = "default"

[profiles.default]
api_key = "cm_live_..."

[profiles.staging]
api_key = "cm_test_..."
base_url = "https://staging.api.example"
org_id = "0192f1d2-7b3c-7a10-9c4e-5d6f7a8b9c0d"
```

| Command | What it does |
|---|---|
| `cm auth login [--profile NAME] [--api-key KEY] [--base-url URL] [--org ID] [--default]` | Validate and store a profile |
| `cm auth logout [--profile NAME] [--all]` | Remove profiles |
| `cm auth whoami` | Principal, org, role and scopes of the current credentials |
| `cm auth profiles` | Stored profiles (keys masked, `*` = default) |
| `cm calls send\|list\|get\|stop\|watch\|recording` | Send, inspect, follow and download calls (below) |
| `cm batches create\|list\|get\|stop\|logs` | CSV batch campaigns (below) |
| `cm usage [--from ISO] [--to ISO] [--by day\|meter\|day,meter] [--meter M]` | Metered usage (default: last 30 days) |
| `cm doctor` | Check versions, config file, credentials and the API |
| `cm completion show\|install [--shell bash\|zsh\|fish]` | Shell completion |

## Calls

```bash
cm calls send --to +14155550123 --pathway PW-1a2b@3 --data name=Mike --wait   # tail live events, then the summary
cm calls send --to +14155550123 --task @task.txt --voice Karen --data-json @vars.json --metadata crm_id=42
cm calls list --status completed --direction outbound --limit 50
cm calls get <call_id> --transcript
cm calls watch <call_id> [--from-seq 57]          # coloured live events; --json prints one JSON object per line
cm calls recording <call_id> -o call.wav [--channel caller|agent] [--force]
cm calls stop <call_id>
```

`--pathway`/`--persona`/`--agent` take `ID` or `ID@version` (a number, or a label such as `production`). `--task`,
`--data-json` and `--global` read a file when the value starts with `@`. `--data k=v` entries are applied on top of
`--data-json`. With `--json --wait` stdout holds only the final Call Object. Recordings are downloaded from the
signed storage link without sending your API key.

`send` asks before it calls: it names the number and says that the call is real and billed. See
[Confirmations](#confirmations).

## Batches

```bash
cm batches create --csv leads.csv --map phone_number=Phone --map request_data.name=Name \
  --global @global.json --label "Friday" --start-at 2026-12-10T09:00 --timezone America/New_York --wait
cm batches list --limit 50
cm batches get <batch_id>
cm batches logs <batch_id> --status failed
cm batches stop <batch_id> [--hangup-active]
```

`--map field=Column` names the CSV column of each field (dotted fields nest; `phone_number` is required).
`--wait` polls every `--poll-interval` seconds (default 5) until the batch is `completed`, `stopped` or `failed`, and
exits 1 when it failed. `create` counts the rows with a phone number and asks before it uploads the file, unless
you pass `--yes` or `--test-mode` (which dials nobody). See [Confirmations](#confirmations).

## Pathways

```bash
cm pathways list --search pasta --limit 20
cm pathways get <pathway_id> [--version 3|draft|production|staging]
cm pathways pull <pathway_id> -o pathway.json [--version 3] [--force]   # canonical JSON; stdout without -o
cm pathways push pathway.json                      # create a new pathway from the file
cm pathways push pathway.json --id <pathway_id>    # replace the draft of an existing pathway
cm pathways publish <pathway_id> [--promote staging] [--version 4 | --label "Spring menu"] [--no-run-regression]
cm pathways test <pathway_id> -m "I want to order" -m "Large"   # scripted turns, then exit
cm pathways test <pathway_id> [--version draft] [--data name=Mike] [--start-node start]   # interactive chat
cm pathways tests run <pathway_id> [--test <test_id> ...] [--timeout 1800]   # exit 1 unless every test passed
```

`pull` writes sorted, indented JSON without `exported_at`, so pulling the same version twice gives identical bytes
(good for git). `push` prints the validation result; the draft is saved even when it has errors. `--label` saves the
draft as a named version and publishes that version. In the chat, `/reset` starts over and `/exit` (or Ctrl-D) ends
it; each turn prints the routing and extraction logs. `--json` prints one JSON object per turn.

## Tools, knowledge bases, voices

```bash
cm tools list [--search avail]
cm tools get <tool_id>
cm tools create --file tool.json
cm tools test <tool_id> --input '{"party_size": 4}' [--variables @vars.json]   # exit 1 when the call failed
cm kb list [--type FILE|WEB_SCRAPE|TEXT] [--status COMPLETED]
cm kb create "Product docs" [--description "Manuals"]
cm kb upload <kb_id> manual.pdf faq.md            # 1-20 files
cm kb crawl <kb_id> https://docs.bellapasta.com [--max-pages 50] [--max-depth 2] [--include '/guide/*'] [--exclude …]
cm kb crawl <kb_id> https://docs.bellapasta.com/faq --page-only   # just that page
cm kb chat <kb_id> "How do I reset the device?" [--top-k 5]
cm voices list [--filter warm] [--scope platform|org|all] [--language en] [--gender female] [--tag curated]
cm voices clone --name "Front desk" sample1.mp3 sample2.wav [--label accent=american] [--language en]
cm voices preview <voice_id> "Hello, thanks for calling" [-o hello.mp3] [--format ulaw_8000] [--force]
```

## Numbers

```bash
cm numbers search --area-code 415 [--country US] [--sms] [--contains 55] [--type local|toll_free|mobile|national]
cm numbers buy +14155550123 [--sms] [--label Support] [--yes]
cm numbers buy --area-code 415                     # the first available number in the area
cm numbers list [--label Support] [--capability sms]
cm numbers configure +14155550123 --pathway <pathway_id>@production [--voice Karen] [--webhook https://…]
cm numbers configure +14155550123 --file inbound.json --prompt @prompt.txt   # flags override the file
cm numbers release +14155550123 [--yes]
```

`buy` takes either a number or `--area-code`. A purchase whose carrier order is still pending prints the order id
and exits 0. `buy` (billed monthly until you release the number) and `release` ask for confirmation unless `--yes`;
declining exits 1.

## Webhooks on your machine

```bash
cm webhooks listen --forward-to http://localhost:3000/hooks [--events call.*] [--events sms.received,batch.*]
cm webhooks listen --forward-to http://localhost:3000/hooks --max-events 1 --json   # scripts and CI
```

`listen` streams your org's live events and POSTs each one, byte for byte, to the local URL with the same headers
a real delivery carries. No tunnel is needed. It signs them with a CLI-specific secret (`whsec_cli_...`) that it
prints at startup: configure your local receiver with that secret, never with the org signing secret (which
`listen` never sees). The CLI secret is derived for your API key or user, stays the same between sessions, and
changes when the org signing secret is rotated. It cannot verify real deliveries. Each forward prints
`HH:MM:SS  <type>  <event id>  -> <status> (<ms> ms)`. Failed forwards are reported, not retried. A closed stream
is reopened after 2 s. Ctrl-C stops.

## MCP server

```bash
uv tool install --python 3.12 'callmodal-cli[mcp]'   # the MCP server needs Python 3.12 exactly
cm mcp stdio
```

`cm mcp stdio` runs the CallModal MCP server (14 tools such as `send_call`, `get_call` and `update_pathway`,
pathway and transcript resources, the `design_pathway` prompt) on stdin/stdout with your current credentials, so
a local MCP client can place and manage calls. Stdout carries only the protocol; errors go to stderr. Claude
Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "callmodal": {
      "command": "cm",
      "args": ["mcp", "stdio"],
      "env": { "CALLMODAL_API_KEY": "cm_live_..." }
    }
  }
}
```

Leave out `env` to use your `cm auth login` profile. Remote clients can use the streamable HTTP endpoint
`https://api.callmodal.com/v1/mcp` with `Authorization: Bearer <api key>` instead; the key needs the `mcp` scope
plus the scopes of the tools it calls.

Without the CLI, `uvx cm-mcp` runs the same server with `CALLMODAL_API_KEY`.

## Confirmations

**These commands cost money or reach real people:** `calls send` and `batches create` place real phone calls, and
`numbers buy` buys a phone number that is billed monthly. Each says what it is about to do and asks first:

```text
Call 1200 recipients from leads.csv? This places real phone calls, billed to your balance. [y/N]:
```

Anything but `y` stops the command with exit code 1 and sends nothing. `--yes` (`-y`) skips the question. Without
`--yes` the answer has to come from a terminal: in a script, a CI job or a pipe the command refuses with exit code 2
instead of reading an answer from stdin, so add `--yes` there once you are sure. The recipient count is the number of
CSV rows with a phone number; the API may still skip some of them (invalid, duplicate or do-not-call numbers). The
question goes to stderr, so `--json` output stays clean. `numbers release` asks too, unless you pass `--yes`.

## Global options

`--profile/-p`, `--api-key`, `--base-url`, `--org`, `--json` (raw JSON on stdout), `--no-color`, `--version`.
Each setting resolves as flag > environment (`CALLMODAL_API_KEY`, `CALLMODAL_BASE_URL`, `CALLMODAL_ORG_ID`,
`CALLMODAL_PROFILE`) > profile > default.

Exit codes: `0` success, `1` API error (printed with its code and request id), `2` usage error.

## Command reference

Generated from the CLI's help; `cm <command> --help` prints the same.

<!-- BEGIN command reference: generated by sdks/cli/scripts/gen_command_reference.py -->

Global options go before the command (`cm --json calls list`).

| Global option | Description |
|---|---|
| `-p, --profile <str>` | Profile to use (default: $CALLMODAL_PROFILE). |
| `--api-key <str>` | API key (overrides $CALLMODAL_API_KEY and the profile). |
| `--base-url <str>` | API base URL (overrides $CALLMODAL_BASE_URL). |
| `--org <str>` | Org id to act in (sent as X-CM-Org-Id). |
| `--json` | Print raw JSON instead of tables. |
| `--no-color` | Disable coloured output. |
| `--version` | Print the version and exit. |

### `cm usage`

Show metered usage (quantity and price) per UTC day and/or meter.

```text
cm usage [OPTIONS]
```

| Option | Description |
|---|---|
| `--from <str>` | Window start (ISO 8601; default: 30 days before --to). |
| `--to <str>` | Window end, exclusive (ISO 8601; default: now). |
| `--by <day\|meter\|day,meter>` | Group rows by day, meter, or both. [default: day] |
| `--meter <str>` | Only this meter (e.g. tts_characters). |

### `cm doctor`

Check versions, the config file, credentials and the API; exit 1 when a check fails.

Only the configured CallModal API is contacted (GET /v1/health and GET /v1/me).

```text
cm doctor [OPTIONS]
```

### `cm auth login`

Validate an API key with GET /v1/me and store it as a profile (file mode 0600).

The profile remembers the API it was checked against: --base-url, else $CALLMODAL_BASE_URL.

```text
cm auth login [OPTIONS]
```

| Option | Description |
|---|---|
| `-p, --profile <str>` | Profile name to store. |
| `--api-key <str>` | API key (prompted when omitted). |
| `--base-url <str>` | API base URL of the profile. |
| `--org <str>` | Org id the profile acts in. |
| `--default` | Make this the default profile. |

### `cm auth logout`

Remove a stored profile (the selected one by default) or all of them.

```text
cm auth logout [OPTIONS]
```

| Option | Description |
|---|---|
| `-p, --profile <str>` | Profile to remove. |
| `--all` | Remove every profile. |

### `cm auth whoami`

Show the principal, org, role and scopes the current credentials act as.

```text
cm auth whoami [OPTIONS]
```

### `cm auth profiles`

List stored profiles (API keys masked); `*` marks the default.

```text
cm auth profiles [OPTIONS]
```

### `cm calls send`

Send an outbound call (a real, billed phone call); asks first unless --yes.

```text
cm calls send [OPTIONS]
```

| Option | Description |
|---|---|
| `--to <str>` | Number to call (E.164). [required] |
| `--from <str>` | Caller id (E.164). |
| `--pathway <str>` | Pathway ID[@version\|label]. |
| `--persona <str>` | Persona ID[@version\|label]. |
| `--agent <str>` | Agent ID[@version]. |
| `--task <str>` | Task prompt, or @file to read it. |
| `--voice <str>` | Voice name or id. |
| `--first-sentence <str>` | Opening line. |
| `--record / --no-record` | Record the call. |
| `--max-duration <float>` | Maximum length in minutes. |
| `--webhook <str>` | Post-call webhook URL. |
| `--data <list[str]>` | request_data entry key=value (repeatable). |
| `--data-json <str>` | request_data as a JSON object, or @file. |
| `--metadata <list[str]>` | metadata entry key=value (repeatable). |
| `--wait` | Tail live events until the call completes. |
| `-y, --yes` | Do not ask for confirmation. |

### `cm calls list`

List calls, newest first.

```text
cm calls list [OPTIONS]
```

| Option | Description |
|---|---|
| `--status <str>` | Call status (e.g. completed). |
| `--to <str>` | Callee number (E.164). |
| `--from <str>` | Caller id (E.164). |
| `--direction <outbound\|inbound\|web>` | Call direction. |
| `--batch <str>` | Batch id. |
| `--pathway <str>` | Pathway id. |
| `--start-date <str>` | Created on or after (date). |
| `--end-date <str>` | Created on or before (date). |
| `--answered-by <human\|voicemail\|ivr\|unknown\|no-answer\|fax>` | Answering-machine detection outcome. |
| `--q <str>` | Search text. |
| `--limit <int range>` | Calls to show. [default: 20; 1<=x<=1000] |

### `cm calls get`

Show one call (with --json: the whole Call Object, transcript included).

```text
cm calls get [OPTIONS] {call_id}
```

| Argument | Description |
|---|---|
| `call_id <str>` | Call id. [required] |

| Option | Description |
|---|---|
| `--transcript` | Also print the transcript. |

### `cm calls stop`

Hang up a call.

```text
cm calls stop [OPTIONS] {call_id}
```

| Argument | Description |
|---|---|
| `call_id <str>` | Call id. [required] |

### `cm calls watch`

Tail a call's live events until the server closes the stream (--json: one JSON object per line).

```text
cm calls watch [OPTIONS] {call_id}
```

| Argument | Description |
|---|---|
| `call_id <str>` | Call id. [required] |

| Option | Description |
|---|---|
| `--from-seq <int range>` | Resume after this event seq. [x>=0] |

### `cm calls recording`

Download a call's recording (WAV).

```text
cm calls recording [OPTIONS] {call_id}
```

| Argument | Description |
|---|---|
| `call_id <str>` | Call id. [required] |

| Option | Description |
|---|---|
| `-o, --output <path>` | File to write (default: <call_id>.wav). |
| `--channel <mixed\|caller\|agent>` | Audio channel(s). [default: mixed] |
| `--force` | Overwrite an existing file. |

### `cm batches create`

Create a batch from a CSV file (real, billed phone calls); asks first unless --yes or --test-mode.

```text
cm batches create [OPTIONS]
```

| Option | Description |
|---|---|
| `--csv <file>` | CSV file of the calls. [required] |
| `--map <list[str]>` | field=Column (repeatable; dotted fields nest, e.g. request_data.name). [required] |
| `--global <str>` | Send Call parameters shared by every row: JSON or @file. |
| `--label <str>` | Batch label. |
| `--start-at <str>` | Start time (ISO 8601). |
| `--timezone <str>` | Schedule time zone (IANA). |
| `--status-webhook <str>` | Batch status webhook URL. |
| `--test-mode` | Validate every row without dialing. |
| `--wait` | Poll until the batch ends. |
| `--poll-interval <float range>` | Seconds between polls with --wait. [default: 5.0; x>=1.0] |
| `-y, --yes` | Do not ask for confirmation. |

### `cm batches list`

List batches, newest first.

```text
cm batches list [OPTIONS]
```

| Option | Description |
|---|---|
| `--limit <int range>` | Batches to show. [default: 20; 1<=x<=1000] |

### `cm batches get`

Show one batch with its counters and analysis.

```text
cm batches get [OPTIONS] {batch_id}
```

| Argument | Description |
|---|---|
| `batch_id <str>` | Batch id. [required] |

### `cm batches stop`

Stop a batch: pending items are canceled; calls in progress finish unless --hangup-active.

```text
cm batches stop [OPTIONS] {batch_id}
```

| Argument | Description |
|---|---|
| `batch_id <str>` | Batch id. [required] |

| Option | Description |
|---|---|
| `--hangup-active` | Also hang up the calls in progress. |

### `cm batches logs`

The batch's items in ordinal order with their last call.

```text
cm batches logs [OPTIONS] {batch_id}
```

| Argument | Description |
|---|---|
| `batch_id <str>` | Batch id. [required] |

| Option | Description |
|---|---|
| `--status <pending\|skipped\|dispatched\|completed\|failed\|canceled>` | Only items in this status. |
| `--limit <int range>` | Items to show. [default: 50; 1<=x<=100000] |

### `cm pathways list`

List pathways, newest first.

```text
cm pathways list [OPTIONS]
```

| Option | Description |
|---|---|
| `--search <str>` | Name contains this text. |
| `--folder <str>` | Folder id. |
| `--limit <int range>` | Pathways to show. [default: 100; 1<=x<=1000] |

### `cm pathways get`

Show one pathway version (with --json: the graph too).

```text
cm pathways get [OPTIONS] {pathway_id}
```

| Argument | Description |
|---|---|
| `pathway_id <str>` | Pathway id. [required] |

| Option | Description |
|---|---|
| `--version <str>` | Version number, draft, production or staging. |

### `cm pathways pull`

Export a pathway version as canonical JSON (byte-identical for the same version).

```text
cm pathways pull [OPTIONS] {pathway_id}
```

| Argument | Description |
|---|---|
| `pathway_id <str>` | Pathway id. [required] |

| Option | Description |
|---|---|
| `-o, --output <path>` | File to write (default: stdout). |
| `--version <str>` | Version number, draft, production or staging. |
| `--force` | Overwrite an existing file. |

### `cm pathways push`

Create a pathway from a JSON file, or replace an existing pathway's draft with it.

```text
cm pathways push [OPTIONS] {source}
```

| Argument | Description |
|---|---|
| `source <path>` | Pathway JSON file (e.g. from `cm pathways pull`). [required] |

| Option | Description |
|---|---|
| `--id <str>` | Update this pathway's draft instead of creating a pathway. |

### `cm pathways publish`

Publish a version to production or staging.

```text
cm pathways publish [OPTIONS] {pathway_id}
```

| Argument | Description |
|---|---|
| `pathway_id <str>` | Pathway id. [required] |

| Option | Description |
|---|---|
| `--promote <production\|staging>` | Environment to pin (default: production). |
| `--version <int range>` | Version to publish (default: the draft). [x>=1] |
| `--label <str>` | Save the draft as a version with this name, then publish it. |
| `--run-regression / --no-run-regression` | Gate on the regression suite. |

### `cm pathways test`

Chat with a pathway in text with per-turn logs (a REPL unless only --message turns are given).

```text
cm pathways test [OPTIONS] {pathway_id}
```

| Argument | Description |
|---|---|
| `pathway_id <str>` | Pathway id. [required] |

| Option | Description |
|---|---|
| `--version <str>` | Version number, draft, production or staging. |
| `-m, --message <list[str]>` | Caller message to send (repeatable, in order). |
| `-i, --interactive` | Keep chatting after the --message turns. |
| `--data <list[str]>` | request_data entry key=value (repeatable). |
| `--start-node <str>` | Node to start at. |

### `cm pathways tests run`

Run the pathway's unit tests and wait for the result; exit code 1 unless every test passed.

```text
cm pathways tests run [OPTIONS] {pathway_id}
```

| Argument | Description |
|---|---|
| `pathway_id <str>` | Pathway id. [required] |

| Option | Description |
|---|---|
| `--version <str>` | Version number, draft, production or staging. |
| `--test <list[str]>` | Run only this unit test id (repeatable). |
| `--poll-interval <float range>` | Seconds between polls. [default: 2.0; x>=0.1] |
| `--timeout <float range>` | Give up after this many seconds. [default: 1800.0; x>=1.0] |

### `cm tools list`

List tools, newest first.

```text
cm tools list [OPTIONS]
```

| Option | Description |
|---|---|
| `--search <str>` | Name contains this text. |
| `--limit <int range>` | Tools to show. [default: 100; 1<=x<=1000] |

### `cm tools get`

Show one tool.

```text
cm tools get [OPTIONS] {tool_id}
```

| Argument | Description |
|---|---|
| `tool_id <str>` | Tool id (TL-…). [required] |

### `cm tools create`

Create a tool from a JSON definition.

```text
cm tools create [OPTIONS]
```

| Option | Description |
|---|---|
| `--file <str>` | JSON file of the tool definition. [required] |

### `cm tools test`

Call the tool once with sample input; exit code 1 when the call failed.

```text
cm tools test [OPTIONS] {tool_id}
```

| Argument | Description |
|---|---|
| `tool_id <str>` | Tool id (TL-…). [required] |

| Option | Description |
|---|---|
| `--input <str>` | The tool input: a JSON object, or @file. |
| `--variables <str>` | Call variables: a JSON object, or @file. |

### `cm kb list`

List knowledge bases, newest first.

```text
cm kb list [OPTIONS]
```

| Option | Description |
|---|---|
| `--type <FILE\|WEB_SCRAPE\|TEXT>` | Knowledge base type. |
| `--status <PROCESSING\|COMPLETED\|FAILED>` | Ingestion status. |
| `--limit <int range>` | Knowledge bases to show. [default: 100; 1<=x<=1000] |

### `cm kb create`

Create an empty knowledge base.

```text
cm kb create [OPTIONS] {name}
```

| Argument | Description |
|---|---|
| `name <str>` | Knowledge base name. [required] |

| Option | Description |
|---|---|
| `--description <str>` | Description. |

### `cm kb upload`

Upload documents into a knowledge base; ingestion continues in the background.

```text
cm kb upload [OPTIONS] {kb_id} {files}...
```

| Argument | Description |
|---|---|
| `kb_id <str>` | Knowledge base id (KB-…). [required] |
| `files... <list[Path]>` | Files to add (pdf, txt, md, docx, html, csv; 1-20). [required] |

### `cm kb crawl`

Add a web site (same-site crawl from URL) or a single page to a knowledge base.

```text
cm kb crawl [OPTIONS] {kb_id} {url}
```

| Argument | Description |
|---|---|
| `kb_id <str>` | Knowledge base id (KB-…). [required] |
| `url <str>` | Start URL. [required] |

| Option | Description |
|---|---|
| `--max-pages <int range>` | Pages to store at most. [x>=1] |
| `--max-depth <int range>` | Link depth at most. [x>=0] |
| `--include <list[str]>` | Only URLs matching this pattern (repeatable). |
| `--exclude <list[str]>` | Skip URLs matching this pattern (repeatable). |
| `--page-only` | Add only this page, without crawling. |

### `cm kb chat`

Ask the knowledge base a question; the answer cites its sources as [n].

```text
cm kb chat [OPTIONS] {kb_id} {question}
```

| Argument | Description |
|---|---|
| `kb_id <str>` | Knowledge base id (KB-…). [required] |
| `question <str>` | The question. [required] |

| Option | Description |
|---|---|
| `--top-k <int range>` | Excerpts to retrieve. [x>=1] |

### `cm voices list`

List voices, newest first.

```text
cm voices list [OPTIONS]
```

| Option | Description |
|---|---|
| `--filter <str>` | Name or description contains this text. |
| `--scope <all\|platform\|org>` | Platform voices, the org's, or all. |
| `--language <str>` | Language code (e.g. en). |
| `--gender <str>` | Gender. |
| `--tag <str>` | Tag. |
| `--limit <int range>` | Voices to show. [default: 100; 1<=x<=1000] |

### `cm voices clone`

Clone a voice from audio samples; it is ready once its clone status is no longer processing.

```text
cm voices clone [OPTIONS] {files}...
```

| Argument | Description |
|---|---|
| `files... <list[Path]>` | Audio samples (mp3, wav, m4a, ogg, flac, webm; 1-25). [required] |

| Option | Description |
|---|---|
| `--name <str>` | Name of the new voice. [required] |
| `--description <str>` | Description. |
| `--label <list[str]>` | Label key=value, e.g. accent=american (repeatable). |
| `--language <list[str]>` | Language code (repeatable; default en). |
| `--remove-background-noise` | Clean the samples before cloning. |

### `cm voices preview`

Render a voice preview and save it to a file.

```text
cm voices preview [OPTIONS] {voice_id} {text}
```

| Argument | Description |
|---|---|
| `voice_id <str>` | Voice id or name. [required] |
| `text <str>` | Text to speak (at most 300 characters). [required] |

| Option | Description |
|---|---|
| `-o, --output <path>` | File to write (default: <voice_id>.mp3). |
| `--format <mp3_44100_128\|ulaw_8000>` | Audio format. [default: mp3_44100_128] |
| `--force` | Overwrite an existing file. |

### `cm numbers search`

Search numbers available to buy.

```text
cm numbers search [OPTIONS]
```

| Option | Description |
|---|---|
| `--area-code <str>` | Area code (e.g. 415). |
| `--country <str>` | ISO country code (default US). |
| `--sms` | Only numbers that can send SMS. |
| `--contains <str>` | Digits the number contains. |
| `--locality <str>` | City. |
| `--region <str>` | State or province. |
| `--type <local\|toll_free\|mobile\|national>` | Kind of number. |
| `--limit <int range>` | Numbers to show. [default: 10; 1<=x<=50] |

### `cm numbers buy`

Buy a number (billed monthly): an exact E.164 number, or the first available in --area-code; asks first unless --yes.

```text
cm numbers buy [OPTIONS] [phone_number]
```

| Argument | Description |
|---|---|
| `phone_number <str>` | Number to buy (E.164). |

| Option | Description |
|---|---|
| `--area-code <str>` | Buy the first number in this area. |
| `--country <str>` | ISO country code (default US). |
| `--type <local\|toll_free\|mobile\|national>` | Kind of number. |
| `--sms` | Enable SMS on the number. |
| `--label <str>` | Label. |
| `-y, --yes` | Do not ask for confirmation. |

### `cm numbers list`

List the org's phone numbers.

```text
cm numbers list [OPTIONS]
```

| Option | Description |
|---|---|
| `--label <str>` | Only numbers with this label. |
| `--capability <voice\|sms>` | Voice or SMS. |
| `--limit <int range>` | Numbers to show. [default: 100; 1<=x<=1000] |

### `cm numbers configure`

Change how a number answers calls.

```text
cm numbers configure [OPTIONS] {phone_number}
```

| Argument | Description |
|---|---|
| `phone_number <str>` | Number (E.164). [required] |

| Option | Description |
|---|---|
| `--pathway <str>` | Pathway ID[@version\|label]. |
| `--persona <str>` | Persona ID[@version\|label]. |
| `--agent <str>` | Agent ID[@version]. |
| `--voice <str>` | Voice name or id. |
| `--webhook <str>` | Post-call webhook URL. |
| `--prompt <str>` | Prompt, or @file to read it. |
| `--file <path>` | JSON object of inbound settings (flags override it). |

### `cm numbers release`

Release a number (platform numbers go back to the carrier); asks first unless --yes.

```text
cm numbers release [OPTIONS] {phone_number}
```

| Argument | Description |
|---|---|
| `phone_number <str>` | Number (E.164). [required] |

| Option | Description |
|---|---|
| `-y, --yes` | Do not ask for confirmation. |

### `cm webhooks listen`

Forward the org's live events to a local URL, signed with your CLI secret (whsec_cli_...).

```text
cm webhooks listen [OPTIONS]
```

| Option | Description |
|---|---|
| `--forward-to <str>` | Local URL to POST every event to, e.g. http://localhost:3000/hooks. [required] |
| `--events <list[str]>` | Event type globs (repeatable or comma-separated; default every type). |
| `--max-events <int range>` | Exit after forwarding this many events. [x>=1] |
| `--timeout <float range>` | Seconds to wait for the local URL to answer. [default: 10.0; x>=0.1] |

### `cm mcp stdio`

Serve MCP over stdin/stdout, for Claude Desktop and other local MCP clients.

```text
cm mcp stdio [OPTIONS]
```

### `cm completion show`

Print the completion script (e.g. `eval "$(cm completion show --shell bash)"`).

```text
cm completion show [OPTIONS]
```

| Option | Description |
|---|---|
| `--shell <bash\|zsh\|fish>` | bash, zsh or fish (default: from $SHELL). |

### `cm completion install`

Write the completion script and source it from the shell's startup file.

```text
cm completion install [OPTIONS]
```

| Option | Description |
|---|---|
| `--shell <bash\|zsh\|fish>` | bash, zsh or fish (default: from $SHELL). |

<!-- END command reference -->
