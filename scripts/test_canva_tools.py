import json
from pathlib import Path

tools_path = Path("doc/canva_mcp_tools.json")
if not tools_path.exists():
    tools_path = Path("docs/canva_mcp_tools.json")

tools = {t["name"]: t["input_schema"] for t in json.loads(tools_path.read_text(encoding="utf-8"))}

print("1. All tool names:")
print(", ".join(tools.keys()))

print("\n2. Upload & Export tools:")
for name in tools:
    if any(k in name for k in ("upload", "export", "download")):
        props = list(tools[name].get("properties", {}).keys())
        print(f"  - {name}: params={props}")

print("\n3. Edit / Read tools:")
for name in tools:
    if any(k in name for k in ("edit", "read", "transaction")):
        schema = tools[name]
        props = list(schema.get("properties", {}).keys())
        print(f"  - {name}: params={props}")
        # Check operations enum or oneOf if present
        ops = schema.get("properties", {}).get("operations", {})
        items = ops.get("items", {})
        if "oneOf" in items:
            op_types = [
                opt.get("properties", {}).get("type", {}).get("const")
                or opt.get("properties", {}).get("operation", {}).get("const")
                or list(opt.get("properties", {}).keys())
                for opt in items["oneOf"]
            ]
            
            print(f"    supported operations: {op_types}")