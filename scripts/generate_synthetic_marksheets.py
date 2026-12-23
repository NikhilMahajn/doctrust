"""Generate deterministic synthetic marksheet PDFs and isolated ground truth.

The generated PDFs contain only fictional document content. Expected labels,
decisions, and evidence metadata are written to a separate JSON file under
``playground_workflow/sample_expected_output/`` and are never embedded in the
PDFs or used as inference prompts.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "playground_workflow" / "sample_input"
EXPECTED_DIR = ROOT / "playground_workflow" / "sample_expected_output"


def _draw_marksheet(
    *,
    institution: str,
    student_name: str,
    student_id: str | None,
    programme: str,
    examination: str,
    subjects: list[dict[str, Any]],
    total_obtained: float,
    total_max: float,
    percentage: float,
    total_credits: float,
    footer: str,
    office_name: str | None = None,
    office_id: str | None = None,
    footer_note: str = "This is a fictional sample mark sheet.",
) -> bytes:
    buffer = io.BytesIO()
    w, h = A4
    c = canvas.Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    c.setTitle("Academic Marksheet")
    c.setAuthor(institution)
    c.setSubject("Academic marksheet sample")
    c.setCreator("DocTrust synthetic fixture generator")

    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(w / 2, h - 62, institution)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(w / 2, h - 86, "ACADEMIC MARKSHEET")
    c.setFont("Helvetica", 10)
    c.drawCentredString(w / 2, h - 104, examination)
    c.line(54, h - 116, w - 54, h - 116)

    left = 64
    label_x = left
    value_x = 218

    def detail(y: float, label: str, value: str) -> None:
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(label_x, y, label)
        c.setFont("Helvetica", 10.5)
        c.drawString(value_x, y, value)

    detail(h - 146, "Student Name:", student_name)
    if student_id is not None:
        detail(h - 168, "Student ID / Roll No:", student_id)
    detail(h - 190, "Programme / Class:", programme)
    detail(h - 212, "Examination:", examination)

    table_top = h - 248
    col_subject = 64
    col_max = 330
    col_obtained = 425
    col_credits = 520

    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(col_subject, table_top, "Subject")
    c.drawString(col_max, table_top, "Max Marks")
    c.drawString(col_obtained, table_top, "Obtained Marks")
    c.drawString(col_credits, table_top, "Credits")
    c.line(54, table_top - 8, w - 54, table_top - 8)

    row_y = table_top - 32
    for row in subjects:
        c.setFont("Helvetica", 10.5)
        c.drawString(col_subject, row_y, str(row["subject_name"]))
        c.drawRightString(col_max + 66, row_y, f"{row['max_marks']:g}")
        c.drawRightString(col_obtained + 78, row_y, f"{row['obtained_marks']:g}")
        c.drawRightString(col_credits + 22, row_y, f"{row['credits']:g}")
        row_y -= 28
    c.line(54, row_y + 14, w - 54, row_y + 14)

    summary_y = row_y - 24
    summary = [
        ("Total Marks Obtained:", f"{total_obtained:g}"),
        ("Maximum Total Marks:", f"{total_max:g}"),
        ("Percentage:", f"{percentage:.2f}%"),
        ("Total Credits:", f"{total_credits:g}"),
    ]
    for label, value in summary:
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(left, summary_y, label)
        c.setFont("Helvetica", 10.5)
        c.drawString(230, summary_y, value)
        summary_y -= 22

    if office_name is not None or office_id is not None:
        y = summary_y - 34
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(left, y, "Office verification (separate record):")
        c.setFont("Helvetica", 10.5)
        if office_name is not None:
            c.drawString(left + 16, y - 20, f"Office Register Name: {office_name}")
        if office_id is not None:
            c.drawString(left + 16, y - 40, f"Office Register Student ID: {office_id}")

    c.setFont("Helvetica-Oblique", 9)
    c.drawCentredString(w / 2, 86, footer_note)
    c.setFont("Helvetica", 10)
    c.drawCentredString(w / 2, 58, footer)
    c.showPage()
    c.save()
    return buffer.getvalue()


def _render_page(image_pdf: bytes, zoom: float = 2.0) -> Image.Image:
    with pymupdf.open(stream=image_pdf, filetype="pdf") as doc:
        page = doc[0]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _image_pdf(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    w, h = A4
    c = canvas.Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    c.setTitle("Academic Marksheet")
    c.setAuthor("Northfield Demonstration Academy")
    c.setSubject("Academic marksheet sample")
    c.setCreator("DocTrust synthetic fixture generator")
    img = ImageReader(image)
    c.drawImage(img, 0, 0, width=w, height=h)
    c.showPage()
    c.save()
    return buffer.getvalue()


def _blurred_pdf(base_pdf: bytes) -> bytes:
    image = _render_page(base_pdf, zoom=2.0)
    image = image.filter(ImageFilter.GaussianBlur(radius=11))
    # Reduce contrast slightly so the page is genuinely unreadable.
    image = Image.blend(image, Image.new("RGB", image.size, "white"), 0.35)
    return _image_pdf(image)


def _skewed_pdf(base_pdf: bytes) -> bytes:
    image = _render_page(base_pdf, zoom=2.0)
    rotated = image.rotate(3.0, resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    return _image_pdf(rotated)


def _difficult_marks_pdf(base_pdf: bytes) -> bytes:
    image = _render_page(base_pdf, zoom=2.0)
    # Blur and lightly wash out the obtained-marks column for the middle
    # subject rows (Mathematics and Science). The image size is 1190x1684 for
    # A4 at zoom 2; PDF y=534 and y=506 map to pixel rows around 616 and 672.
    w, h = image.size
    left = int(w * 0.70)
    right = int(w * 0.86)
    top = int(h * 0.35)
    bottom = int(h * 0.41)
    crop = image.crop((left, top, right, bottom))
    blurred = crop.filter(ImageFilter.GaussianBlur(radius=2.6))
    washed = Image.blend(blurred, Image.new("RGB", blurred.size, "white"), 0.28)
    image.paste(washed, (left, top))
    return _image_pdf(image)


def _evidence_for(
    *,
    legibility: str,
    extraction: dict[str, Any],
    quotes: dict[str, str],
    subject_quotes: list[str] | None = None,
    missing_fields: set[str] | None = None,
    uncertain_rows: set[int] | None = None,
) -> dict[str, Any]:
    missing_fields = missing_fields or set()
    uncertain_rows = uncertain_rows or set()
    fields: dict[str, Any] = {}
    critical_fields = [
        "student_name",
        "student_id",
        "institution_name",
        "total_obtained",
        "total_max",
        "percentage",
        "page_number",
        "stated_total_pages",
        "declared_total_credits",
    ]
    for secondary in ("secondary_student_name", "secondary_student_id"):
        if extraction.get(secondary) not in (None, ""):
            critical_fields.append(secondary)

    for key in critical_fields:
        if key in missing_fields:
            fields[key] = {
                "status": "missing",
                "readability": "clear",
                "page_number": 1,
                "evidence_text": quotes.get(key, f"{key} is not printed on the page"),
            }
            continue
        if extraction.get(key) in (None, ""):
            continue
        fields[key] = {
            "status": "present",
            "readability": "clear",
            "confidence": "0.99",
            "page_number": 1,
            "evidence_text": quotes.get(key, f"page 1: {key} is visible on the marksheet"),
            "value": extraction.get(key),
        }

    for index, _row in enumerate(extraction.get("subjects", [])):
        key = f"subjects[{index}]"
        if index in uncertain_rows:
            fields[key] = {
                "status": "uncertain",
                "readability": "low",
                "confidence": "0.55",
                "page_number": 1,
                "evidence_text": (subject_quotes or [])[index]
                if subject_quotes and index < len(subject_quotes)
                else "page 1: obtained marks in this row are difficult to read",
            }
        else:
            fields[key] = {
                "status": "present",
                "readability": "clear",
                "confidence": "0.99",
                "page_number": 1,
                "evidence_text": (subject_quotes or [])[index]
                if subject_quotes and index < len(subject_quotes)
                else f"page 1: subject row {index + 1} is visible",
            }
    return {"document": {"legibility": legibility}, "fields": fields}


def _case_extraction(
    *,
    student_name: str,
    student_id: str | None,
    institution_name: str,
    subjects: list[dict[str, Any]],
    total_obtained: float,
    total_max: float,
    percentage: float,
    total_credits: float,
    page_number: int = 1,
    stated_total_pages: int = 1,
    secondary_student_name: str | None = None,
    secondary_student_id: str | None = None,
) -> dict[str, Any]:
    return {
        "student_name": student_name,
        "student_id": student_id,
        "institution_name": institution_name,
        "secondary_student_name": secondary_student_name,
        "secondary_student_id": secondary_student_id,
        "total_obtained": total_obtained,
        "total_max": total_max,
        "percentage": percentage,
        "page_number": page_number,
        "stated_total_pages": stated_total_pages,
        "declared_total_credits": total_credits,
        "subjects": subjects,
    }


def build_cases() -> list[dict[str, Any]]:
    institution = "Northfield Demonstration Academy"
    subjects_clean = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 85, "credits": 2},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 92, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 78, "credits": 3},
        {"subject_name": "Social Studies", "max_marks": 100, "obtained_marks": 84, "credits": 2},
    ]
    clean_quotes = {
        "student_name": 'page 1: "Student Name: Asha Verma"',
        "student_id": 'page 1: "Student ID / Roll No: STU-2026-001"',
        "institution_name": 'page 1: "Northfield Demonstration Academy"',
        "total_obtained": 'page 1: "Total Marks Obtained: 339"',
        "total_max": 'page 1: "Maximum Total Marks: 400"',
        "percentage": 'page 1: "Percentage: 84.75%"',
        "page_number": 'page 1: "Page 1 of 1"',
        "stated_total_pages": 'page 1: "Page 1 of 1"',
        "declared_total_credits": 'page 1: "Total Credits: 10"',
    }
    clean_subject_quotes = [
        'page 1: "English 100 85 2"',
        'page 1: "Mathematics 100 92 3"',
        'page 1: "Science 100 78 3"',
        'page 1: "Social Studies 100 84 2"',
    ]

    clean_extract = _case_extraction(
        student_name="Asha Verma",
        student_id="STU-2026-001",
        institution_name=institution,
        subjects=subjects_clean,
        total_obtained=339,
        total_max=400,
        percentage=84.75,
        total_credits=10,
    )
    clean_pdf = _draw_marksheet(
        institution=institution,
        student_name="Asha Verma",
        student_id="STU-2026-001",
        programme="Class XII (Science)",
        examination="Annual Examination 2026",
        subjects=subjects_clean,
        total_obtained=339,
        total_max=400,
        percentage=84.75,
        total_credits=10,
        footer="Page 1 of 1",
    )

    skewed_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 76, "credits": 3},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 88, "credits": 4},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 82, "credits": 4},
        {"subject_name": "Computer Science", "max_marks": 100, "obtained_marks": 74, "credits": 3},
    ]
    skewed_extract = _case_extraction(
        student_name="Kabir Nair",
        student_id="STU-2026-002",
        institution_name=institution,
        subjects=skewed_subjects,
        total_obtained=320,
        total_max=400,
        percentage=80.00,
        total_credits=14,
    )
    skewed_base = _draw_marksheet(
        institution=institution,
        student_name="Kabir Nair",
        student_id="STU-2026-002",
        programme="Class XII (Science)",
        examination="Annual Examination 2026",
        subjects=skewed_subjects,
        total_obtained=320,
        total_max=400,
        percentage=80.00,
        total_credits=14,
        footer="Page 1 of 1",
    )

    missing_id_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 80, "credits": 2},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 70, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 75, "credits": 3},
        {"subject_name": "Social Studies", "max_marks": 100, "obtained_marks": 75, "credits": 2},
    ]
    missing_id_extract = _case_extraction(
        student_name="Meera Iyer",
        student_id=None,
        institution_name=institution,
        subjects=missing_id_subjects,
        total_obtained=300,
        total_max=400,
        percentage=75.00,
        total_credits=10,
    )
    missing_id_pdf = _draw_marksheet(
        institution=institution,
        student_name="Meera Iyer",
        student_id=None,
        programme="Class XII (Commerce)",
        examination="Annual Examination 2026",
        subjects=missing_id_subjects,
        total_obtained=300,
        total_max=400,
        percentage=75.00,
        total_credits=10,
        footer="Page 1 of 1",
    )

    wrong_total_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 88, "credits": 2},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 91, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 79, "credits": 3},
        {"subject_name": "Social Studies", "max_marks": 100, "obtained_marks": 81, "credits": 2},
    ]
    wrong_total_extract = _case_extraction(
        student_name="Rohan Das",
        student_id="STU-2026-004",
        institution_name=institution,
        subjects=wrong_total_subjects,
        total_obtained=349,
        total_max=400,
        percentage=87.25,
        total_credits=10,
    )
    wrong_total_pdf = _draw_marksheet(
        institution=institution,
        student_name="Rohan Das",
        student_id="STU-2026-004",
        programme="Class XII (Science)",
        examination="Annual Examination 2026",
        subjects=wrong_total_subjects,
        total_obtained=349,
        total_max=400,
        percentage=87.25,
        total_credits=10,
        footer="Page 1 of 1",
    )

    wrong_pct_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 84, "credits": 3},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 90, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 76, "credits": 3},
        {"subject_name": "History", "max_marks": 100, "obtained_marks": 80, "credits": 3},
    ]
    wrong_pct_extract = _case_extraction(
        student_name="Priya Sen",
        student_id="STU-2026-005",
        institution_name=institution,
        subjects=wrong_pct_subjects,
        total_obtained=330,
        total_max=400,
        percentage=88.50,
        total_credits=12,
    )
    wrong_pct_pdf = _draw_marksheet(
        institution=institution,
        student_name="Priya Sen",
        student_id="STU-2026-005",
        programme="Class XII (Humanities)",
        examination="Annual Examination 2026",
        subjects=wrong_pct_subjects,
        total_obtained=330,
        total_max=400,
        percentage=88.50,
        total_credits=12,
        footer="Page 1 of 1",
    )

    conflict_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 90, "credits": 3},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 94, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 86, "credits": 3},
        {"subject_name": "Computer Science", "max_marks": 100, "obtained_marks": 90, "credits": 3},
    ]
    conflict_extract = _case_extraction(
        student_name="Arjun Rao",
        student_id="STU-2026-006",
        institution_name=institution,
        subjects=conflict_subjects,
        total_obtained=360,
        total_max=400,
        percentage=90.00,
        total_credits=12,
        secondary_student_name="Arjun Rau",
        secondary_student_id="STU-2026-016",
    )
    conflict_pdf = _draw_marksheet(
        institution=institution,
        student_name="Arjun Rao",
        student_id="STU-2026-006",
        programme="Class XII (Science)",
        examination="Annual Examination 2026",
        subjects=conflict_subjects,
        total_obtained=360,
        total_max=400,
        percentage=90.00,
        total_credits=12,
        footer="Page 1 of 1",
        office_name="Arjun Rau",
        office_id="STU-2026-016",
    )

    missing_page_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 82, "credits": 3},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 80, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 78, "credits": 3},
        {"subject_name": "Economics", "max_marks": 100, "obtained_marks": 80, "credits": 3},
    ]
    missing_page_extract = _case_extraction(
        student_name="Sana Khan",
        student_id="STU-2026-007",
        institution_name=institution,
        subjects=missing_page_subjects,
        total_obtained=320,
        total_max=400,
        percentage=80.00,
        total_credits=12,
        page_number=1,
        stated_total_pages=2,
    )
    missing_page_pdf = _draw_marksheet(
        institution=institution,
        student_name="Sana Khan",
        student_id="STU-2026-007",
        programme="Class XII (Commerce)",
        examination="Annual Examination 2026",
        subjects=missing_page_subjects,
        total_obtained=320,
        total_max=400,
        percentage=80.00,
        total_credits=12,
        footer="Page 1 of 2",
    )

    difficult_subjects = [
        {"subject_name": "English", "max_marks": 100, "obtained_marks": 78, "credits": 3},
        {"subject_name": "Mathematics", "max_marks": 100, "obtained_marks": 84, "credits": 3},
        {"subject_name": "Science", "max_marks": 100, "obtained_marks": 80, "credits": 3},
        {"subject_name": "Geography", "max_marks": 100, "obtained_marks": 78, "credits": 3},
    ]
    difficult_extract = _case_extraction(
        student_name="Vikram Joshi",
        student_id="STU-2026-010",
        institution_name=institution,
        subjects=difficult_subjects,
        total_obtained=320,
        total_max=400,
        percentage=80.00,
        total_credits=12,
    )
    difficult_base = _draw_marksheet(
        institution=institution,
        student_name="Vikram Joshi",
        student_id="STU-2026-010",
        programme="Class XII (Science)",
        examination="Annual Examination 2026",
        subjects=difficult_subjects,
        total_obtained=320,
        total_max=400,
        percentage=80.00,
        total_credits=12,
        footer="Page 1 of 1",
    )

    unrelated_pdf_buffer = io.BytesIO()
    uw, uh = A4
    uc = canvas.Canvas(unrelated_pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
    uc.setTitle("Library Fee Receipt")
    uc.setAuthor(institution)
    uc.setSubject("Library fee receipt sample")
    uc.setCreator("DocTrust synthetic fixture generator")
    uc.setFont("Helvetica-Bold", 16)
    uc.drawCentredString(uw / 2, uh - 70, institution)
    uc.setFont("Helvetica-Bold", 13)
    uc.drawCentredString(uw / 2, uh - 96, "LIBRARY FEE RECEIPT")
    uc.line(54, uh - 112, uw - 54, uh - 112)
    uc.setFont("Helvetica", 11)
    lines = [
        "Receipt No: REC-2026-118",
        "Date: 14/08/2026",
        "Received From: Northfield Student Welfare Office",
        "Purpose: Annual library membership and book replacement deposit",
        "Amount Received: INR 500.00",
        "Payment Mode: Demand Draft",
        "Authorised Signatory: Accounts Office",
    ]
    y = uh - 160
    for line in lines:
        uc.drawString(72, y, line)
        y -= 28
    uc.setFont("Helvetica-Oblique", 9)
    uc.drawCentredString(uw / 2, 90, "This is a fictional sample receipt.")
    uc.setFont("Helvetica", 10)
    uc.drawCentredString(uw / 2, 58, "Page 1 of 1")
    uc.showPage()
    uc.save()
    unrelated_pdf = unrelated_pdf_buffer.getvalue()

    blurred_pdf = _blurred_pdf(clean_pdf)
    skewed_pdf = _skewed_pdf(skewed_base)
    difficult_pdf = _difficult_marks_pdf(difficult_base)

    clean_evidence = _evidence_for(
        legibility="clear",
        extraction=clean_extract,
        quotes=clean_quotes,
        subject_quotes=clean_subject_quotes,
    )

    cases = [
        {
            "case_id": "case_01",
            "scenario": "clean",
            "input_file": "sample_input/marksheet_01.pdf",
            "expected_decision": "ACCEPT",
            "expected_reason_codes": [],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": clean_extract,
            "evidence": clean_evidence,
            "_pdf": clean_pdf,
        },
        {
            "case_id": "case_02",
            "scenario": "blurred",
            "input_file": "sample_input/marksheet_02.pdf",
            "expected_decision": "ABSTAIN",
            "expected_reason_codes": ["abstention.document_unreadable"],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": _case_extraction(
                student_name=None,
                student_id=None,
                institution_name=None,
                subjects=[],
                total_obtained=None,
                total_max=None,
                percentage=None,
                total_credits=None,
                page_number=None,
                stated_total_pages=None,
            ),
            "evidence": {"document": {"legibility": "unreadable"}, "fields": {}},
            "_pdf": blurred_pdf,
        },
        {
            "case_id": "case_03",
            "scenario": "skewed",
            "input_file": "sample_input/marksheet_03.pdf",
            "expected_decision": "ACCEPT",
            "expected_reason_codes": [],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": skewed_extract,
            "evidence": _evidence_for(
                legibility="clear",
                extraction=skewed_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Kabir Nair"',
                    "student_id": 'page 1: "Student ID / Roll No: STU-2026-002"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 320"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 80.00%"',
                    "page_number": 'page 1: "Page 1 of 1"',
                    "stated_total_pages": 'page 1: "Page 1 of 1"',
                    "declared_total_credits": 'page 1: "Total Credits: 14"',
                },
            ),
            "_pdf": skewed_pdf,
        },
        {
            "case_id": "case_04",
            "scenario": "missing_student_id",
            "input_file": "sample_input/marksheet_04.pdf",
            "expected_decision": "SEND_FOR_REVIEW",
            "expected_reason_codes": [
                "identity.required_missing",
                "evidence.missing",
            ],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": missing_id_extract,
            "evidence": _evidence_for(
                legibility="clear",
                extraction=missing_id_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Meera Iyer"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 300"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 75.00%"',
                    "page_number": 'page 1: "Page 1 of 1"',
                    "stated_total_pages": 'page 1: "Page 1 of 1"',
                    "declared_total_credits": 'page 1: "Total Credits: 10"',
                },
                missing_fields={"student_id"},
            ),
            "_pdf": missing_id_pdf,
        },
        {
            "case_id": "case_05",
            "scenario": "incorrect_subject_total",
            "input_file": "sample_input/marksheet_05.pdf",
            "expected_decision": "SEND_FOR_REVIEW",
            "expected_reason_codes": ["totals.mismatch"],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": wrong_total_extract,
            "evidence": _evidence_for(
                legibility="clear",
                extraction=wrong_total_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Rohan Das"',
                    "student_id": 'page 1: "Student ID / Roll No: STU-2026-004"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 349"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 87.25%"',
                    "page_number": 'page 1: "Page 1 of 1"',
                    "stated_total_pages": 'page 1: "Page 1 of 1"',
                    "declared_total_credits": 'page 1: "Total Credits: 10"',
                },
            ),
            "_pdf": wrong_total_pdf,
        },
        {
            "case_id": "case_06",
            "scenario": "incorrect_percentage",
            "input_file": "sample_input/marksheet_06.pdf",
            "expected_decision": "SEND_FOR_REVIEW",
            "expected_reason_codes": ["percentage.mismatch"],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": wrong_pct_extract,
            "evidence": _evidence_for(
                legibility="clear",
                extraction=wrong_pct_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Priya Sen"',
                    "student_id": 'page 1: "Student ID / Roll No: STU-2026-005"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 330"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 88.50%"',
                    "page_number": 'page 1: "Page 1 of 1"',
                    "stated_total_pages": 'page 1: "Page 1 of 1"',
                    "declared_total_credits": 'page 1: "Total Credits: 12"',
                },
            ),
            "_pdf": wrong_pct_pdf,
        },
        {
            "case_id": "case_07",
            "scenario": "conflicting_student_identity",
            "input_file": "sample_input/marksheet_07.pdf",
            "expected_decision": "SEND_FOR_REVIEW",
            "expected_reason_codes": [
                "identity.secondary_conflict",
                "identity.secondary_conflict",
            ],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": conflict_extract,
            "evidence": _evidence_for(
                legibility="clear",
                extraction=conflict_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Arjun Rao"',
                    "student_id": 'page 1: "Student ID / Roll No: STU-2026-006"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "secondary_student_name": 'page 1: "Office Register Name: Arjun Rau"',
                    "secondary_student_id": 'page 1: "Office Register Student ID: STU-2026-016"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 360"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 90.00%"',
                    "page_number": 'page 1: "Page 1 of 1"',
                    "stated_total_pages": 'page 1: "Page 1 of 1"',
                    "declared_total_credits": 'page 1: "Total Credits: 12"',
                },
            ),
            "_pdf": conflict_pdf,
        },
        {
            "case_id": "case_08",
            "scenario": "missing_page",
            "input_file": "sample_input/marksheet_08.pdf",
            "expected_decision": "SEND_FOR_REVIEW",
            "expected_reason_codes": ["completeness.missing_page"],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": missing_page_extract,
            "evidence": _evidence_for(
                legibility="clear",
                extraction=missing_page_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Sana Khan"',
                    "student_id": 'page 1: "Student ID / Roll No: STU-2026-007"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 320"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 80.00%"',
                    "page_number": 'page 1: "Page 1 of 2"',
                    "stated_total_pages": 'page 1: "Page 1 of 2"',
                    "declared_total_credits": 'page 1: "Total Credits: 12"',
                },
            ),
            "_pdf": missing_page_pdf,
        },
        {
            "case_id": "case_09",
            "scenario": "unrelated_document",
            "input_file": "sample_input/marksheet_09.pdf",
            "expected_decision": "ABSTAIN",
            "expected_reason_codes": ["classification.unrelated_document"],
            "classification": {"label": "unrelated_document"},
            "page_count": 1,
            "extraction": {
                "student_name": None,
                "student_id": None,
                "institution_name": None,
                "secondary_student_name": None,
                "secondary_student_id": None,
                "total_obtained": None,
                "total_max": None,
                "percentage": None,
                "page_number": None,
                "stated_total_pages": None,
                "declared_total_credits": None,
                "subjects": [],
            },
            "evidence": {"document": {"legibility": "clear"}, "fields": {}},
            "_pdf": unrelated_pdf,
        },
        {
            "case_id": "case_10",
            "scenario": "difficult_to_read_marks",
            "input_file": "sample_input/marksheet_10.pdf",
            "expected_decision": "SEND_FOR_REVIEW",
            "expected_reason_codes": [
                "evidence.document_low_legibility",
                "evidence.uncertain",
                "evidence.unclear_readability",
                "evidence.low_confidence",
            ],
            "classification": {"label": "academic_marksheet"},
            "page_count": 1,
            "extraction": difficult_extract,
            "evidence": _evidence_for(
                legibility="low",
                extraction=difficult_extract,
                quotes={
                    "student_name": 'page 1: "Student Name: Vikram Joshi"',
                    "student_id": 'page 1: "Student ID / Roll No: STU-2026-010"',
                    "institution_name": 'page 1: "Northfield Demonstration Academy"',
                    "total_obtained": 'page 1: "Total Marks Obtained: 320"',
                    "total_max": 'page 1: "Maximum Total Marks: 400"',
                    "percentage": 'page 1: "Percentage: 80.00%"',
                    "page_number": 'page 1: "Page 1 of 1"',
                    "stated_total_pages": 'page 1: "Page 1 of 1"',
                    "declared_total_credits": 'page 1: "Total Credits: 12"',
                },
                uncertain_rows={1, 2},
            ),
            "_pdf": difficult_pdf,
        },
    ]
    return cases


def main() -> None:
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    cases = build_cases()
    public_cases: list[dict[str, Any]] = []
    for case in cases:
        pdf = case.pop("_pdf")
        path = ROOT / "playground_workflow" / case["input_file"]
        path.write_bytes(pdf)
        public_cases.append(case)
    ground_truth = {
        "schema_version": "1.0",
        "description": "Isolated ground truth for synthetic DocTrust marksheet fixtures. Never embed this file in model inputs or prompts.",
        "note": "Synthetic expectations only; no live Patram 1.5 inference was run to produce these labels.",
        "cases": public_cases,
    }
    out = EXPECTED_DIR / "ground_truth.json"
    out.write_text(json.dumps(ground_truth, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {len(public_cases)} PDFs to {INPUT_DIR}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
