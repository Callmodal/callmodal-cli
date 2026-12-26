"""``cm numbers …``: search, buy, list, configure and release phone numbers (specs/26 §4)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from callmodal.models import NumberOrderPendingResponse
from cm_cli.confirm import confirm_spending
from cm_cli.context import client, printer
from cm_cli.errors import CliUsageError, handles_errors
from cm_cli.inputs import read_json_object, read_text_arg, runner_fields
from cm_cli.output import Column

app = typer.Typer(
    name="numbers", help="Search, buy, list, configure and release phone numbers.", no_args_is_help=True
)

SEARCH_MAX = 50
MAX_LIST = 1000

SEARCH_COLUMNS = (
    Column("Number", "phone_number"),
    Column("Locality", "locality"),
    Column("Region", "administrative_area"),
    Column("Type", "number_type"),
    Column("Features", "features"),
    Column("Monthly ($)", "monthly_price"),
    Column("Upfront ($)", "upfront_price"),
)

LIST_COLUMNS = (
    Column("Number", "phone_number"),
    Column("Label", "label"),
    Column("Status", "number_status"),
    Column("Type", "number_type"),
    Column("Capabilities", "capabilities"),
    Column("Pathway", "pathway_id"),
    Column("Persona", "persona_id"),
    Column("Monthly ($)", "monthly_price"),
)

NUMBER_FIELDS = (
    *LIST_COLUMNS,
    Column("Agent", "agent_id"),
    Column("Prompt", "prompt"),
    Column("BYO", "byo"),
    Column("Purchased", "purchased_at"),
)


class NumberType(StrEnum):
    """Kinds of phone numbers."""

    local = "local"
    toll_free = "toll_free"
    mobile = "mobile"
    national = "national"


class Capability(StrEnum):
    """Number capabilities the list can filter on."""

    voice = "voice"
    sms = "sms"


def given(values: dict[str, Any]) -> dict[str, Any]:
    """``values`` without the options left out."""
    return {key: value for key, value in values.items() if value is not None}


def configure_body(
    *,
    file: Path | None = None,
    pathway: str | None = None,
    persona: str | None = None,
    agent: str | None = None,
    voice: str | None = None,
    webhook: str | None = None,
    prompt: str | None = None,
) -> dict[str, Any]:
    """The inbound configuration update: the ``--file`` object updated by the flags (flags win)."""
    body = read_json_object(f"@{file}", "--file") if file is not None else {}
    body.update(runner_fields(pathway, "--pathway", "pathway", numeric=True))
    body.update(runner_fields(persona, "--persona", "persona", numeric=True))
    body.update(runner_fields(agent, "--agent", "agent", numeric=False))
    body.update(
        given(
            {
                "voice": voice,
                "webhook": webhook,
                "prompt": read_text_arg(prompt, "--prompt") if prompt is not None else None,
            }
        )
    )
    if not body:
        msg = "nothing to configure: pass --file or at least one setting (--pathway, --voice, …)"
        raise CliUsageError(msg)
    return body


@app.command()
@handles_errors
def search(
    ctx: typer.Context,
    area_code: Annotated[str | None, typer.Option("--area-code", help="Area code (e.g. 415).")] = None,
    country: Annotated[str | None, typer.Option("--country", help="ISO country code (default US).")] = None,
    sms: Annotated[bool, typer.Option("--sms", help="Only numbers that can send SMS.")] = False,
    contains: Annotated[str | None, typer.Option("--contains", help="Digits the number contains.")] = None,
    locality: Annotated[str | None, typer.Option("--locality", help="City.")] = None,
    region: Annotated[str | None, typer.Option("--region", help="State or province.")] = None,
    number_type: Annotated[NumberType | None, typer.Option("--type", help="Kind of number.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=SEARCH_MAX, help="Numbers to show.")] = 10,
) -> None:
    """Search numbers available to buy."""
    params = given(
        {
            "country_code": country,
            "area_code": area_code,
            "features": "voice,sms" if sms else None,
            "contains": contains,
            "locality": locality,
            "administrative_area": region,
            "number_type": number_type.value if number_type else None,
        }
    )
    with client(ctx) as sdk:
        found = sdk.numbers.available(limit=limit, **params)
    printer(ctx).table(found.numbers, SEARCH_COLUMNS, title="Available numbers")


@app.command()
@handles_errors
def buy(
    ctx: typer.Context,
    phone_number: Annotated[str | None, typer.Argument(help="Number to buy (E.164).")] = None,
    area_code: Annotated[
        str | None, typer.Option("--area-code", help="Buy the first number in this area.")
    ] = None,
    country: Annotated[str | None, typer.Option("--country", help="ISO country code (default US).")] = None,
    number_type: Annotated[NumberType | None, typer.Option("--type", help="Kind of number.")] = None,
    sms: Annotated[bool, typer.Option("--sms", help="Enable SMS on the number.")] = False,
    label: Annotated[str | None, typer.Option("--label", help="Label.")] = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Buy a number (billed monthly): an exact E.164 number, or the first available in --area-code; asks first
    unless --yes.
    """
    if (phone_number is None) == (area_code is None):
        msg = "give exactly one of a phone number or --area-code"
        raise CliUsageError(msg)
    body = given(
        {
            "phone_number": phone_number,
            "area_code": area_code,
            "country_code": country,
            "number_type": number_type.value if number_type else None,
            "sms": True if sms else None,
            "label": label,
        }
    )
    target = phone_number or f"the first available number in area code {area_code}"
    with client(ctx) as sdk:
        confirm_spending(f"Buy {target}? It is billed monthly until you release it.", yes=yes)
        bought = sdk.numbers.purchase_v1(**body)
    out = printer(ctx)
    if out.json_output:
        out.json(bought)
        return
    if isinstance(bought, NumberOrderPendingResponse):
        out.message(f"Order {bought.order_id} for {bought.phone_number} is pending")
        return
    out.message(f"Purchased {bought.phone_number} (order {bought.order_id})")


