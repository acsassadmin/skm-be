from django.urls import path

from .views import *

urlpatterns = [
    path("colleges/", CollegeView.as_view(), name="college"),
    path("mous/", CollegeMoUView.as_view(), name="college-mous"),
    # FDP and guest lecture
    path("events/", AcademicEventView.as_view(), name="academic-events"),

    path(
        "event-registrations/",
        AcademicEventRegistrationView.as_view(),
        name="academic-event-registrations",
    ),
    path(
        "campus-requests/",
        CampusEventRequestView.as_view(),
        name="campus-event-requests",
    ),
    path(
        "govt-programmes/",
        GovtTrainingProgrammeView.as_view(),
        name="govt-training-programmes",
    ),
    path('journal-publications/', JournalPublicationAPIView.as_view(), name='journal-publications'),
    path('journal-publications/approve/', JournalPublicationApprovalAPIView.as_view(), name='journal-publication-approve'),
    path('journal-publications/restrict-user/', UserPublicationRestrictionAPIView.as_view(), name='journal-publication-restrict-user'),
    
    # Tender view
    path("tenders/", TenderListCreateAPIView.as_view(), name="tender-list-create"),
    path("tenders/<int:pk>/", TenderDetailAPIView.as_view(), name="tender-detail"),
    path(
        "event-certificates/",
        AcademicEventCertificateView.as_view(),
        name="academic-event-certificates",
    ),
    path(
        "verify-event-certificate/<uuid:token>/",
        VerifyAcademicEventCertificateView.as_view(),
        name="verify-academic-event-certificate",
    ),
    path(
        "event-certificates/bulk-issue/",
        BulkIssueAcademicEventCertificateView.as_view(),
        name="academic-event-certificates-bulk-issue",
    ),

]
