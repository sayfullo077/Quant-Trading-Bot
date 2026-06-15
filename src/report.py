"""PDF hisobot — bot savdosini davr bo'yicha chiroyli hujjatga aylantiradi.

reportlab bilan: sarlavha, qisqacha statistika, equity grafigi, savdolar jadvali.
"""
from datetime import datetime
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
)
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.charts.lineplots import LinePlot

_GREEN = colors.HexColor("#16a34a")
_RED = colors.HexColor("#dc2626")
_DARK = colors.HexColor("#1f2937")
_GRAY = colors.HexColor("#6b7280")


def _styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle("TitleU", parent=s["Title"], fontSize=20, textColor=_DARK))
    s.add(ParagraphStyle("Meta", parent=s["Normal"], fontSize=10, textColor=_GRAY))
    s.add(ParagraphStyle("H2U", parent=s["Heading2"], fontSize=13, textColor=_DARK))
    s.add(ParagraphStyle("Small", parent=s["Normal"], fontSize=8, textColor=_GRAY))
    return s


def _equity_chart(equity: list[dict]) -> Drawing | None:
    try:
        vals = [e["equity"] for e in equity]
        data = [list(enumerate(vals))]
        d = Drawing(460, 180)
        lp = LinePlot()
        lp.x, lp.y, lp.width, lp.height = 45, 25, 400, 140
        lp.data = data
        lp.lines[0].strokeColor = _GREEN if vals[-1] >= vals[0] else _RED
        lp.lines[0].strokeWidth = 1.5
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.1 or 1
        lp.yValueAxis.valueMin = lo - pad
        lp.yValueAxis.valueMax = hi + pad
        lp.xValueAxis.valueMin = 0
        lp.xValueAxis.valueMax = len(vals) - 1
        lp.xValueAxis.visibleLabels = False
        d.add(lp)
        return d
    except Exception:
        return None


def build_report(
    period_label: str, trades: list[dict], equity: list[dict], start_balance: float
) -> bytes:
    s = _styles()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=1.8 * cm, bottomMargin=1.5 * cm,
        leftMargin=1.8 * cm, rightMargin=1.8 * cm, title="TradingBot hisoboti",
    )
    e = []
    e.append(Paragraph("TradingBot — savdo hisoboti", s["TitleU"]))
    e.append(Paragraph(f"Davr: <b>{period_label}</b>", s["Meta"]))
    e.append(Paragraph(f"Yaratilgan: {datetime.now():%Y-%m-%d %H:%M}", s["Meta"]))
    e.append(Spacer(1, 0.5 * cm))

    # --- Qisqacha statistika ---
    pnls = [t["pnl_usd"] for t in trades]
    total = sum(pnls)
    wins = [p for p in pnls if p > 0]
    wr = (len(wins) / len(trades) * 100) if trades else 0
    cur_equity = equity[-1]["equity"] if equity else start_balance
    net = cur_equity - start_balance
    color = _GREEN if net >= 0 else _RED

    summary = [
        ["Boshlang'ich", f"${start_balance:,.2f}", "Joriy qiymat", f"${cur_equity:,.2f}"],
        ["Sof natija", f"${net:+,.2f}", "Yopilgan savdolar", str(len(trades))],
        ["Realized P&L", f"${total:+,.2f}", "G'alaba foizi", f"{wr:.0f}%"],
    ]
    if trades:
        summary.append(["Eng yaxshi", f"{max(t['pnl_pct'] for t in trades):+.1f}%",
                        "Eng yomon", f"{min(t['pnl_pct'] for t in trades):+.1f}%"])
    st = Table(summary, colWidths=[3.2 * cm, 3.6 * cm, 3.6 * cm, 3.6 * cm])
    st.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (0, 0), (0, -1), _GRAY),
        ("TEXTCOLOR", (2, 0), (2, -1), _GRAY),
        ("TEXTCOLOR", (1, 1), (1, 1), color),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica-Bold"),
        ("FONTNAME", (3, 0), (3, -1), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#f8fafc"), colors.white]),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    e.append(st)
    e.append(Spacer(1, 0.5 * cm))

    # --- Equity grafigi ---
    if len(equity) >= 2:
        chart = _equity_chart(equity)
        if chart:
            e.append(Paragraph("Kapital (equity) o'zgarishi", s["H2U"]))
            e.append(chart)
            e.append(Spacer(1, 0.3 * cm))

    # --- Savdolar jadvali ---
    e.append(Paragraph("Yopilgan savdolar", s["H2U"]))
    if not trades:
        e.append(Paragraph("Bu davrda yopilgan savdo yo'q.", s["Meta"]))
    else:
        header = ["Sana", "Tanga", "Kirish", "Chiqish", "P&L $", "P&L %", "Sabab"]
        rows = [header]
        for t in trades:
            rows.append([
                t["closed_at"], t["symbol"], f"{t['entry_price']:,.2f}",
                f"{t['exit_price']:,.2f}", f"{t['pnl_usd']:+.2f}",
                f"{t['pnl_pct']:+.1f}%", (t["reason"] or "")[:18],
            ])
        tbl = Table(rows, repeatRows=1, colWidths=[2.6*cm, 2.3*cm, 2.2*cm, 2.2*cm, 1.8*cm, 1.6*cm, 3.2*cm])
        style = [
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("BACKGROUND", (0, 0), (-1, 0), _DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e5e7eb")),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("ALIGN", (2, 0), (5, -1), "RIGHT"),
        ]
        for i, t in enumerate(trades, start=1):
            style.append(("TEXTCOLOR", (4, i), (5, i), _GREEN if t["pnl_usd"] >= 0 else _RED))
        tbl.setStyle(TableStyle(style))
        e.append(tbl)

    e.append(Spacer(1, 0.6 * cm))
    e.append(Paragraph(
        "Bu — demo (soxta pul) savdosi natijasi, ta'lim/tahlil maqsadida. "
        "Moliyaviy maslahat emas.", s["Small"]))

    doc.build(e)
    return buf.getvalue()