@app.command("list")
@handles_errors
def list_numbers(
    ctx: typer.Context,
    label: Annotated[str | None, typer.Option("--label", help="Only numbers with this label.")] = None,
    capability: Annotated[Capability | None, typer.Option("--capability", help="Voice or SMS.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LIST, help="Numbers to show.")] = 100,
) -> None:
    """List the org's phone numbers."""
    filters = given({"label": label, "capability": capability.value if capability else None})
    with client(ctx) as sdk:
        listed = sdk.numbers.inbound.list(limit=limit, **filters)
    printer(ctx).table(listed.inbound_numbers, LIST_COLUMNS, title="Phone numbers")


@app.command()
@handles_errors
def configure(
    ctx: typer.Context,
    phone_number: Annotated[str, typer.Argument(help="Number (E.164).")],
    pathway: Annotated[str | None, typer.Option("--pathway", help="Pathway ID[@version|label].")] = None,
    persona: Annotated[str | None, typer.Option("--persona", help="Persona ID[@version|label].")] = None,
    agent: Annotated[str | None, typer.Option("--agent", help="Agent ID[@version].")] = None,
    voice: Annotated[str | None, typer.Option("--voice", help="Voice name or id.")] = None,
    webhook: Annotated[str | None, typer.Option("--webhook", help="Post-call webhook URL.")] = None,
    prompt: Annotated[str | None, typer.Option("--prompt", help="Prompt, or @file to read it.")] = None,
    file: Annotated[
        Path | None, typer.Option("--file", help="JSON object of inbound settings (flags override it).")
    ] = None,
) -> None:
    """Change how a number answers calls."""
    body = configure_body(
        file=file, pathway=pathway, persona=persona, agent=agent, voice=voice, webhook=webhook, prompt=prompt
    )
    with client(ctx) as sdk:
        updated = sdk.numbers.inbound.update(phone_number, **body)
    printer(ctx).record(updated.inbound, NUMBER_FIELDS, raw=updated, title=f"Number {phone_number}")


@app.command()
@handles_errors
def release(
    ctx: typer.Context,
    phone_number: Annotated[str, typer.Argument(help="Number (E.164).")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Release a number (platform numbers go back to the carrier); asks first unless --yes."""
    if not yes:
        typer.confirm(f"Release {phone_number}? Calls to it stop being answered.", abort=True, err=True)
    with client(ctx) as sdk:
        released = sdk.numbers.inbound.release(phone_number)
    out = printer(ctx)
    if out.json_output:
        out.json(released)
        return
    out.message(released.message or f"Release of {phone_number} started.")
