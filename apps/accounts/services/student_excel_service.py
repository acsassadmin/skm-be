import datetime
import io
import re

import openpyxl
from accounts.models import Role, StudentProfile, User
from django.db import transaction
from openpyxl.styles import Alignment, Font, PatternFill

TEMPLATE_HEADERS = [
    "full_name*",
    "email*",
    "phone*",
    "college_name*",
    "university_name",
    "degree*",
    "course*",
    "year_of_completion*",
    "roll_number",
    "gender",
    "date_of_birth",
    "city",
    "state",
    "pincode",
    "address",
    "skills",
    "domain_interest",
]

SAMPLE_ROW = [
    "Arjun Kumar",
    "arjun.ece2026@stjosephs.ac.in",
    "9876543210",
    "St. Joseph's Institute of Technology",
    "Anna University",
    "B.E.",
    "Electronics and Communication Engineering",
    2026,
    "22EC104",
    "MALE",
    "2004-08-15",
    "Chennai",
    "Tamil Nadu",
    "600119",
    "12 Anna Nagar, Chennai",
    "Embedded C, IoT, Python, PCB Design",
    "Embedded Systems & IoT",
]


def generate_student_import_template() -> io.BytesIO:
    wb = openpyxl.Workbook()

    # Sheet 1: Students Data
    ws = wb.active
    ws.title = "Students_Template"

    header_fill = PatternFill(
        start_color="1E3A8A", end_color="1E3A8A", fill_type="solid"
    )
    header_font = Font(color="FFFFFF", bold=True)

    for col_idx, header in enumerate(TEMPLATE_HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = max(
            len(header) + 6, 18
        )

    for col_idx, val in enumerate(SAMPLE_ROW, start=1):
        ws.cell(row=2, column=col_idx, value=val)

    # Sheet 2: Instructions_Guide
    guide = wb.create_sheet(title="Instructions_Guide")
    guide.append(["Column", "Required", "Format / Notes"])
    instructions = [
        ("full_name*", "Yes", "Student's full name (e.g. Arjun Kumar)"),
        ("email*", "Yes", "Unique student email address (used for login)"),
        ("phone*", "Yes", "10-digit mobile number"),
        ("college_name*", "Yes", "Full name of the college/institution"),
        ("university_name", "No", "Affiliated university (e.g. Anna University)"),
        ("degree*", "Yes", "Degree program (e.g. B.E., B.Tech, B.Sc, M.E., MCA)"),
        ("course*", "Yes", "Department / Branch (e.g. ECE, EEE, CSE, Mechanical)"),
        ("year_of_completion*", "Yes", "4-digit graduation year (e.g. 2026)"),
        (
            "roll_number",
            "Recommended",
            "College roll/register number (used to generate default password SKM@<roll_number>)",
        ),
        ("gender", "No", "MALE, FEMALE, or OTHER"),
        ("date_of_birth", "No", "YYYY-MM-DD (e.g. 2004-08-15)"),
        (
            "city / state / pincode / address",
            "No",
            "Optional residential location details",
        ),
        ("skills", "No", "Comma-separated technical skills"),
        ("domain_interest", "No", "Area of interest (e.g. IoT, Robotics, VLSI, AI/ML)"),
    ]
    for row in instructions:
        guide.append(list(row))

    guide.column_dimensions["A"].width = 30
    guide.column_dimensions["B"].width = 14
    guide.column_dimensions["C"].width = 75

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def _clean_str(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value)).strip()
    return str(value).strip()


