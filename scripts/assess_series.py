"""Read a completed Element series through stdio MCP and save a portable evidence summary."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def assess(run_id, controls, mace):
    env = {"ELEMENT_HOME": os.environ["ELEMENT_HOME"]} if "ELEMENT_HOME" in os.environ else {}
    params = StdioServerParameters(command=sys.executable, args=["-m", "element.mcp_server"], env=env)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(name, **arguments):
            reply = await session.call_tool(name, arguments)
            if reply.isError:
                raise ValueError(reply.content[0].text)
            return reply.structuredContent

        run = await call("inspect_run", run_id=run_id)
        comparison = await call("compare_applications", run_id=run_id, control_material_ids=controls)
        evidence = {"run": run, "primary": comparison, "audits": {}, "diffraction": {}}
        if mace:
            evidence["mace"] = await call(
                "compare_applications", run_id=run_id, control_material_ids=controls, model="mace"
            )
        for row in comparison["rows"]:
            key = row["id"]
            evidence["audits"][key] = await call("audit_result", result_id=key)
            products = row.get("reaction", {}).get("products", [])
            if products:
                evidence["diffraction"][key] = await call(
                    "diffraction_contrast",
                    result_id=key,
                    control_result_ids=[p["id"] for p in products],
                )
        return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("control_material_ids", nargs="+")
    parser.add_argument("--mace", action="store_true", help="Include previously recorded MACE checks")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = asyncio.run(assess(args.run_id, args.control_material_ids, args.mace))
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(data["primary"]["summary"])
