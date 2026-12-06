import base64
import io
import os
import struct
import time
import zlib
import httpx
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.canva.com/rest/v1"
ACCESS_TOKEN = os.getenv("CANVA_ACCESS_TOKEN")


def create_sample_png_bytes(width: int = 100, height: int = 100) -> bytes:
    """Generate a minimal solid-color PNG image in memory without external dependencies."""
    raw_rows = []
    for _ in range(height):
        # Filter byte 0 + RGB pixels (teal color)
        row = b"\x00" + (b"\x2a\x9d\x8f" * width)
        raw_rows.append(row)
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


def test_create_design(client: httpx.Client) -> str | None:
    print("1. Testing design creation (POST /v1/designs)...")
    payload = {
        "design_type": {
            "type": "preset",
            "name": "presentation",
        },
        "title": "SpeakCanvas Initial Title",
    }
    resp = client.post(f"{BASE_URL}/designs", json=payload)
    print(f"   Status: {resp.status_code}")
    if resp.status_code not in (200, 201):
        print(f"   Error: {resp.text}")
        return None

    design = resp.json().get("design", {})
    design_id = design.get("id")
    edit_url = design.get("urls", {}).get("edit_url")
    print(f"   Design ID: {design_id}")
    print(f"   Edit URL: {edit_url}\n")
    return design_id


def test_rename_design(client: httpx.Client, design_id: str) -> None:
    print("2. Testing design rename with Hebrew text (PATCH /v1/designs/{designId})...")
    new_title = "SpeakCanvas - אלבום ניסיון 2026"
    resp = client.patch(f"{BASE_URL}/designs/{design_id}", json={"title": new_title})
    print(f"   Status: {resp.status_code}")
    if resp.status_code == 200:
        updated_title = resp.json().get("design", {}).get("title")
        print(f"   Updated Title: {updated_title}\n")
    else:
        print(f"   Error: {resp.text}\n")


def test_upload_asset(client: httpx.Client) -> str | None:
    print("3. Testing binary asset upload and polling (POST /v1/asset-uploads)...")
    png_bytes = create_sample_png_bytes()
    name_b64 = base64.b64encode(b"speakcanvas_test_image.png").decode("ascii")

    headers = {
        "Content-Type": "application/octet-stream",
        "Asset-Upload-Metadata": f'{{"name_base64": "{name_b64}"}}',
    }
    resp = client.post(
        f"{BASE_URL}/asset-uploads",
        headers=headers,
        content=png_bytes,
    )
    print(f"   Upload start status: {resp.status_code}")
    if resp.status_code not in (200, 201, 202):
        print(f"   Error: {resp.text}\n")
        return None

    job = resp.json().get("job", {})
    job_id = job.get("id")
    print(f"   Job ID: {job_id} | Initial status: {job.get('status')}")

    for _ in range(10):
        time.sleep(1.5)
        poll_resp = client.get(f"{BASE_URL}/asset-uploads/{job_id}")
        poll_data = poll_resp.json().get("job", {})
        status = poll_data.get("status")
        print(f"   Polling status: {status}")
        if status == "success":
            asset_id = poll_data.get("asset", {}).get("id")
            print(f"   Uploaded Asset ID: {asset_id}\n")
            return asset_id
        if status == "failed":
            print(f"   Upload failed: {poll_data.get('error')}\n")
            return None

    print("   Polling timed out.\n")
    return None


def test_brand_templates(client: httpx.Client) -> None:
    print("4. Checking brand templates availability (GET /v1/brand-templates)...")
    resp = client.get(f"{BASE_URL}/brand-templates")
    print(f"   Status: {resp.status_code}")
    if resp.status_code == 200:
        items = resp.json().get("items", [])
        print(f"   Brand templates accessible: {len(items)} found.\n")
    else:
        print(f"   Response (expected if account is Free/Pro): {resp.text}\n")


def main() -> None:
    if not ACCESS_TOKEN:
        raise ValueError("CANVA_ACCESS_TOKEN is missing from .env")

    base_headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
    }

    with httpx.Client(headers=base_headers, timeout=30.0) as client:
        design_id = test_create_design(client)
        if design_id:
            test_rename_design(client, design_id)
        test_upload_asset(client)
        test_brand_templates(client)


if __name__ == "__main__":
    main()