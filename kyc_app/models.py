from django.db import models
import uuid
import os
from django.core.files.storage import FileSystemStorage
from django.utils import timezone
from zoneinfo import ZoneInfo


# =========================
# STORAGE (SAFE OVERWRITE)
# =========================
class OverwriteStorage(FileSystemStorage):
    def get_available_name(self, name, max_length=None):
        full_path = os.path.join(self.location, name)

        if os.path.exists(full_path):
            try:
                os.remove(full_path)
            except Exception:
                pass

        return name


# =========================
# UPLOAD PATH
# =========================
def upload_path(instance, filename):
    filename = os.path.basename(filename)
    unique_name = f"{uuid.uuid4().hex}_{filename}"
    return f"kyc_photos/{unique_name}"


# =========================
# ONBOARDING MODEL
# =========================
class FOLocation(models.Model):

    onboarding_id = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        null=False,
        blank=False
    )

    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy = models.FloatField(null=True, blank=True)

    device_id = models.CharField(max_length=64, db_index=True)
    device_name = models.TextField(null=True, blank=True)

    timezone = models.CharField(max_length=100, null=True, blank=True)
    language = models.CharField(max_length=20, null=True, blank=True)
    screen = models.CharField(max_length=20, null=True, blank=True)

    device_metadata = models.JSONField(null=True, blank=True)

    photo = models.ImageField(
        upload_to=upload_path,
        storage=OverwriteStorage(),
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def save(self, *args, **kwargs):
        if not self.onboarding_id:
            self.onboarding_id = uuid.uuid4().hex[:12].upper()
        super().save(*args, **kwargs)

    @property
    def created_at_ke(self):
        if not self.created_at:
            return None
        return timezone.localtime(self.created_at, ZoneInfo("Africa/Nairobi"))

    def __str__(self):
        return self.onboarding_id


# =========================
# PHOTO ANALYSIS MODEL (UPDATED)
# =========================
class PhotoAnalysis(models.Model):

    RISK_LEVELS = [
        ("LOW", "LOW RISK"),
        ("MEDIUM", "MEDIUM RISK"),
        ("HIGH", "HIGH RISK"),
    ]

    DECISIONS = [
        ("PENDING", "PENDING"),
        ("APPROVED", "APPROVED"),
        ("REJECTED", "REJECTED"),
    ]

    onboarding = models.ForeignKey(
        FOLocation,
        on_delete=models.CASCADE,
        related_name="analyses"
    )

    original_filename = models.CharField(max_length=255)
    stored_filename = models.CharField(max_length=255, null=True, blank=True)

    file_size = models.BigIntegerField(null=True, blank=True)
    mime_type = models.CharField(max_length=50, null=True, blank=True)

    # =========================
    # HASH (YOUR FINGERPRINT)
    # =========================
    file_hash = models.CharField(
        max_length=64,
        db_index=True,
        null=True,
        blank=True
    )

    # =========================
    # 🔥 NEW: DUPLICATE LINKING
    # =========================
    is_duplicate = models.BooleanField(default=False)

    duplicate_of = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="duplicate_images"
    )

    exif_data = models.JSONField(null=True, blank=True)

    device_make = models.CharField(max_length=100, null=True, blank=True)
    device_model = models.CharField(max_length=100, null=True, blank=True)

    capture_time = models.DateTimeField(null=True, blank=True)
    capture_time_raw = models.CharField(max_length=100, null=True, blank=True)

    iso = models.CharField(max_length=20, null=True, blank=True)
    fnumber = models.CharField(max_length=20, null=True, blank=True)

    client_metadata = models.JSONField(null=True, blank=True)

    score = models.IntegerField(default=0)

    risk_level = models.CharField(
        max_length=20,
        choices=RISK_LEVELS,
        default="LOW",
        db_index=True
    )

    decision = models.CharField(
        max_length=20,
        choices=DECISIONS,
        default="PENDING",
        db_index=True
    )

    origin = models.CharField(max_length=255, null=True, blank=True)
    confidence = models.FloatField(default=0.0)

    notes = models.TextField(null=True, blank=True)

    time_diff_minutes = models.FloatField(null=True, blank=True)
    time_rule_passed = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.onboarding.onboarding_id} | {self.original_filename}"


# =========================
# SYSTEM LOGS
# =========================
class SystemLog(models.Model):

    onboarding = models.ForeignKey(
        FOLocation,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="logs"
    )

    analysis = models.ForeignKey(
        PhotoAnalysis,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="logs"
    )

    event_type = models.CharField(max_length=50, db_index=True)
    message = models.TextField()

    raw_data = models.JSONField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.event_type} | {self.created_at}"