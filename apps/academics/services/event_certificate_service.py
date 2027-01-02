import io
import os
from django.core.files.base import ContentFile
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas


EVENT_CERT_CONFIG = {
    "FDP": {
        "prefix": "FDP",
        "subtitle": "FACULTY DEVELOPMENT PROGRAM (FDP)",
        "body_label": "Faculty Development Program (FDP)",
    },
    "GUEST_LECTURE": {
        "prefix": "GL",
        "subtitle": "GUEST LECTURE",
        "body_label": "Guest Lecture",
    },
    "WORKSHOP": {
        "prefix": "WS",
        "subtitle": "TECHNICAL WORKSHOP",
        "body_label": "Technical Workshop",
    },
    "HANDS_ON_TRAINING": {
        "prefix": "TRN",
        "subtitle": "HANDS-ON TRAINING PROGRAM",
        "body_label": "Hands-on Training Program",
    },
}


def build_academic_event_certificate_pdf(cert, base_url="http://127.0.0.1:8001"):
    # 1. Generate and attach QR code image
    cert.generate_qr_image(base_url=base_url)

    reg = cert.registration
    event = cert.event

    buffer = io.BytesIO()
    width, height = landscape(A4)
    c = canvas.Canvas(buffer, pagesize=landscape(A4))

    # Double Decorative Border
    c.setStrokeColor(colors.HexColor("#0F2C59"))
    c.setLineWidth(4)
    c.rect(24, 24, width - 48, height - 48)
    c.setStrokeColor(colors.HexColor("#C59B27"))
    c.setLineWidth(1.5)
    c.rect(32, 32, width - 64, height - 64)

    # Header
    c.setFont("Helvetica-Bold", 22)
    c.setFillColor(colors.HexColor("#0F2C59"))
    c.drawCentredString(width / 2, height - 80, "SKM ELECTRONICS")

    c.setFont("Helvetica", 11)
    c.setFillColor(colors.HexColor("#4A5568"))
    c.drawCentredString(
        width / 2,
        height - 100,
        "Perungudi, Chennai, Tamil Nadu | R&D, Embedded Systems & Academic Training",
    )

    # Draw Participant Photo on Top-Right if available on linked User
    user = cert.user or reg.user
    if (
        user
        and getattr(user, "photo", None)
        and hasattr(user.photo, "path")
        and os.path.exists(user.photo.path)
    ):
        c.drawImage(
            user.photo.path,
            width - 145,
            height - 165,
            width=80,
            height=90,
            preserveAspectRatio=True,
            mask="auto",
        )
    #configure
    cfg = EVENT_CERT_CONFIG.get(
    event.event_type,
    {
        "subtitle": event.get_event_type_display().upper(),
        "body_label": event.get_event_type_display(),
    },
    )
    # Certificate Title
    event_label = event.get_event_type_display().upper()
    c.setFont("Helvetica-Bold", 25)
    c.setFillColor(colors.HexColor("#1A202C"))
    c.drawCentredString(width / 2, height - 155, "CERTIFICATE OF PARTICIPATION")

    c.setFont("Helvetica-Bold", 13)
    c.setFillColor(colors.HexColor("#C59B27"))
    c.drawCentredString(width / 2, height - 178, cfg["subtitle"])

    # Participant Details
    c.setFont("Helvetica", 13)
    c.setFillColor(colors.black)
    c.drawCentredString(width / 2, height - 220, "This is to proudly certify that")

    c.setFont("Helvetica-Bold", 22)
    c.setFillColor(colors.HexColor("#0F2C59"))
    c.drawCentredString(width / 2, height - 255, reg.participant_name.upper())

    meta_parts = [
        reg.designation_or_roll_no,
        f"Roll No: {reg.university_roll_no}" if getattr(reg, "university_roll_no", "") else "",
        reg.department,
        reg.college_name,
    ]
    role_line = " | ".join(filter(None, meta_parts))
    c.setFont("Helvetica", 11.5)
    c.setFillColor(colors.HexColor("#2D3748"))
    c.drawCentredString(width / 2, height - 280, role_line)

    # Event Description
    c.setFont("Helvetica", 13)
    c.setFillColor(colors.black)
    c.drawCentredString(
        width / 2,
        height - 315,
        f"has successfully participated in the {cfg['body_label']} on",
    )

    c.setFont("Helvetica-Bold", 15)
    c.drawCentredString(width / 2, height - 342, f'"{event.title}"')

    start_str = event.start_datetime.strftime("%d %b %Y")
    end_str = event.end_datetime.strftime("%d %b %Y")
    date_range = start_str if start_str == end_str else f"{start_str} to {end_str}"

    c.setFont("Helvetica", 11.5)
    c.drawCentredString(
        width / 2,
        height - 368,
        f"Date: {date_range} | Resource Person: {event.speaker_name} ({event.speaker_organization})",
    )

    # Footer & QR Code
    c.setFont("Helvetica-Bold", 10)
    c.drawString(55, 85, f"Certificate No: {cert.certificate_number}")
    c.setFont("Helvetica", 10)
    c.drawString(55, 68, f"Issued Date: {cert.issued_date.strftime('%d-%m-%Y')}")
    # c.drawString(55, 52, f"Verify at: {cert.get_verification_url(base_url=base_url)}")

    if cert.qr_code and hasattr(cert.qr_code, "path") and os.path.exists(cert.qr_code.path):
        c.drawImage(cert.qr_code.path, width - 145, 48, width=85, height=85)

    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(width / 2, 65, "Authorized Signatory - SKM Electronics")

    c.showPage()
    c.save()

    pdf_filename = f"{cert.certificate_number}.pdf"
    cert.certificate_pdf.save(pdf_filename, ContentFile(buffer.getvalue()), save=False)
    cert.save(update_fields=["qr_code", "certificate_pdf", "updated_at"])
    return cert
