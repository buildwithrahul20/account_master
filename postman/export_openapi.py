#!/usr/bin/env python3
"""Export the service's OpenAPI spec in an Insomnia/Postman-friendly form.

FastAPI emits OpenAPI 3.1 without `servers` and (for accounts) an OAuth2 password
flow whose tokenUrl does not match the real JSON login. Importers such as Insomnia
then produce host-less requests and broken auth. This script:
  * downgrades 3.1 constructs to 3.0.3 (nullable, binary file fields, examples, const)
  * adds `servers` (legacy + local) and a plain HTTP bearer scheme on secured operations

Usage:
  python postman/export_openapi.py <spec-url-or-file> <out.json> <legacy-base> <local-base> [title]
"""
import json
import ssl
import sys
import urllib.request


def load(src):
    if src.startswith("http"):
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        return json.load(urllib.request.urlopen(src, context=ctx, timeout=30))
    return json.load(open(src, encoding="utf-8-sig"))


def to_30(node):
    """Recursively convert OpenAPI 3.1 / JSON-Schema 2020-12 bits to 3.0.3."""
    if isinstance(node, list):
        return [to_30(n) for n in node]
    if not isinstance(node, dict):
        return node
    node = {k: to_30(v) for k, v in node.items()}

    for key in ("anyOf", "oneOf"):
        opts = node.get(key)
        if isinstance(opts, list) and any(o == {"type": "null"} for o in opts):
            rest = [o for o in opts if o != {"type": "null"}]
            node.pop(key)
            if len(rest) == 1:
                node.update(rest[0])
            else:
                node[key] = rest
            node["nullable"] = True

    t = node.get("type")
    if isinstance(t, list):
        rest = [x for x in t if x != "null"]
        node["type"] = rest[0] if len(rest) == 1 else rest[0]
        if "null" in t:
            node["nullable"] = True

    if "contentMediaType" in node:  # 3.1 file upload -> 3.0 binary string
        node.pop("contentMediaType")
        node["type"] = "string"
        node["format"] = "binary"

    if "const" in node:
        node["enum"] = [node.pop("const")]

    if isinstance(node.get("examples"), list) and "type" in node:
        ex = node.pop("examples")
        if ex:
            node["example"] = ex[0]

    for bound, flag in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
        if isinstance(node.get(bound), (int, float)) and not isinstance(node.get(bound), bool):
            node[flag] = node[bound]
            node[bound] = True
    return node


def main():
    src, out, legacy, local = sys.argv[1:5]
    title = sys.argv[5] if len(sys.argv) > 5 else None
    spec = load(src)
    paths = spec.get("paths", {})
    comps = spec.setdefault("components", {})

    spec = {k: (to_30(v) if k in ("paths", "components") else v) for k, v in spec.items()}
    spec["openapi"] = "3.0.3"
    if title:
        spec["info"]["title"] = title
    spec["servers"] = [
        {"url": legacy, "description": "Legacy (dev-int, namespace legacy)"},
        {"url": local, "description": "Local"},
    ]
    spec["components"]["securitySchemes"] = {
        "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT",
                       "description": "Paste access_token from the auth/login response."}
    }
    for item in spec["paths"].values():
        for op in item.values():
            if isinstance(op, dict) and op.get("security"):
                op["security"] = [{"bearerAuth": []}]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
        f.write("\n")
    n = sum(1 for p in spec["paths"].values() for m in p if m in ("get", "post", "put", "patch", "delete"))
    print(f"wrote {out}: OpenAPI {spec['openapi']}, {n} operations, servers={[s['url'] for s in spec['servers']]}")


if __name__ == "__main__":
    main()
