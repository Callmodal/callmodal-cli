"""``cm mcp stdio``: the CallModal MCP server over stdin/stdout (specs/26 §4 and §5, Decision P18-T05b).

The server (``cm_mcp``) needs Python 3.12 and ships in the ``mcp`` extra (``pip install
'callmodal-cli[mcp]'``), so it is imported only when the command runs. Every tool call uses the resolved
credentials (flag > environment > profile). Stdout carries nothing but the protocol; errors go to stderr.
"""

from __future__ import annotations

import asyncio
import importlib
from types import ModuleType
from typing import Any

import typer

import callmodal
from callmodal import AsyncCallModal
from cm_cli.context import build_async_client, options, resolve
from cm_cli.errors import CliUsageError, handles_errors

app = typer.Typer(name="mcp", help="Run the CallModal MCP server.", no_args_is_help=True)

MISSING_EXTRA = "cm mcp stdio needs the MCP extra: pip install 'callmodal-cli[mcp]' (Python 3.12 only)"


def load_server_package() -> ModuleType:
    """The ``cm_mcp`` package; :class:`CliUsageError` when the ``mcp`` extra is not installed."""
    try:
        return importlib.import_module("cm_mcp")
    except ImportError as error:
        raise CliUsageError(MISSING_EXTRA) from error


async def run_stdio(server: Any) -> None:
    """Run ``server`` (an ``MCPServer``) on the process's stdin/stdout until stdin closes."""
    await server.run_stdio_async()


async def serve_stdio(package: ModuleType, client: AsyncCallModal) -> None:
    """Serve MCP on stdin/stdout until stdin closes, every call through ``client``."""
    async with client:
        server = package.build_server(package.StaticClient(client), version=callmodal.__version__)
        await run_stdio(server)


@app.command()
@handles_errors
def stdio(ctx: typer.Context) -> None:
    """Serve MCP over stdin/stdout, for Claude Desktop and other local MCP clients."""
    package = load_server_package()
    opts = options(ctx)
    auth = resolve(opts)
    client = build_async_client(opts, api_key=auth.api_key, base_url=auth.base_url, org_id=auth.org_id)
    asyncio.run(serve_stdio(package, client))
