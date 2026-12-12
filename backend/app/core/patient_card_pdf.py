"""Szablon PDF karty pacjenta. Tymczasowy układ - docelowy wzór dokumentu podmienia tylko ten plik
(i podgląd na stronie: frontend/src/lib/PatientCardPage.svelte)."""

from pathlib import Path

from fpdf import FPDF

from app.schemas import PatientCardOut

FONTS_DIR = Path(__file__).parent / "fonts"
FONT = "DejaVu"  # Wbudowane fonty PDF nie mają polskich znaków.

MARGIN = 18
LABEL_WIDTH = 48
LINE_HEIGHT = 5.5
EMPTY = "-"


class _Document(FPDF):
    def footer(self) -> None:
        self.set_y(-13)
        self.set_font(FONT, size=8)
        self.set_text_color(120)
        self.cell(0, 5, f"Strona {self.page_no()} z {{nb}}", align="R")


def _section(pdf: FPDF, title: str, rows: list[tuple[str, str | None]]) -> None:
    if pdf.will_page_break(24):
        pdf.add_page()
    pdf.ln(5)
    pdf.set_font(FONT, "B", 11)
    pdf.set_text_color(20)
    pdf.cell(0, 8, title, border="B", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    for label, value in rows:
        if pdf.will_page_break(LINE_HEIGHT * 2):
            pdf.add_page()
        pdf.set_font(FONT, size=9)
        pdf.set_text_color(100)
        pdf.cell(LABEL_WIDTH, LINE_HEIGHT, label)
        pdf.set_font(FONT, size=10)
        pdf.set_text_color(20)
        pdf.multi_cell(0, LINE_HEIGHT, value or EMPTY, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)


def render_patient_card(card: PatientCardOut) -> bytes:
    pdf = _Document(format="A4")
    pdf.add_font(FONT, fname=FONTS_DIR / "DejaVuSans.ttf")
    pdf.add_font(FONT, "B", fname=FONTS_DIR / "DejaVuSans-Bold.ttf")
    pdf.set_title("Karta pacjenta")
    pdf.set_lang("pl")
    pdf.set_margins(MARGIN, MARGIN)
    pdf.set_auto_page_break(True, margin=MARGIN)
    pdf.add_page()

    pdf.set_font(FONT, "B", 11)
    pdf.multi_cell(0, 6, card.clinic_name, align="L", new_x="LMARGIN", new_y="NEXT")
    if card.clinic_contact:
        pdf.set_font(FONT, size=9)
        pdf.set_text_color(100)
        pdf.multi_cell(0, 5, card.clinic_contact, align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.set_text_color(20)
    pdf.set_font(FONT, "B", 18)
    pdf.cell(0, 10, "Karta pacjenta", new_x="LMARGIN", new_y="NEXT")

    patient, visit = card.patient, card.visit
    _section(
        pdf,
        "Dane pacjenta",
        [
            ("Imię i nazwisko", patient.full_name),
            ("PESEL", patient.pesel),
            ("Data urodzenia", f"{patient.birth_date:%d.%m.%Y}" if patient.birth_date else None),
            ("Telefon", patient.phone),
            ("E-mail", patient.email),
            ("Adres", patient.address),
        ],
    )
    _section(
        pdf,
        "Wizyta",
        [
            ("Termin", f"{visit.start_at:%d.%m.%Y, %H:%M}-{visit.end_at:%H:%M}"),
            ("Usługa", visit.service),
            ("Specjalista", visit.specialist),
            ("Miejsce", visit.location),
        ],
    )
    _section(
        pdf,
        "Wywiad",
        [
            ("Powód wizyty", patient.visit_reason),
            ("Choroby przewlekłe", patient.conditions),
            ("Przyjmowane leki", patient.medications),
            ("Alergie", patient.allergies),
        ],
    )
    _section(pdf, "Uwagi", [("Uwagi i zalecenia", patient.notes)])

    if pdf.will_page_break(30):
        pdf.add_page()
    pdf.ln(18)
    pdf.set_font(FONT, size=8)
    pdf.set_text_color(100)
    for label in ("Data i podpis pacjenta", "Data i podpis specjalisty"):
        pdf.cell(70, 5, label, border="T", align="C")
        pdf.cell(pdf.epw - 140, 5, "")
    return bytes(pdf.output())
