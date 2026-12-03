"""PDF report for one CBC test using ReportLab.

Written in the visitor's language: Arabic (right-to-left) or English (left-to-right).
"""
from __future__ import annotations

import io
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ml.common import CLASS_INFO

from ..i18n import _, get_lang

FONT_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"
_registered = False


def _fonts():
    global _registered
    if not _registered:
        pdfmetrics.registerFont(TTFont("Arabic", str(FONT_DIR / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("Arabic-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
        _registered = True


def ar(text) -> str:
    """Shape Arabic letters and reorder for left-to-right PDF drawing.

    Harmless on English text, and still needed there for Arabic names.
    """
    return get_display(arabic_reshaper.reshape(str(text)))


def tr(text, **kw) -> str:
    """Translate to the visitor's language, then shape for the PDF."""
    return ar(_(text, **kw))


STATUS_AR = {"low": "منخفض", "high": "مرتفع", "normal": "طبيعي"}
STATUS_COLOR = {"low": colors.HexColor("#b45309"), "high": colors.HexColor("#b91c1c"),
                "normal": colors.HexColor("#15803d")}


def build_pdf(test, rows: list[dict], history: list) -> bytes:
    _fonts()
    rtl = get_lang() == "ar"
    align = TA_RIGHT if rtl else TA_LEFT
    # Arabic tables read right to left, so their columns are listed in reverse.
    order = (lambda cells: cells[::-1]) if rtl else (lambda cells: cells)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=16 * mm, leftMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Hemo Sense report #{test.id}")
    h1 = ParagraphStyle("h1", fontName="Arabic-Bold", fontSize=17, alignment=align, leading=24,
                        textColor=colors.HexColor("#1e3a5f"))
    h2 = ParagraphStyle("h2", fontName="Arabic-Bold", fontSize=12.5, alignment=align, leading=19,
                        spaceBefore=8, textColor=colors.HexColor("#1e3a5f"))
    body = ParagraphStyle("b", fontName="Arabic", fontSize=11, alignment=align, leading=17)
    small = ParagraphStyle("s", fontName="Arabic", fontSize=9.5, alignment=TA_CENTER, leading=14,
                           textColor=colors.HexColor("#555555"))

    p = test.patient
    prof = p.patient
    c = test.classification
    label = test.final_label
    info = CLASS_INFO.get(label, {})
    story = [Paragraph(tr("Hemo Sense — تقرير تحليل صورة الدم الكاملة"), h1), Spacer(1, 4)]

    meta = [
        order([tr("المريض"), ar(p.name)]),
        order([tr("الجنس"), tr({"M": "ذكر", "F": "أنثى"}.get(prof.gender if prof else None, "غير محدد"))]),
        order([tr("العمر"), str(prof.age) if prof and prof.age is not None else "—"]),
        order([tr("تاريخ التحليل"), test.test_date.isoformat()]),
        order([tr("المختبر"), ar(test.lab_name or "—")]),
    ]
    label_col = 1 if rtl else 0
    t = Table(meta, colWidths=order([40 * mm, 120 * mm]))
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Arabic"), ("FONTSIZE", (0, 0), (-1, -1), 10.5),
                           ("ALIGN", (0, 0), (-1, -1), "RIGHT" if rtl else "LEFT"),
                           ("TEXTCOLOR", (label_col, 0), (label_col, -1), colors.HexColor("#555555")),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    story += [t, Paragraph(tr("نتيجة التصنيف"), h2)]
    name = _(info.get("ar", label))
    story.append(Paragraph(ar(f"{name}  ({label})" if rtl else name), body))
    if c and c.confidence is not None:
        story.append(Paragraph(tr("درجة الثقة: {pct}% — النموذج {version}",
                                  pct=f"{c.confidence * 100:.0f}", version=c.model_version), body))
    elif c:
        story.append(Paragraph(tr("طريقة التصنيف: القواعد الطبية (لم يُدرَّب النموذج بعد)"), body))
    if info.get("desc"):
        story.append(Paragraph(tr(info["desc"]), body))
    if info.get("tests"):
        sep = " ، " if rtl else ", "
        story.append(Paragraph(tr("فحوصات مقترحة للنقاش مع الطبيب: ") + sep.join(info["tests"]), body))
    if test.review:
        story.append(Paragraph(tr("مراجعة الطبيب ({name}):", name=test.review.doctor.name), h2))
        if test.review.note:
            story.append(Paragraph(ar(test.review.note), body))

    story.append(Paragraph(tr("القيم"), h2))
    data = [order([tr("المؤشر"), tr("القيمة"), tr("الوحدة"), tr("المدى الطبيعي"), tr("الحالة")])]
    status_col = 0 if rtl else 4
    styles = []
    for i, r in enumerate(rows, start=1):
        rng = f"{r['low']:g} – {r['high']:g}" if r["low"] is not None else "—"
        data.append(order([r["param"], f"{r['value']:g}", r["unit"], rng, tr(STATUS_AR[r["status"]])]))
        styles.append(("TEXTCOLOR", (status_col, i), (status_col, i), STATUS_COLOR[r["status"]]))
    vt = Table(data, colWidths=order([30 * mm, 24 * mm, 26 * mm, 34 * mm, 24 * mm]), repeatRows=1)
    vt.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Arabic"), ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("FONTNAME", (0, 0), (-1, 0), "Arabic-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef6")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8d2de")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f9fc")]),
    ] + styles))
    story.append(vt)

    if len(history) >= 2:
        story.append(Paragraph(tr("تطور الهيموغلوبين"), h2))
        d = Drawing(170 * mm, 55 * mm)
        lp = LinePlot()
        lp.x, lp.y, lp.width, lp.height = 12 * mm, 8 * mm, 150 * mm, 40 * mm
        lp.data = [[(i, h.HGB) for i, h in enumerate(history)]]
        lp.lines[0].strokeColor = colors.HexColor("#2f6fb3")
        lp.lines[0].strokeWidth = 1.6
        lp.lines[0].symbol = makeMarker("FilledCircle")
        lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = -0.3, len(history) - 0.7
        lp.xValueAxis.valueSteps = list(range(len(history)))
        lp.xValueAxis.labelTextFormat = lambda v: history[int(round(v))].test_date.strftime("%Y-%m-%d") \
            if 0 <= int(round(v)) < len(history) else ""
        lp.xValueAxis.labels.fontSize = 7
        lp.yValueAxis.labels.fontSize = 8
        d.add(lp)
        d.add(String(2 * mm, 50 * mm, "HGB g/dL", fontSize=8))
        story.append(d)

    story += [Spacer(1, 10), Paragraph(tr(
        "تنبيه: هذا التقرير أداة مساعدة مبنية على نموذج تعلّم آلي، ولا يُعد تشخيصاً طبياً. "
        "يجب مناقشة النتيجة مع الطبيب المختص."), small)]
    doc.build(story)
    return buf.getvalue()
