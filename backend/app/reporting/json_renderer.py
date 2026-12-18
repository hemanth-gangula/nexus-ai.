import json


def render_json(content: dict) -> bytes:
    return json.dumps(content, indent=2, default=str).encode("utf-8")