def _parse_dob(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date_of_birth '{raw}'. Use YYYY-MM-DD.")


def _build_default_password(roll_number: str, phone: str) -> str:
    clean_roll = re.sub(r"[^A-Za-z0-9]", "", roll_number or "")
    if clean_roll:
        return f"SKM@{clean_roll}"
    clean_phone = re.sub(r"\D", "", phone or "")
    suffix = clean_phone[-4:] if len(clean_phone) >= 4 else "2026"
    return f"SKM@{suffix}"


def import_students_from_excel(
    file_obj, forced_college_name: str = "", default_college_name: str = ""
) -> dict:
    wb = openpyxl.load_workbook(file_obj, data_only=True)
    ws = wb["Students_Template"] if "Students_Template" in wb.sheetnames else wb.active

    raw_headers = [_clean_str(cell.value).rstrip("*").lower() for cell in ws[1]]
    required_cols = {
        "full_name",
        "email",
        "phone",
        "degree",
        "course",
        "year_of_completion",
    }
    if not default_college_name and not forced_college_name:
        required_cols.add("college_name")

    missing_cols = required_cols - set(raw_headers)
    if missing_cols:
        raise ValueError(
            f"Missing required Excel columns: {', '.join(sorted(missing_cols))}"
        )

    student_role, _ = Role.objects.get_or_create(
        code="STUDENT",
        defaults={"name": "Student", "requires_approval": False, "is_active": True},
    )

    created_count = 0
    updated_count = 0
    errors = []
    credentials = []

    for row_num, row_values in enumerate(
        ws.iter_rows(min_row=2, values_only=True), start=2
    ):
        if not any(row_values):
            continue

        row_data = dict(zip(raw_headers, row_values))
        email = _clean_str(row_data.get("email")).lower()
        full_name = _clean_str(row_data.get("full_name"))
        phone = _clean_str(row_data.get("phone"))
        if forced_college_name:
            college_name = forced_college_name.strip()
        else:
            college_name = (
                _clean_str(row_data.get("college_name")) or default_college_name.strip()
            )

        degree = _clean_str(row_data.get("degree"))
        course = _clean_str(row_data.get("course"))
        yoc_raw = _clean_str(row_data.get("year_of_completion"))
        roll_number = _clean_str(row_data.get("roll_number"))

        # Row-level validation
        row_errors = []
        if not full_name:
            row_errors.append("full_name is required")
        if not email or "@" not in email:
            row_errors.append("valid email is required")
        if not phone:
            row_errors.append("phone is required")
        if not college_name:
            row_errors.append("college_name is required")
        if not degree:
            row_errors.append("degree is required")
        if not course:
            row_errors.append("course is required")
        if not yoc_raw.isdigit() or not (2000 <= int(yoc_raw) <= 2100):
            row_errors.append("year_of_completion must be a valid 4-digit year")

        gender = _clean_str(row_data.get("gender")).upper()
        if gender and gender not in {"MALE", "FEMALE", "OTHER"}:
            row_errors.append("gender must be MALE, FEMALE, or OTHER")

        try:
            dob = _parse_dob(row_data.get("date_of_birth"))
        except ValueError as e:
            row_errors.append(str(e))
            dob = None

        if row_errors:
            errors.append(
                {"row": row_num, "email": email or None, "errors": row_errors}
            )
            continue

        try:
            with transaction.atomic():
                user = User.objects.filter(email=email).first()
                is_new_user = user is None
                temp_password = _build_default_password(roll_number, phone)

                if is_new_user:
                    user = User.objects.create_user(
                        email=email,
                        username=email,
                        password=temp_password,
                        full_name=full_name,
                        phone=phone,
                        is_active=True,
                        is_approved=True,
                    )
                else:
                    user.full_name = full_name
                    user.phone = phone
                    user.is_active = True
                    user.save(update_fields=["full_name", "phone", "is_active"])

                user.roles.add(student_role)

                StudentProfile.objects.update_or_create(
                    user=user,
                    defaults={
                        "college_name": college_name,
                        "university_name": _clean_str(row_data.get("university_name")),
                        "degree": degree,
                        "course": course,
                        "year_of_completion": int(yoc_raw),
                        "roll_number": roll_number,
                        "date_of_birth": dob,
                        "gender": gender,
                        "city": _clean_str(row_data.get("city")),
                        "state": _clean_str(row_data.get("state")),
                        "pincode": _clean_str(row_data.get("pincode")),
                        "address": _clean_str(row_data.get("address")),
                        "skills": _clean_str(row_data.get("skills")),
                        "domain_interest": _clean_str(row_data.get("domain_interest")),
                    },
                )

                if is_new_user:
                    created_count += 1
                    credentials.append(
                        {
                            "row": row_num,
                            "full_name": full_name,
                            "email": email,
                            "temporary_password": temp_password,
                        }
                    )
                else:
                    updated_count += 1

        except Exception as exc:
            errors.append({"row": row_num, "email": email, "errors": [str(exc)]})

    return {
        "total_processed": created_count + updated_count + len(errors),
        "created": created_count,
        "updated": updated_count,
        "failed": len(errors),
        "new_student_credentials": credentials,
        "errors": errors,
    }
