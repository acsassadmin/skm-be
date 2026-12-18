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
]
