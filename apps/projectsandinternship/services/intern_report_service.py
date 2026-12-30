import io

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    HRFlowable,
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
BORDER_GRAY = colors.HexColor("#CBD5E1")


def build_internship_logbook_pdf(
    registration,
    reports_queryset,
    organization_name="SKM ELECTRONICS",
    organization_tagline="Perungudi, Chennai | Industry & Academic Innovation Partner",
):
    """
    Generates an A4 Landscape printable Internship Daily Logbook PDF
    containing intern profile details, daily check-in/out logs, targets,
    work summaries, supervisor remarks, and signature blocks.
    """
    user = registration.user
    student_profile = getattr(user, "student_profile", None)
    college_name = student_profile.college_name if student_profile else "-"
    roll_number = student_profile.roll_number if student_profile else "-"
    degree_course = (
        f"{student_profile.degree} - {student_profile.course}".strip(" -")
        if student_profile
        else "-"
    )
    program_title = (
        registration.program.title
        if registration.program
        else registration.custom_domain
    )
    mentor_name = (
        registration.assigned_mentor.name
        if registration.assigned_mentor
        else "Unassigned"
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        topMargin=28,
        bottomMargin=28,
        leftMargin=28,
        rightMargin=28,
    )

    styles = getSampleStyleSheet()
    style_org = ParagraphStyle(
        "LogOrg",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=17,
        textColor=NAVY,
    )
    style_badge = ParagraphStyle(
        "LogBadge",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=GOLD,
        alignment=TA_RIGHT,
    )
    style_normal = ParagraphStyle(
        "LogBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11,
        textColor=SLATE,
    )
    style_muted = ParagraphStyle(
        "LogMuted",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=11,
        textColor=MUTED,
    )
    style_tbl_hdr = ParagraphStyle(
        "LogTblHdr",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
        alignment=TA_CENTER,
    )
    style_cell = ParagraphStyle(
        "LogCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.8,
        leading=10.5,
        textColor=SLATE,
    )
    style_sign = ParagraphStyle(
        "LogSign",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=NAVY,
        alignment=TA_CENTER,
    )

    elements = []

    header_tbl = Table(
        [
            [
                Paragraph(
                    f"{organization_name}<br/><font size='8' color='#64748B'>{organization_tagline}</font>",
                    style_org,
                ),
                Paragraph(
                    "INTERNSHIP DAILY LOGBOOK<br/><font size='8' color='#64748B'>Attendance & Work Progress Register</font>",
                    style_badge,
                ),
            ]
        ],
        colWidths=[515, 270],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 6))
    elements.append(
        HRFlowable(width="100%", thickness=1.5, color=NAVY, spaceAfter=8)
    )

    period_str = "-"
    if registration.actual_start_date:
        end_str = (
            f"{registration.actual_end_date:%d %b %Y}"
            if registration.actual_end_date
            else "Ongoing"
        )
        period_str = f"{registration.actual_start_date:%d %b %Y} to {end_str}"

    info_data = [
        [
            Paragraph(f"<b>Intern Name:</b> {user.full_name}", style_normal),
            Paragraph(
                f"<b>Application No:</b> {registration.application_number}", style_normal
            ),
            Paragraph(
                f"<b>Duration:</b> {registration.duration_days} Days ({registration.get_mode_display()})",
                style_normal,
            ),
        ],
        [
            Paragraph(f"<b>College:</b> {college_name}", style_normal),
            Paragraph(f"<b>Roll / Reg No:</b> {roll_number}", style_normal),
            Paragraph(f"<b>Period:</b> {period_str}", style_normal),
        ],
        [
            Paragraph(f"<b>Course / Dept:</b> {degree_course}", style_normal),
            Paragraph(f"<b>Domain:</b> {program_title}", style_normal),
            Paragraph(f"<b>Supervisor / Mentor:</b> {mentor_name}", style_normal),
        ],
    ]
    info_tbl = Table(info_data, colWidths=[275, 255, 255])
    info_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(info_tbl)
    elements.append(Spacer(1, 10))
    col_widths = [32, 62, 78, 165, 210, 168, 70]
    table_rows = [
        [
            Paragraph("Day", style_tbl_hdr),
            Paragraph("Date", style_tbl_hdr),
            Paragraph("In / Out<br/>(Hours)", style_tbl_hdr),
            Paragraph("Daily Target", style_tbl_hdr),
            Paragraph("Work Completed / Summary", style_tbl_hdr),
            Paragraph("Supervisor Remarks", style_tbl_hdr),
            Paragraph("Status /<br/>Sign-off", style_tbl_hdr),
        ]
    ]

    total_logged_hours = 0.0
    approved_count = 0

    for rep in reports_queryset:
        total_logged_hours += float(rep.total_hours or 0)
        if rep.review_status == "APPROVED":
            approved_count += 1

        in_str = rep.check_in_time.strftime("%I:%M %p") if rep.check_in_time else "-"
        out_str = rep.check_out_time.strftime("%I:%M %p") if rep.check_out_time else "-"
        hrs_str = f"<b>{rep.total_hours} hrs</b>" if rep.total_hours else "-"

        remarks_text = rep.supervisor_remarks or "-"
        if rep.supervisor_rating:
            remarks_text += f"<br/><font size='7' color='#0F294A'><b>Rating: {rep.supervisor_rating}/5</b></font>"

        reviewer_line = ""
        if rep.reviewed_by:
            reviewer_line = f"<br/><font size='6.8' color='#475569'>By: {rep.reviewed_by.full_name}</font>"

        table_rows.append(
            [
                Paragraph(f"<b>{rep.day_number}</b>", style_cell),
                Paragraph(rep.report_date.strftime("%d-%b-%Y"), style_cell),
                Paragraph(f"In: {in_str}<br/>Out: {out_str}<br/>{hrs_str}", style_cell),
                Paragraph(rep.daily_target.replace("\n", "<br/>"), style_cell),
                Paragraph(
                    (rep.work_summary or "-").replace("\n", "<br/>"), style_cell
                ),
                Paragraph(remarks_text.replace("\n", "<br/>"), style_cell),
                Paragraph(
                    f"<b>{rep.get_review_status_display()}</b>{reviewer_line}",
                    style_cell,
                ),
            ]
        )

    if len(table_rows) == 1:
        table_rows.append(
            [
                "",
                "",
                "",
                Paragraph("No daily log entries recorded yet.", style_muted),
                "",
                "",
                "",
            ]
        )

    log_tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
    tbl_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ALIGN", (0, 0), (1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for r_idx in range(1, len(table_rows)):
        if r_idx % 2 == 0:
            tbl_style_cmds.append(
                ("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC"))
            )

    log_tbl.setStyle(TableStyle(tbl_style_cmds))
    elements.append(log_tbl)
    elements.append(Spacer(1, 14))

    summary_text = Paragraph(
        f"<b>Total Entries Logged:</b> {reports_queryset.count()} &nbsp;|&nbsp; "
        f"<b>Approved Logs:</b> {approved_count} &nbsp;|&nbsp; "
        f"<b>Total Logged Hours:</b> {total_logged_hours:.2f} hrs",
        style_normal,
    )
    footer_tbl = Table(
        [
            [
                summary_text,
                Paragraph(
                    "___________________________<br/><b>Intern Signature</b>",
                    style_sign,
                ),
                Paragraph(
                    f"___________________________<br/><b>{mentor_name}</b><br/>"
                    "<font size='7.5' color='#64748B'>Supervisor / Mentor Signature</font>",
                    style_sign,
                ),
            ]
        ],
        colWidths=[385, 200, 200],
    )
    footer_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    elements.append(footer_tbl)

    doc.build(elements)
    buffer.seek(0)
    return buffer