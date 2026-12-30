from django.urls import path

from .internship_view import *
from .project_view import *

urlpatterns = [
    path("departments/", DepartmentView.as_view(), name="departments"),
    path("mentors/", MentorView.as_view(), name="mentor-list"),
    path("projects/", ProjectView.as_view(), name="projects"),
    path(
        "project-components/", ProjectComponentView.as_view(), name="project-components"
    ),
    path("project-images/", ProjectImageView.as_view(), name="project-images"),
    path("project-videos/", ProjectVideoView.as_view(), name="project-videos"),
    path("project-orders/", ProjectOrderView.as_view(), name="project-orders"),
    path(
        "intern-program/", InternshipProgramView.as_view(), name="internship-programs"
    ),
    path(
        "intern-reg/",
        InternshipRegistrationView.as_view(),
        name="internship-registrations",
    ),
    path(
        "internship-attendance/",
        InternshipAttendanceView.as_view(),
        name="internship-attendance",
    ),
    path(
        "internship-certificates/",
        InternshipCertificateView.as_view(),
        name="internship-certificates",
    ),
    path(
        "verify-certificate/<uuid:token>/",
        VerifyInternshipCertificateView.as_view(),
        name="verify-internship-certificate",
    ),
     path(
        "internship-reports/",
        InternshipDailyReportView.as_view(),
        name="internship-daily-reports",
    ),
    path(
        "internship-reports/export-pdf/",
        InternshipDailyReportExportPDFView.as_view(),
        name="internship-daily-reports-pdf",
    ),
     path(
        "internship-types/",
        InternshipTypeView.as_view(),
        name="internship-types",
    ),
]
