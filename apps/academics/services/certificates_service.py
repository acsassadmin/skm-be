import io
import os
from django.conf import settings
from django.core.files.base import ContentFile
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Brand Palette (Deep Navy & Antique Gold)
NAVY = colors.HexColor("#0F294A")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748B")
GOLD = colors.HexColor("#C59B27")
GOLD_LIGHT = colors.HexColor("#FBF8F1")
BORDER_GRAY = colors.HexColor("#CBD5E1")


def _draw_certificate_frame(canvas, doc):
    """Draws decorative double borders, corner ornaments, and subtle watermark."""
    canvas.saveState()
    width, height = landscape(A4)

    # 1. Soft Ivory/Cream Background Tint
    canvas.setFillColor(colors.HexColor("#FFFEFA"))
    canvas.rect(0, 0, width, height, fill=1, stroke=0)

    # 2. Outer Heavy Navy Border
    margin_outer = 22
    canvas.setStrokeColor(NAVY)
    canvas.setLineWidth(3.5)
    canvas.rect(
        margin_outer,
        margin_outer,
        width - 2 * margin_outer,
        height - 2 * margin_outer,
        fill=0,
        stroke=1,
    )

    # 3. Inner Fine Gold Border
    margin_inner = 30
    canvas.setStrokeColor(GOLD)
    canvas.setLineWidth(1.2)
    canvas.rect(
        margin_inner,
        margin_inner,
        width - 2 * margin_inner,
        height - 2 * margin_inner,
        fill=0,
        stroke=1,
    )

    # 4. Corner Gold Accent Squares
    sq = 10
    corners = [
        (margin_outer, margin_outer),
        (width - margin_outer - sq, margin_outer),
        (margin_outer, height - margin_outer - sq),
        (width - margin_outer - sq, height - margin_outer - sq),
    ]
    canvas.setFillColor(GOLD)
    for cx, cy in corners:
        canvas.rect(cx, cy, sq, sq, fill=1, stroke=0)

    # 5. Subtle Diagonal Watermark
    canvas.saveState()
    canvas.translate(width / 2, height / 2)
    canvas.rotate(25)
    canvas.setFont("Helvetica-Bold", 54)
    canvas.setFillColor(colors.Color(0.06, 0.16, 0.29, alpha=0.04))
    canvas.drawCentredString(0, 0, "CERTIFIED INTERNSHIP")
    canvas.restoreState()

    canvas.restoreState()


