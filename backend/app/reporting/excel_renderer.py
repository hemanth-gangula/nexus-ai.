import io

import xlsxwriter


def render_excel(content: dict) -> bytes:
    buffer = io.BytesIO()
    workbook = xlsxwriter.Workbook(buffer, {"in_memory": True})
    bold = workbook.add_format({"bold": True})

    summary = workbook.add_worksheet("Summary")
    summary.write(0, 0, "NEXUS AI Report", bold)
    summary.write(1, 0, "Dataset")
    summary.write(1, 1, content["dataset_name"])
    summary.write(2, 0, "Generated at")
    summary.write(2, 1, content["generated_at"])

    facts = content.get("facts", {})
    facts_sheet = workbook.add_worksheet("Facts")
    facts_sheet.write(0, 0, "Key", bold)
    facts_sheet.write(0, 1, "Value", bold)
    row = 1
    for key, value in facts.items():
        if isinstance(value, dict):
            continue  # nested structures (e.g. descriptive_statistics) skipped in this flat view
        facts_sheet.write(row, 0, key)
        facts_sheet.write(row, 1, str(value))
        row += 1

    if facts.get("kpi", {}).get("breakdown"):
        breakdown_sheet = workbook.add_worksheet("KPI Breakdown")
        breakdown_sheet.write(0, 0, "Group", bold)
        breakdown_sheet.write(0, 1, "Value", bold)
        for i, (group, value) in enumerate(facts["kpi"]["breakdown"].items(), start=1):
            breakdown_sheet.write(i, 0, group)
            breakdown_sheet.write(i, 1, value)

    if content.get("contributors_to_change"):
        contrib_sheet = workbook.add_worksheet("Contributors")
        contrib_sheet.write(0, 0, "Group", bold)
        contrib_sheet.write(0, 1, "Previous", bold)
        contrib_sheet.write(0, 2, "Current", bold)
        contrib_sheet.write(0, 3, "Delta", bold)
        for i, c in enumerate(content["contributors_to_change"], start=1):
            contrib_sheet.write(i, 0, c["group"])
            contrib_sheet.write(i, 1, c["previous_value"])
            contrib_sheet.write(i, 2, c["current_value"])
            contrib_sheet.write(i, 3, c["delta"])

    narrative_sheet = workbook.add_worksheet("Assumptions & Recommendations")
    narrative_sheet.write(0, 0, "Assumptions", bold)
    for i, item in enumerate(content.get("assumptions", []), start=1):
        narrative_sheet.write(i, 0, item)
    offset = len(content.get("assumptions", [])) + 2
    narrative_sheet.write(offset, 0, "Limitations", bold)
    for i, item in enumerate(content.get("limitations", []), start=1):
        narrative_sheet.write(offset + i, 0, item)
    offset2 = offset + len(content.get("limitations", [])) + 2
    narrative_sheet.write(offset2, 0, "Recommendations", bold)
    for i, item in enumerate(content.get("recommendations", []), start=1):
        narrative_sheet.write(offset2 + i, 0, item)

    workbook.close()
    return buffer.getvalue()
