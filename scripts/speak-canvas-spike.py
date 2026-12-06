import asyncio
import json
import os
import httpx
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

load_dotenv()

CANVA_MCP_URL = "https://mcp.canva.com/mcp"
ACCESS_TOKEN = os.getenv("CANVA_ACCESS_TOKEN")


async def test_canva_mcp_connection() -> None:
    if not ACCESS_TOKEN:
        raise ValueError("CANVA_ACCESS_TOKEN is missing from .env")

    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(headers=headers, timeout=30.0) as http_client:
        # Raw initialize probe to inspect exact HTTP status and body from Canva MCP
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "speak-canvas-spike", "version": "0.1.0"},
            },
        }
        probe_resp = await http_client.post(CANVA_MCP_URL, json=init_payload)
        print(f"Raw MCP POST status: {probe_resp.status_code}")
        print(f"Raw MCP headers: {dict(probe_resp.headers)}")
        print(f"Raw MCP body: {probe_resp.text}\n")

        if probe_resp.status_code != 200:
            return

        async with streamable_http_client(
            CANVA_MCP_URL,
            http_client=http_client,
        ) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                print("Connected to Canva MCP Server successfully.\n")

                tools_response = await session.list_tools()
                tools = tools_response.tools

                print(f"Found {len(tools)} available tools:\n")
                tools_summary = []

                for tool in tools:
                    print(f"- {tool.name}: {tool.description}")
                    tools_summary.append(
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "input_schema": tool.input_schema,
                        }
                    )

                os.makedirs("docs", exist_ok=True)
                output_path = "docs/canva_mcp_tools.json"
                with open(output_path, "w", encoding="utf-8") as f:
                    json.dump(tools_summary, f, indent=2, ensure_ascii=False)

                print(f"\nSaved full tool schemas to {output_path}")


if __name__ == "__main__":
    asyncio.run(test_canva_mcp_connection())