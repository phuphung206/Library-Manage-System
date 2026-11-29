"""Analytics & reporting (FR-15): circulation statistics, top books, overdue lists,
export to Excel (.xlsx) and PDF."""
import io
import os
from datetime import date, datetime, timedelta
from typing import List, Optional

from src.repositories.report_repository import ReportRepository

GRANULARITIES = ("day", "month")


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


class ReportService:
    def __init__(self, repo: ReportRepository):
        self.repo = repo

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    @staticmethod
    def validate_range(date_from: date, date_to: date) -> None:
        if date_from > date_to:
            raise ValueError("'From' date must be on or before the 'To' date.")
        if (date_to - date_from).days > 366 * 5:
            raise ValueError("Please choose a range of at most 5 years.")

    def circulation_stats(self, date_from: date, date_to: date, granularity: str = "day") -> List[dict]:
        """Borrowed / returned counts per day or per month, including periods with zero activity."""
        if granularity not in GRANULARITIES:
            raise ValueError("Granularity must be 'day' or 'month'.")
        self.validate_range(date_from, date_to)

        def bucket(d: date) -> date:
            return d.replace(day=1) if granularity == "month" else d

        periods = {}
        d = date_from
        while d <= date_to:
            periods.setdefault(bucket(d), {"borrowed": 0, "returned": 0})
            d += timedelta(days=1)
        for col, key in (("borrow_date", "borrowed"), ("return_date", "returned")):
            for row in self.repo.daily_counts(col, date_from, date_to):
                period = periods.get(bucket(_as_date(row["day"])))
                if period is not None:  # ignore rows outside the requested range
                    period[key] += int(row["total"])

        fmt = "%m/%Y" if granularity == "month" else "%d/%m/%Y"
        return [{"period": p, "label": p.strftime(fmt), **v} for p, v in sorted(periods.items())]

    def build_report(self, date_from: date, date_to: date, granularity: str = "day") -> dict:
        self.validate_range(date_from, date_to)
        return {
            "date_from": date_from,
            "date_to": date_to,
            "granularity": granularity,
            "generated_at": datetime.now(),
            "summary": self.repo.summary(date_from, date_to),
            "circulation": self.circulation_stats(date_from, date_to, granularity),
            "top_books": self.repo.top_books(date_from, date_to, 10),
            "overdue": self.repo.overdue_loans(),
            "unpaid": self.repo.unpaid_fines_by_reader(),
        }

    # ------------------------------------------------------------------
    # Chart (shared by the GUI and the PDF)
    # ------------------------------------------------------------------
    @staticmethod
    def make_chart(report: dict, figure=None):
        from matplotlib.figure import Figure

        fig = figure or Figure(figsize=(8, 3.2), dpi=100)
        fig.clear()
        ax = fig.add_subplot(111)
        rows = report["circulation"]
        x = range(len(rows))
        ax.bar([i - 0.2 for i in x], [r["borrowed"] for r in rows], width=0.4, label="Borrowed", color="#1e7e5c")
        ax.bar([i + 0.2 for i in x], [r["returned"] for r in rows], width=0.4, label="Returned", color="#93c5fd")
        step = max(1, len(rows) // 12)
        ax.set_xticks(list(x)[::step])
        ax.set_xticklabels([r["label"] for r in rows][::step], rotation=30, ha="right", fontsize=8)
        ax.set_ylabel("Loans")
        ax.set_title(f"Circulation per {report['granularity']}", fontsize=10)
        ax.yaxis.get_major_locator().set_params(integer=True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(fontsize=8, frameon=False)
        fig.tight_layout()
        return fig

    # ------------------------------------------------------------------
    # Excel export
    # ------------------------------------------------------------------
    def export_excel(self, report: dict, path: str) -> str:
        import pandas as pd

        s = report["summary"]
        summary_rows = [
            ("Period", f"{report['date_from']:%d/%m/%Y} – {report['date_to']:%d/%m/%Y}"),
            ("Generated at", f"{report['generated_at']:%d/%m/%Y %H:%M}"),
            ("Books borrowed", s["borrowed"]),
            ("Books returned", s["returned"]),
            ("Active readers", s["active_readers"]),
            ("New members", s["new_members"]),
            ("Fines collected (VND)", float(s["fines_collected"])),
            ("Fines outstanding (VND)", float(s["fines_outstanding"])),
            ("Loans overdue now", s["overdue_now"]),
        ]
        with pd.ExcelWriter(path, engine="openpyxl") as xw:
            pd.DataFrame(summary_rows, columns=["Metric", "Value"]).to_excel(xw, sheet_name="Summary", index=False)
            pd.DataFrame([(r["label"], r["borrowed"], r["returned"]) for r in report["circulation"]],
                         columns=["Period", "Borrowed", "Returned"]).to_excel(xw, sheet_name="Circulation", index=False)
            pd.DataFrame([(b["isbn"], b["title"], b["borrow_count"]) for b in report["top_books"]],
                         columns=["ISBN", "Title", "Times borrowed"]).to_excel(xw, sheet_name="Top books", index=False)
            pd.DataFrame([(o["card_number"], o["full_name"], o["email"], o["phone"], o["title"], o["barcode"],
                           _as_date(o["due_date"]), (date.today() - _as_date(o["due_date"])).days)
                          for o in report["overdue"]],
                         columns=["Card", "Reader", "Email", "Phone", "Title", "Barcode", "Due date", "Days overdue"]
                         ).to_excel(xw, sheet_name="Overdue loans", index=False)
            pd.DataFrame([(u["card_number"], u["full_name"], u["fine_count"], float(u["total_debt"]))
                          for u in report["unpaid"]],
                         columns=["Card", "Reader", "Unpaid fines", "Total debt (VND)"]
                         ).to_excel(xw, sheet_name="Unpaid fines", index=False)
            for ws in xw.book.worksheets:  # readable column widths
                for col in ws.columns:
                    width = max(len(str(c.value or "")) for c in col) + 2
                    ws.column_dimensions[col[0].column_letter].width = min(max(width, 10), 50)
        return path

    # ------------------------------------------------------------------
    # PDF export
    # ------------------------------------------------------------------
    @staticmethod
    def _register_unicode_font() -> str:
        """Register a TTF font that supports Vietnamese names; fall back to Helvetica."""
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        candidates = [
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf"),
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "segoeui.ttf"),
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/Library/Fonts/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ]
        for path in candidates:
            if os.path.exists(path):
                try:
                    pdfmetrics.registerFont(TTFont("LMSFont", path))
                    return "LMSFont"
                except Exception:
                    continue
        return "Helvetica"

    def export_pdf(self, report: dict, path: str) -> str:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        font = self._register_unicode_font()
        h1 = ParagraphStyle("h1", fontName=font, fontSize=16, leading=20, spaceAfter=4)
        h2 = ParagraphStyle("h2", fontName=font, fontSize=12, leading=16, spaceBefore=10, spaceAfter=4,
                            textColor=colors.HexColor("#1a362f"))
        small = ParagraphStyle("small", fontName=font, fontSize=8, textColor=colors.grey)
        cell = ParagraphStyle("cell", fontName=font, fontSize=8, leading=10)

        def table(header, rows, widths=None):
            data = [header] + (rows or [["—"] + [""] * (len(header) - 1)])
            t = Table(data, colWidths=widths, repeatRows=1)
            t.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (-1, -1), font),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a362f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7f6")]),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]))
            return t

        s = report["summary"]
        story = [
            Paragraph("Library Management System — Activity Report", h1),
            Paragraph(f"Period {report['date_from']:%d/%m/%Y} – {report['date_to']:%d/%m/%Y} · generated "
                      f"{report['generated_at']:%d/%m/%Y %H:%M}", small),
            Spacer(1, 8),
            Paragraph("Summary", h2),
            table(["Borrowed", "Returned", "Active readers", "New members", "Fines collected", "Outstanding", "Overdue now"],
                  [[s["borrowed"], s["returned"], s["active_readers"], s["new_members"],
                    f"{float(s['fines_collected']):,.0f} VND", f"{float(s['fines_outstanding']):,.0f} VND", s["overdue_now"]]]),
        ]

        fig = self.make_chart(report)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=150)
        buf.seek(0)
        story += [Paragraph("Circulation", h2), Image(buf, width=17 * cm, height=6.8 * cm)]

        story += [Paragraph("Top 10 most borrowed books", h2),
                  table(["#", "ISBN", "Title", "Times borrowed"],
                        [[i, b["isbn"], Paragraph(b["title"], cell), b["borrow_count"]]
                         for i, b in enumerate(report["top_books"], 1)],
                        [1 * cm, 3.5 * cm, 10 * cm, 3 * cm])]
        story += [Paragraph(f"Overdue loans ({len(report['overdue'])})", h2),
                  table(["Card", "Reader", "Title", "Due date", "Days"],
                        [[o["card_number"], o["full_name"], Paragraph(o["title"], cell),
                          f"{_as_date(o['due_date']):%d/%m/%Y}", (date.today() - _as_date(o["due_date"])).days]
                         for o in report["overdue"]],
                        [3 * cm, 4 * cm, 6.5 * cm, 2.3 * cm, 1.7 * cm])]
        story += [Paragraph("Readers with unpaid fines", h2),
                  table(["Card", "Reader", "Fines", "Total debt"],
                        [[u["card_number"], u["full_name"], u["fine_count"], f"{float(u['total_debt']):,.0f} VND"]
                         for u in report["unpaid"]],
                        [3.5 * cm, 7 * cm, 2.5 * cm, 4.5 * cm])]

        SimpleDocTemplate(path, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                          topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                          title="LMS Activity Report").build(story)
        return path
