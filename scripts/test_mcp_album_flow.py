import json
from pathlib import Path

tools_path = Path("doc/canva_mcp_tools.json") if Path("doc/canva_mcp_tools.json").exists() else Path("docs/canva_mcp_tools.json")
tools = {t["name"]: t["input_schema"] for t in json.loads(tools_path.read_text(encoding="utf-8"))}

ops_items = tools["edit-design"]["properties"]["operations"]["items"]
variants = ops_items.get("anyOf") or ops_items.get("oneOf") or []
for v in variants:
    props = v.get("properties", {})
    op_name = props.get("type", {}).get("const") or props.get("operation", {}).get("const") or props.get("type", {}).get("enum")
    print(f"- {op_name}: {list(props.keys())}")