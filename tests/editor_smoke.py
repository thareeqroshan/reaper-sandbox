"""Exercise the installed wheel and its actual stdio protocol against REAPER."""

import asyncio
import base64
import os
import sys
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    server = StdioServerParameters(command=sys.executable,
                                   args=["-I", "-m", "reaper_sandbox.editor"], env=dict(os.environ))
    async with stdio_client(server) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=150)) as client:
            await client.initialize()
            assert {"run_lua", "build_session"} <= {t.name for t in (await client.list_tools()).tools}
            for name, args in [
                ("build_session", {}),
                ("run_lua", {"code": 'S.new_track("Rain"); S.check("fresh", reaper.CountTracks(0) == 1)'}),
            ]:
                result = await client.call_tool(name, args)
                assert not result.isError, result.content[0].text
                assert result.structuredContent["passed"] > 0
                assert result.content[1].mimeType == "image/png"
                assert base64.b64decode(result.content[1].data).startswith(bytes.fromhex("89504e470d0a1a0a"))
            bad = await client.call_tool("run_lua", {"code": 'error("expected failure")', "screenshot": False})
            assert bad.isError and "expected failure" in bad.content[0].text
            assert len(bad.content) == 1


if __name__ == "__main__":
    asyncio.run(main())
