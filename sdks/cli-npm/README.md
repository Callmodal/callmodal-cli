# @callmodal/cli

Run `cm`, the [CallModal](https://callmodal.com) command line, with npx:

```bash
npx @callmodal/cli --help
npx @callmodal/cli auth login
npx @callmodal/cli calls list --limit 5
```

`cm` is a Python program ([`callmodal-cli`](https://docs.callmodal.com/sdks/cli/) on PyPI). This package is a small
launcher with no dependencies and no bundled binaries. It needs Node.js 20 or later and one of:

1. [uv](https://docs.astral.sh/uv/getting-started/installation/): runs the CLI with `uvx` (preferred; uv also
   provides Python), or
2. [pipx](https://pipx.pypa.io/stable/installation/): runs it with `pipx run` (needs Python 3.11 or later).

Each release of this package pins one version of the CLI. uvx or pipx downloads that version from PyPI into its own
cache the first time; the launcher prints a line on stderr naming the version and the tool before it starts. With neither
tool installed it prints how to get one, downloads nothing, and exits with code 127.

`cm mcp stdio` (the local MCP server) runs with the `mcp` extra on Python 3.12, which uv fetches by itself and pipx
expects as `python3.12`.

Set `CALLMODAL_CM=/path/to/cm` to run a CLI you installed yourself. The launcher does not use a `cm` it happens to
find on `PATH`, because other tools use that name too. If you use the CLI often, install it directly with
`uv tool install callmodal-cli` or `pipx install callmodal-cli`.
