import asyncio
import json
import struct
import zlib
import httpx
import httpx2
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client

from create_oauth_provider import create_oauth_provider

CANVA_MCP_URL = "https://mcp.canva.com/mcp"


def create_sample_png_bytes(width: int = 400, height: int = 200) -> bytes:
    """Generate a minimal landscape PNG image in memory."""
    raw_rows = [b"\x00" + (b"\x2a\x9d\x8f" * width) for _ in range(height)]
    raw_data = b"".join(raw_rows)

    def png_chunk(chunk_type: bytes, data: bytes) -> bytes:
        chunk = chunk_type + data
        crc = zlib.crc32(chunk) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", zlib.compress(raw_data))
        + png_chunk(b"IEND", b"")
    )


def extract_tool_json(result) -> dict:
    """Parse JSON text content returned from an MCP tool call."""
    for item in result.content:
        if getattr(item, "type", None) == "text":
            try:
                return json.loads(item.text)
            except json.JSONDecodeError:
                return {"raw_text": item.text}
    return {}


async def run_end_to_end_test(oauth_provider: OAuthClientProvider) -> None:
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
                print("1. Connected to Canva MCP.")

                # Step 1: Upload local image via MCP create-upload-url
                upload_meta_res = await session.call_tool(
                    "create-upload-url",
                    {"user_intent": "Get upload URL for local album photo"},
                )
                upload_meta = extract_tool_json(upload_meta_res)
                print(f"2. create-upload-url response: {upload_meta}")

                upload_url = upload_meta.get("uploadUrl") or upload_meta.get("upload_url") or upload_meta.get("url")
                
                if not upload_url:
                    print("   Missing upload_url in response.")
                    return

                png_bytes = create_sample_png_bytes()
                async with httpx.AsyncClient(timeout=30.0) as raw_client:
                    up_resp = await raw_client.post(
                        upload_url,
                        headers={"Content-Type": "application/octet-stream"},
                        content=png_bytes,
                    )
                    print(
                        f"3. Binary upload status: {up_resp.status_code} | body: {up_resp.text}"
                    )
                    up_data = up_resp.json()
                    asset_id = (
                        up_data.get("asset_id")
                        or up_data.get("mediaId")
                        or up_data.get("id")
                    )

                # Step 2: Create design (without references, then insert assets deterministically via edit-design)
                create_res = await session.call_tool(
                    "create-design",
                    {
                        "brief": "Minimalist square family photo album with clean white background",
                        "user_intent": "Create initial photo album design",
                    },
                )
                create_data = extract_tool_json(create_res)
                print(f"4. create-design response: {create_data}")

                job_id = create_data.get("job_id")
                continuation_token = create_data.get("continuation_token")
                wait_seconds = create_data.get("polling_policy", {}).get("wait_seconds", 8)
                design_id = create_data.get("design_id")

                max_attempts = 12
                for attempt in range(max_attempts):
                    if design_id:
                        break
                    await asyncio.sleep(float(wait_seconds) + 0.5)

                    poll_args = {
                        "job_id": job_id,
                        "user_intent": "Poll album creation status",
                    }
                    if continuation_token:
                        poll_args["continuation_token"] = continuation_token

                    job_res = await session.call_tool("get-create-design-async-job", poll_args)
                    job_data = extract_tool_json(job_res)
                    print(f"   Poll {attempt + 1}: {job_data}")

                    if job_data.get("continuation_token"):
                        continuation_token = job_data["continuation_token"]
                    wait_seconds = job_data.get("polling_policy", {}).get("wait_seconds", 6)

                    status = str(job_data.get("status", "")).lower()
                    if status == "failed":
                        print("   Job failed.")
                        return

                    # Extract design_id from top-level or nested candidates/designs/result
                    design_id = (
                        job_data.get("design_id")
                        or job_data.get("id")
                        or job_data.get("design", {}).get("id")
                        or job_data.get("result", {}).get("design_id")
                        or job_data.get("result", {}).get("design", {}).get("id")
                    )
                    if not design_id:
                        for list_key in ("designs", "candidates", "items", "results"):
                            items = job_data.get(list_key) or job_data.get("result", {}).get(list_key)
                            if isinstance(items, list) and items:
                                first = items[0]
                                design_id = (
                                    first.get("design_id")
                                    or first.get("id")
                                    or first.get("design", {}).get("id")
                                )
                                if design_id:
                                    break

                if not design_id:
                            print("   No design_id returned.")
                            return

                # Step 3: Read design & open transaction
                read_res = await session.call_tool(
                    "read-design",
                    {
                        "design_id": design_id,
                        "open_transaction": True,
                        "user_intent": "Inspect page dimensions and open edit transaction",
                    },
                )
                read_data = extract_tool_json(read_res)
                tx_id = read_data.get("transaction_id")
                pages = read_data.get("pages", [])
                print(f"5. Opened transaction: {tx_id} | Pages count: {len(pages)}")
                if pages:
                    print(f"   First page metadata: {pages[0]}")

                # Step 4: Set title, add Hebrew RTL text, insert image, and commit
                if tx_id and pages:
                    first_page_id = pages[0].get("page_id") or pages[0].get("id")
                    ops = [
                        {
                            "type": "update_title",
                            "title": "SpeakCanvas - אלבום ניסיון 2026",
                        },
                        {
                            "type": "add_text",
                            "page_id": first_page_id,
                            "text": "\u200fאוסטרליה 2026 - יום 3",
                            "top": 50,
                            "left": 50,
                            "width": 400,
                        },
                    ]
                    if asset_id:
                        ops.append(
                            {
                                "type": "insert_fill",
                                "page_id": first_page_id,
                                "asset_type": "image",
                                "asset_id": asset_id,
                                "alt_text": "Test landscape photo",
                                "top": 120,
                                "left": 50,
                                "width": 400,
                                "height": 200,
                            }
                        )

                    edit_res = await session.call_tool(
                        "edit-design",
                        {
                            "transaction_id": tx_id,
                            "page_index": 0,
                            "operations": ops,
                            "finalize": "commit",
                            "user_intent": "Set album title, add Hebrew text and photo",
                        },
                    )
                    print(f"6. Commit response: {extract_tool_json(edit_res)}")
                    print(
                        f"   Open in browser: https://www.canva.com/design/{design_id}/edit"
                    )


if __name__ == "__main__":
    oauth_provider = create_oauth_provider()
    asyncio.run(run_end_to_end_test(oauth_provider))