def build_internship_certificate_pdf(
    certificate,
    base_url="https://yourdomain.com",
    organization_name="SKM TECH ACADEMY & RESEARCH LABS",
    organization_tagline="ISO 9001:2015 Certified | Industry & Academic Innovation Partner",
    logo_path=None,
):
    """Generates QR code + executive landscape PDF certificate with student photo."""
    certificate.generate_qr_image(base_url=base_url)

    reg = certificate.registration
    user = reg.user
    student_profile = certificate.student or getattr(user, "student_profile", None)
    college_name = student_profile.college_name if student_profile else ""
    roll_number = student_profile.roll_number if student_profile else ""
    program_title = reg.program.title if reg.program else reg.custom_domain
    mentor_name = reg.assigned_mentor.name if reg.assigned_mentor else "Program Coordinator"
    mentor_designation = (
        reg.assigned_mentor.designation
        if (reg.assigned_mentor and reg.assigned_mentor.designation)
        else "Project & Internship Mentor"
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        topMargin=44,
        bottomMargin=40,
        leftMargin=52,
        rightMargin=52,
    )

    styles = getSampleStyleSheet()

    org_style = ParagraphStyle(
        "OrgName",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        textColor=NAVY,
        alignment=TA_LEFT,
    )
    tagline_style = ParagraphStyle(
        "OrgTagline",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=MUTED,
        alignment=TA_LEFT,
    )
    badge_style = ParagraphStyle(
        "CertBadge",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=14,
        textColor=GOLD,
        alignment=TA_CENTER,
        spaceBefore=4,
    )
    title_style = ParagraphStyle(
        "CertTitle",
        parent=styles["Title"],
        fontName="Times-Bold",
        fontSize=28,
        leading=32,
        textColor=NAVY,
        alignment=TA_CENTER,
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "CertSubtitle",
        parent=styles["Normal"],
        fontName="Times-Italic",
        fontSize=13,
        leading=16,
        textColor=MUTED,
        alignment=TA_CENTER,
        spaceAfter=6,
    )
    name_style = ParagraphStyle(
        "StudentName",
        parent=styles["Heading1"],
        fontName="Times-BoldItalic",
        fontSize=26,
        leading=30,
        textColor=colors.HexColor("#0B192C"),
        alignment=TA_CENTER,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "CertBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=11.5,
        leading=18,
        textColor=SLATE,
        alignment=TA_CENTER,
        spaceAfter=10,
    )
    meta_left_style = ParagraphStyle(
        "MetaLeft",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=SLATE,
        alignment=TA_LEFT,
    )
    meta_center_style = ParagraphStyle(
        "MetaCenter",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=MUTED,
        alignment=TA_CENTER,
    )
    sign_style = ParagraphStyle(
        "SignText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=NAVY,
        alignment=TA_CENTER,
    )

    # Optional Organization Logo
    logo_flowable = ""
    if logo_path and os.path.exists(logo_path):
        logo_flowable = Image(logo_path, width=52, height=52)

    # Student Photo Flowable (validated earlier in view)
    student_photo_flowable = ""
    if user.photo and hasattr(user.photo, "path") and os.path.exists(user.photo.path):
        student_photo_flowable = Image(user.photo.path, width=74, height=84)

    # Top Header Table: [Logo | Organization Info | Student Photo]
    brand_text = Paragraph(
        f"{organization_name}<br/><font size='8.5' color='#64748B'>{organization_tagline}</font>",
        org_style,
    )
    header_table = Table(
        [[logo_flowable, brand_text, student_photo_flowable]],
        colWidths=[65 if logo_flowable else 10, 580 if logo_flowable else 635, 93],
    )
    header_styles = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "LEFT"),
        ("ALIGN", (1, 0), (1, 0), "LEFT"),
        ("ALIGN", (2, 0), (2, 0), "RIGHT"),
    ]
    if student_photo_flowable:
        header_styles.extend(
            [
                ("BOX", (2, 0), (2, 0), 1.5, GOLD),
                ("BACKGROUND", (2, 0), (2, 0), colors.white),
                ("TOPPADDING", (2, 0), (2, 0), 3),
                ("BOTTOMPADDING", (2, 0), (2, 0), 3),
                ("LEFTPADDING", (2, 0), (2, 0), 3),
                ("RIGHTPADDING", (2, 0), (2, 0), 3),
            ]
        )
    header_table.setStyle(TableStyle(header_styles))

    # Build Descriptive Body Text
    college_part = f" from <b>{college_name}</b>" if college_name else ""
    roll_part = f" (Reg/Roll No: <b>{roll_number}</b>)" if roll_number else ""
    date_part = ""
    if reg.actual_start_date and reg.actual_end_date:
        date_part = (
            f" conducted from <b>{reg.actual_start_date:%d %b %Y}</b> "
            f"to <b>{reg.actual_end_date:%d %b %Y}</b>"
        )

    story = [
        header_table,
        Spacer(1, 4),
        Paragraph("★  OFFICIAL CREDENTIAL  ★", badge_style),
        Paragraph("CERTIFICATE OF INTERNSHIP", title_style),
        HRFlowable(
            width="45%",
            thickness=1.5,
            color=GOLD,
            spaceBefore=2,
            spaceAfter=10,
            hAlign="CENTER",
        ),
        Paragraph("This is to proudly certify that", subtitle_style),
        Paragraph(user.full_name.upper(), name_style),
        HRFlowable(
            width="55%",
            thickness=0.8,
            color=BORDER_GRAY,
            spaceBefore=0,
            spaceAfter=10,
            hAlign="CENTER",
        ),
        Paragraph(
            f"Student{college_part}{roll_part}, has successfully completed a "
            f"<b>{reg.duration_days}-Day {reg.get_mode_display()} Internship</b> in the domain of<br/>"
            f"<font size='13.5' color='#0F294A'><b>“{program_title}”</b></font><br/>"
            f"{date_part}. During this tenure, the candidate demonstrated strong technical competence, "
            f"professionalism, and dedication toward assigned project deliverables.",
            body_style,
        ),
        Spacer(1, 10),
    ]

    # Bottom Footer: [Verification Details | QR Code Box | Mentor & Director Signatures]
    qr_img = Image(certificate.qr_code.path, width=74, height=74)
    qr_box = Table(
        [
            [qr_img],
            [Paragraph("Scan to Verify", meta_center_style)],
        ],
        colWidths=[88],
    )
    qr_box.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BOX", (0, 0), (-1, -1), 1, GOLD),
                ("BACKGROUND", (0, 0), (-1, -1), GOLD_LIGHT),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    
    student_uid = student_profile.id if student_profile else user.id
    details_block = Paragraph(
        f"<b>Certificate No:</b> {certificate.certificate_number}<br/>"
        f"<b>Application ID:</b> {reg.application_number}<br/>"
        f"<b>Student ID:</b> STU-{student_uid:04d}<br/>"
        f"<b>Date of Issue:</b> {certificate.issued_date:%d %B %Y}",
        meta_left_style,
    )

    signatures_table = Table(
        [
            [
                Paragraph(
                    f"__________________________<br/>"
                    f"<b>{mentor_name}</b><br/>"
                    f"<font size='8' color='#64748B'>{mentor_designation}</font>",
                    sign_style,
                ),
                Paragraph(
                    f"__________________________<br/>"
                    f"<b>Program Director</b><br/>"
                    f"<font size='8' color='#64748B'>Authorized Signatory</font>",
                    sign_style,
                ),
            ]
        ],
        colWidths=[165, 165],
    )
    signatures_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ]
        )
    )

    footer_table = Table(
        [[details_block, qr_box, signatures_table]],
        colWidths=[240, 148, 350],
    )
    footer_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (0, 0), "LEFT"),
                ("ALIGN", (1, 0), (1, 0), "CENTER"),
                ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )

    story.append(footer_table)

    doc.build(
        story,
        onFirstPage=_draw_certificate_frame,
        onLaterPages=_draw_certificate_frame,
    )

    pdf_filename = f"{certificate.certificate_number}.pdf"
    certificate.certificate_pdf.save(
        pdf_filename, ContentFile(buffer.getvalue()), save=False
    )
    certificate.save()
    return certificate

