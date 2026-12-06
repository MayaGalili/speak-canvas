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


async def test_edit_commit() -> None:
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
                        "user_intent": "Open edit transaction on album design",
                    },
                )
                read_data = extract_tool_json(read_res)
                tx_id = read_data["transaction"]["transaction_id"]
                pages = read_data["design_content"]["pages"]
                first_page = pages[0]
                page_id = first_page["id"]
                edit_url = read_data["design_metadata"]["urls"]["edit_url"]

                ops = [
                    {
                        "type": "update_title",
                        "title": "SpeakCanvas - אלבום ניסיון 2026",
                    },
                    {
                        "type": "add_text",
                        "page_id": page_id,
                        "text": "\u200fאוסטרליה 2026 - יום 3",
                        "top": 60,
                        "left": 550,
                        "width": 440,
                    },
                    {
                        "type": "insert_fill",
                        "page_id": page_id,
                        "asset_type": "image",
                        "asset_id": EXISTING_ASSET_ID,
                        "alt_text": "Uploaded local test photo",
                        "top": 140,
                        "left": 550,
                        "width": 400,
                        "height": 200,
                    },
                ]

                # Step 1: Apply edits in draft mode (keep_open)
                edit_res = await session.call_tool(
                    "edit-design",
                    {
                        "transaction_id": tx_id,
                        "page_index": 1,
                        "operations": ops,
                        "finalize": "keep_open",
                        "user_intent": "Apply album title, Hebrew caption and uploaded image in draft",
                    },
                )
                print("Draft edit result:", extract_tool_json(edit_res))

                # Step 2: Commit the transaction with an empty operations array
                commit_res = await session.call_tool(
                    "edit-design",
                    {
                        "transaction_id": tx_id,
                        "page_index": 1,
                        "operations": [],
                        "finalize": "commit",
                        "user_intent": "Commit album changes",
                    },
                )
                print("Commit result:", extract_tool_json(commit_res))
                print(f"Open in browser: {edit_url}")


if __name__ == "__main__":
    asyncio.run(test_edit_commit())