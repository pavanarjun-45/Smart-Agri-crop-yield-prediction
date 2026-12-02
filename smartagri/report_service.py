from html import escape
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def _paragraph(label: str, value: object, style) -> Paragraph:
    return Paragraph(
        f"<b>{escape(label)}:</b> {escape(str(value))}",
        style,
    )


def create_prediction_pdf(prediction: dict[str, object]) -> bytes:
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="SmartAgri Yield Prediction Report",
        author="SmartAgri",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "SmartAgriTitle",
        parent=styles["Title"],
        textColor=colors.HexColor("#0b5b3e"),
        alignment=TA_CENTER,
        spaceAfter=8 * mm,
    )
    body_style = styles["BodyText"]
    heading_style = styles["Heading2"]
    story = [
        Paragraph("SmartAgri Yield Prediction Report", title_style),
        _paragraph("Model", prediction["model"], body_style),
        _paragraph("Prediction date (UTC)", prediction["created_at"], body_style),
        Spacer(1, 5 * mm),
        Paragraph("Prediction inputs", heading_style),
    ]

    input_rows = [
        ["Field", "Value"],
        ["Crop", str(prediction["crop"])],
        ["Country or reporting area", str(prediction["area"])],
        ["Year", str(prediction["year"])],
    ]
    if "annual_rainfall_mm" in prediction:
        input_rows.extend(
            [
                [
                    "Average annual rainfall",
                    f"{float(prediction['annual_rainfall_mm']):,.2f} mm",
                ],
                [
                    "Pesticides used",
                    f"{float(prediction['pesticide_tonnes']):,.2f} tonnes",
                ],
                [
                    "Average temperature",
                    f"{float(prediction['average_temperature_c']):,.2f} °C",
                ],
            ]
        )
    else:
        input_rows.append(
            ["Climate inputs", "Not used by the FAOSTAT historical model"]
        )
    input_rows.append(
        [
            "Estimated yield",
            f"{float(prediction['yield_hg_per_ha']):,.0f} hg/ha",
        ]
    )
    table = Table(input_rows, colWidths=[65 * mm, 95 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7f1e9")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#073b2d")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d8cd")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([table, Spacer(1, 6 * mm), Paragraph("Limitations", heading_style)])
    if "annual_rainfall_mm" in prediction:
        limitations = (
            "This is a historical estimate from the original climate-input "
            "Decision Tree model (1990–2013). Its country/region validation "
            "does not establish accuracy for Karnataka districts or farms."
        )
    else:
        limitations = (
            "This is a country/region-level historical estimate from the "
            "FAOSTAT model (1990–2024), not the official observed value for "
            "the selected year. It is not a district or farm forecast."
        )
    story.extend(
        [
            Paragraph(escape(limitations), body_style),
            Spacer(1, 3 * mm),
            Paragraph(
                "No calibrated prediction interval is available. Use this "
                "estimate as one reference only, not as a guarantee or a "
                "replacement for local agricultural advice.",
                body_style,
            ),
        ]
    )
    document.build(story)
    return output.getvalue()
