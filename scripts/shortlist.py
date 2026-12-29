"""Run a bounded follow-up queue via the same MCP tools available to an agent."""

import argparse
import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify(run_id, kind, limit):
    env = {"ELEMENT_HOME": os.environ["ELEMENT_HOME"]} if "ELEMENT_HOME" in os.environ else {}
    params = StdioServerParameters(command=sys.executable, args=["-m", "element.mcp_server"], env=env)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()

        async def call(name, **args):
            out = await client.call_tool(name, args)
            if out.isError:
                raise ValueError(out.content[0].text)
            return out.structuredContent

        report = await call("acoustic_report", run_id=run_id)
        hits = sorted(
            (r for r in report["rows"] if r["id"] in report["clamped_hits"]),
            key=lambda r: -r["clamped"]["gain_pct"],
        )
        print("Selected", [r["name"] for r in hits[:limit]], flush=True)
        slots = asyncio.Semaphore(2 if kind in ("chgnet", "mace") else 1)

        async def one(row):
            async with slots:
                if (
                    kind in ("chgnet", "mace")
                    and kind in row
                    or kind == "dft"
                    and row["dft"]
                    or kind == "dft_optical"
                    and any("optical" in d for d in row["dft"])
                ):
                    return
                started = await call("verify_material", result_id=row["id"], kind=kind)
                print(started, flush=True)
                deadline = asyncio.get_running_loop().time() + 3600
                while True:
                    if asyncio.get_running_loop().time() > deadline:
                        raise TimeoutError(
                            f"Client stopped waiting. Inspect ticket {started['ticket']}"
                        )
                    await asyncio.sleep(5)
                    data = await call("verification_status", ticket=started["ticket"])
                    if data["status"] not in ("running", "queued"):
                        print(data, flush=True)
                        return data["status"]

        results = await asyncio.gather(*(one(row) for row in [report["rows"][0], *hits[:limit]]))
        if "failed" in results:
            raise RuntimeError("One or more checks failed. Review the ticket diagnostics.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("kind", choices=["chgnet", "mace", "dft", "dft_optical"])
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    asyncio.run(verify(args.run_id, args.kind, args.limit))
