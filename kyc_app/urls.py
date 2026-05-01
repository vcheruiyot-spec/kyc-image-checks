from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("capture/", views.capture, name="capture"),

    # 📍 onboarding save
    path("save-location/", views.save_location, name="save_location"),

    # 📷 photo upload
    path("upload-photo/", views.upload_photo, name="upload_photo"),

    # 📊 results dashboard (NEW)
    path("results/", views.results_page, name="results_page"),

    # 🔥 fetch device + metadata
    path("location/<str:onboarding_id>/", views.get_location, name="get_location"),
]