"""Entry point: wires up the FIRE MCPServer and runs it.

Transport is chosen via FIRE_MCP_TRANSPORT: "stdio" (default, for Claude Code / local
clients that launch this as a subprocess) or "streamable-http" (for a long-running hosted
instance reachable over HTTPS, e.g. for claude.ai's remote connectors).
"""

from __future__ import annotations

import os
import sys
from importlib.metadata import PackageNotFoundError, version

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import prompts, repo, resources, tools

# The SDK rejects request bodies over 4 MiB by default, which a full
# validate_batch call (tools.MAX_BATCH_RECORDS records) of wide records can
# exceed -- and the failure would then come from the transport, not from the
# tool's own size message. 16 MiB covers 1000 records of ~16 KB each.
MAX_REQUEST_BODY_SIZE = 16 * 1024 * 1024

try:
    _VERSION = version("suade-fire-mcp")
except PackageNotFoundError:  # running from a source tree without installing
    _VERSION = "0.0.0"

INSTRUCTIONS = """\
Read-only reference for the FIRE (Financial Regulatory) data standard: entity \
schemas, field definitions and enum values, worked examples, record and batch \
validation, and suggested mappings from internal field names to FIRE fields.

Typical order of use when mapping data onto FIRE:
- find_examples: how FIRE's reviewed examples represent a product type, with \
the enum values they use.
- list_fields / search_fields: what an entity holds, or where a concept lives.
- suggest_mapping: candidate FIRE fields for your own field names. These are \
automated name matches, not authoritative; confirm each with get_field \
(include_enum_definitions=true for enum fields) before relying on it.
- validate_record / validate_batch: check draft records. Use strict=true to \
catch misspelt field names. validate_batch only resolves *_id references \
within the same call, so keep related records together.

Schemas, field definitions and validation come directly from the published \
FIRE standard.
"""


async def health(request: Request) -> Response:
    return JSONResponse({"status": "ok", "version": _VERSION})


def create_server() -> MCPServer:
    """Build the FIRE MCPServer.

    Needs the FIRE checkout: tool input schemas list FIRE's entity and
    jurisdiction names, so they are read while the tools are registered.
    """
    mcp = MCPServer(
        "fire",
        title="FIRE data standard",
        version=_VERSION,
        website_url="https://github.com/SuadeLabs/suade-fire-mcp",
        instructions=INSTRUCTIONS,
    )
    resources.register(mcp)
    tools.register(mcp)
    prompts.register(mcp)
    mcp.custom_route("/health", methods=["GET"])(health)
    return mcp


def _split_env_list(name: str) -> list[str]:
    raw = os.environ.get(name) or ""
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if not items:
        raise RuntimeError(
            f"{name} is not set. Streamable HTTP transport requires it -- without an "
            f"explicit allow-list, every request from a real hostname is rejected. Set it "
            f"to a comma-separated list, e.g. {name}=fire-mcp.example.com."
        )
    return items


def _run_streamable_http(mcp: MCPServer) -> None:
    port = int(os.environ.get("PORT", "8000"))
    security = TransportSecuritySettings(
        allowed_hosts=_split_env_list("FIRE_MCP_ALLOWED_HOSTS"),
        allowed_origins=_split_env_list("FIRE_MCP_ALLOWED_ORIGINS"),
    )
    mcp.run(
        transport="streamable-http",
        # Every tool is a pure read of the baked-in FIRE checkout, so there is no
        # session state worth keeping -- and without it, requests survive machine
        # restarts and can land on any instance behind the load balancer.
        stateless_http=True,
        json_response=True,
        host="0.0.0.0",
        port=port,
        max_request_body_size=MAX_REQUEST_BODY_SIZE,
        transport_security=security,
    )


def main() -> None:
    # Fail fast with a readable message: an MCP client usually shows only the
    # server's stderr, and a traceback there hides the one line that matters.
    try:
        repo.root()
    except RuntimeError as exc:
        sys.exit(f"fire-mcp: {exc}")
    transport = os.environ.get("FIRE_MCP_TRANSPORT", "stdio")
    if transport not in ("stdio", "streamable-http"):
        raise RuntimeError(
            f"Unknown FIRE_MCP_TRANSPORT={transport!r}. Use 'stdio' or 'streamable-http'."
        )
    mcp = create_server()
    if transport == "stdio":
        mcp.run()
    else:
        _run_streamable_http(mcp)


if __name__ == "__main__":
    main()
