import asyncio
import os
from pathlib import Path

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from scripts.create_oauth_provider import create_oauth_provider
from test_canva_mcp_oauth import (
    CANVA_MCP_URL,
)


async def main() -> None:
    asset_id = os.getenv("CANVA_TEST_ASSET_ID", "").strip()
    if not asset_id:
        raise ValueError("Set CANVA_TEST_ASSET_ID before running this script.")

    oauth_provider = create_oauth_provider()

    async with httpx2.AsyncClient(
        auth=oauth_provider,
        follow_redirects=True,
    ) as http_client:
        async with streamable_http_client(
            CANVA_MCP_URL,
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                result = await session.call_tool(
                    "get-assets",
                    {
                        "asset_ids": [asset_id],
                        "user_intent": "Verify REST-uploaded asset visibility via Canva MCP",
                    },
                )
                print("MCP get-assets response:")
                for item in result.content:
                    print(item)


if __name__ == "__main__":
    asyncio.run(main())