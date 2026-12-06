import asyncio
import json
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from create_oauth_provider import create_oauth_provider

CANVA_MCP_URL = "https://mcp.canva.com/mcp"
EXISTING_DESIGN_ID = "DAHc84yTKJU"
EXISTING_ASSET_ID = "MAHc8ueuRdE"


def extract_tool_json(result) -> dict:
    for item in result.content:
        if getattr(item, "type", None) == "text":
            try:
                return json.loads(item.text)
            except json.JSONDecodeError:
                return {"raw_text": item.text}
    return {}


async def test_read_and_edit() -> None:
    oauth_provider = create_oauth_provider()
    async with httpx2.AsyncClient(
        auth=oauth_provider,
        timeout=httpx2.Timeout(60.0),
    ) as mcp_http_client:
        async with streamable_http_client(
            CANVA_MCP_URL,
            http_client=mcp_http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                read_res = await session.call_tool(
                    "read-design",
                    {
                        "design_id": EXISTING_DESIGN_ID,
                        "open_transaction": True,
                        "user_intent": "Inspect page dimensions and open edit transaction",
                    },
                )
                read_data = extract_tool_json(read_res)
                print("Full read-design keys:", list(read_data.keys()))
                print(json.dumps(read_data, indent=2)[:1500])


if __name__ == "__main__":
    asyncio.run(test_read_and_edit())