"""Start the workstation service or check the local MCP command for the macOS app."""

import argparse
import asyncio
import json
import os
import subprocess
import time
from urllib.request import urlopen

from element import storage as st

URL = "http://127.0.0.1:8765"


def alive():
    try:
        with urlopen(URL + "/api/health", timeout=1) as r:
            return json.load(r).get("application") == "element-lab"
    except (ValueError, OSError):
        return False


def ensure_service():
    st.home().mkdir(mode=0o700, parents=True, exist_ok=True)
    if alive():
        return
    with (st.home() / "server.log").open("ab") as log:
        backend = subprocess.Popen(
            [st.ROOT / ".venv/bin/element", "serve"],
            cwd=st.ROOT,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            env={**os.environ, "ELEMENT_HOME": str(st.home())},
        )
        for _ in range(180):
            if alive():
                return
            if backend.poll() is not None:
                break
            time.sleep(0.25)
    raise SystemExit(f"Could not start Element. See {st.home()}/server.log and check port 8765.")


async def check_mcp():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=str(st.ROOT / ".venv/bin/element-mcp"), env={"ELEMENT_HOME": str(st.home())}
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        reply = await client.call_tool("inventory", {"limit": 1})
        if reply.isError or not reply.structuredContent:
            raise RuntimeError("MCP could not read the material registry.")
        return {
            "materials": reply.structuredContent["total_matches"],
            "tools": [
                {"name": t.name, "readOnly": bool(t.annotations and t.annotations.readOnlyHint)}
                for t in tools
            ],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Ensure the local service is running")
    mode.add_argument("--check-mcp", action="store_true", help="Test stdio and read inventory")
    args = parser.parse_args()
    if args.check_mcp:
        print(json.dumps(asyncio.run(asyncio.wait_for(check_mcp(), 30))))
    elif args.check:
        ensure_service()
        print(URL)
    else:
        subprocess.run([st.ROOT / "Element.command"], check=True)
