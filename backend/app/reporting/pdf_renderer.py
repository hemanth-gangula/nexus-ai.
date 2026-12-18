import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def render_pdf(content: dict) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph("NEXUS AI — Executive Report", styles["Title"]))
    story.append(Paragraph(f"Dataset: {content['dataset_name']}", styles["Normal"]))
    story.append(Paragraph(f"Generated: {content['generated_at']}", styles["Normal"]))
    story.append(Spacer(1, 16))

    facts = content.get("facts", {})
    story.append(Paragraph("Facts (observed, from the actual data)", styles["Heading2"]))
    fact_rows = [["Metric", "Value"]]
    for key, value in facts.items():
        if isinstance(value, dict):
            continue
        fact_rows.append([key, str(value)])
    table = Table(fact_rows, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 16))

    if content.get("contributors_to_change"):
        story.append(Paragraph("Contributors to Change (correlation, not confirmed causation)", styles["Heading2"]))
        contrib_rows = [["Group", "Previous", "Current", "Delta"]]
        for c in content["contributors_to_change"]:
            contrib_rows.append([c["group"], str(c["previous_value"]), str(c["current_value"]), str(c["delta"])])
        contrib_table = Table(contrib_rows, hAlign="LEFT")
        contrib_table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey)]))
        story.append(contrib_table)
        story.append(Spacer(1, 16))

    if content.get("predictions"):
        story.append(Paragraph("Predictions (forecast — not a guaranteed outcome)", styles["Heading2"]))
        for point in content["predictions"].get("forecast", []):
            story.append(Paragraph(f"{point['period']}: {point['value']}", styles["Normal"]))
        story.append(Spacer(1, 12))

    for section_title, section_key in [
        ("Assumptions", "assumptions"),
        ("Limitations", "limitations"),
        ("Recommendations", "recommendations"),
    ]:
        items = content.get(section_key, [])
        if items:
            story.append(Paragraph(section_title, styles["Heading2"]))
            for item in items:
                story.append(Paragraph(f"• {item}", styles["Normal"]))
            story.append(Spacer(1, 12))

    doc.build(story)
    return buffer.getvalue()
