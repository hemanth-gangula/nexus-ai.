import csv
import io


def render_csv(content: dict) -> bytes:
    """Flattens the report into a simple section/key/value CSV - not meant
    to replace the richer PDF/Excel formats, but a plain, importable export
    of the same underlying facts."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["section", "key", "value"])

    facts = content.get("facts", {})
    for key, value in facts.items():
        if isinstance(value, dict):
            for sub_key, sub_value in value.items():
                writer.writerow(["facts", f"{key}.{sub_key}", sub_value])
        else:
            writer.writerow(["facts", key, value])

    for i, item in enumerate(content.get("limitations", [])):
        writer.writerow(["limitations", str(i), item])
    for i, item in enumerate(content.get("assumptions", [])):
        writer.writerow(["assumptions", str(i), item])
    for i, item in enumerate(content.get("recommendations", [])):
        writer.writerow(["recommendations", str(i), item])

    return buffer.getvalue().encode("utf-8")
