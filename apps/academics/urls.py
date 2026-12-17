from django.urls import path
from .views import *
urlpatterns = [
    path('colleges/',CollegeView.as_view(),name="college"),
    path('mous/',CollegeMoUView.as_view(),name="college-mous"),
]
