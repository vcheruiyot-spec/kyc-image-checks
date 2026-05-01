from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.db import models

from .models import FOLocation, PhotoAnalysis, SystemLog
from .rules_engine import evaluate_rules
from .image_analysis import analyze_image

import json
import hashlib
import imghdr
import logging
import traceback

from PIL import Image, ExifTags
from datetime import datetime
from django.utils import timezone
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)


# =========================
# PAGES
# =========================
def index(request):
    return render(request, "index.html")


def capture(request):
    onboarding_id = request.GET.get("id", "")
    return render(request, "capture.html", {
        "onboarding_id": onboarding_id
    })


# =========================
# RESULTS PAGE (UPDATED FOR FILTERING)
# =========================
def results_page(request):
    highlight_id = request.GET.get("highlight")

    queryset = PhotoAnalysis.objects.select_related(
        'onboarding', 'duplicate_of'
    )

    if highlight_id:
        target = get_object_or_404(PhotoAnalysis, id=highlight_id)

        # find root image
        root = target.duplicate_of if target.duplicate_of else target

        queryset = queryset.filter(
            models.Q(id=root.id) |
            models.Q(duplicate_of=root)
        )

    results = queryset.order_by('-created_at')

    return render(request, "results.html", {
        "results": results,
        "highlight_id": highlight_id
    })


# =========================
# EXIF EXTRACTION
# =========================
def extract_exif(image_path):
    try:
        image = Image.open(image_path)
        exif_raw = image.getexif()

        if not exif_raw:
            return {}

        exif = {}
        for tag, value in exif_raw.items():
            tag_name = ExifTags.TAGS.get(tag, tag)
            exif[tag_name] = str(value)

        return exif

    except Exception:
        return {}


def map_exif_fields(exif):
    return {
        "device_make": exif.get("Make"),
        "device_model": exif.get("Model"),
        "capture_time": exif.get("DateTimeOriginal") or exif.get("DateTime"),
        "iso": exif.get("ISOSpeedRatings"),
        "fnumber": exif.get("FNumber"),
    }


def parse_capture_time(value):
    try:
        if not value:
            return None

        dt = datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
        kenya_tz = ZoneInfo("Africa/Nairobi")
        return timezone.make_aware(dt, kenya_tz)

    except Exception:
        return None


# =========================
# SAVE LOCATION
# =========================
@csrf_exempt
def save_location(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)

            location = FOLocation.objects.create(
                latitude=float(data.get("latitude")),
                longitude=float(data.get("longitude")),
                accuracy=data.get("accuracy"),
                device_id=str(data.get("device_id")),
                device_name=data.get("device_name", ""),
                timezone=data.get("timezone", ""),
                language=data.get("language", ""),
                screen=data.get("screen", ""),
                device_metadata=data.get("device_metadata", {})
            )

            SystemLog.objects.create(
                onboarding=location,
                event_type="LOCATION_SAVED",
                message="Location captured",
                raw_data=data
            )

            return JsonResponse({
                "status": "OK",
                "onboarding_id": location.onboarding_id
            })

        except Exception as e:
            SystemLog.objects.create(
                event_type="ERROR",
                message=str(e),
                raw_data={"trace": traceback.format_exc()}
            )
            return JsonResponse({"error": str(e)}, status=500)

    return JsonResponse({"error": "invalid request"}, status=400)


# =========================
# GET LOCATION
# =========================
def get_location(request, onboarding_id):
    record = get_object_or_404(FOLocation, onboarding_id=onboarding_id)

    return JsonResponse({
        "onboarding_id": record.onboarding_id,
        "latitude": record.latitude,
        "longitude": record.longitude,
        "device_id": record.device_id,
        "device_name": record.device_name,
        "timezone": record.timezone,
        "language": record.language,
        "screen": record.screen,
        "device_metadata": record.device_metadata
    })


# =========================
# FILE HASH
# =========================
def get_file_hash(file_obj):
    sha256 = hashlib.sha256()

    if hasattr(file_obj, "chunks"):
        for chunk in file_obj.chunks():
            sha256.update(chunk)
    else:
        sha256.update(file_obj.read())

    return sha256.hexdigest()


def detect_mime(file_path):
    return imghdr.what(file_path)


# =========================
# PROCESS PHOTO (FINAL FIXED)
# =========================
def process_photo(record_id, file_path, client_metadata):
    try:
        record = FOLocation.objects.get(id=record_id)

        logger.info("PROCESS STARTED")

        # forensic analysis
        image_signals = analyze_image(file_path)

        # exif
        exif_data = extract_exif(file_path)
        exif_mapped = map_exif_fields(exif_data)

        raw_capture_time = exif_mapped.get("capture_time")
        parsed_capture_time = parse_capture_time(raw_capture_time)

        # file hash
        file_hash = get_file_hash(record.photo)

        # duplicate check
        existing = PhotoAnalysis.objects.filter(file_hash=file_hash).first()

        is_duplicate = False
        duplicate_of = None

        if existing:
            is_duplicate = True
            duplicate_of = existing

        # rule engine
        final_result = evaluate_rules(
            exif_mapped,
            record,
            image_signals
        )

        # save analysis
        analysis = PhotoAnalysis.objects.create(
            onboarding=record,

            original_filename=record.photo.name,
            stored_filename=record.photo.name,
            file_size=record.photo.size,
            mime_type=detect_mime(file_path),
            file_hash=file_hash,

            is_duplicate=is_duplicate,
            duplicate_of=duplicate_of,

            exif_data=exif_data,

            device_make=exif_mapped.get("device_make"),
            device_model=exif_mapped.get("device_model"),
            iso=exif_mapped.get("iso"),
            fnumber=exif_mapped.get("fnumber"),

            capture_time=parsed_capture_time,
            client_metadata=client_metadata,

            score=final_result["score"],
            risk_level="LOW" if final_result["score"] >= 80 else "HIGH",
            decision=final_result["status"],
            confidence=final_result["confidence"],
            origin=final_result["origin"],

            notes="Analysis completed",

            capture_time_raw=raw_capture_time,
            time_diff_minutes=final_result["time_diff_minutes"],
            time_rule_passed=final_result["time_rule_passed"],
        )

        SystemLog.objects.create(
            onboarding=record,
            analysis=analysis,
            event_type="PROCESS_DONE",
            message="Processing complete",
            raw_data={
                "file_hash": file_hash,
                "is_duplicate": is_duplicate,
                "duplicate_of": duplicate_of.id if duplicate_of else None,
                "score": final_result["score"]
            }
        )

        logger.info("PROCESS COMPLETED")

    except Exception as e:
        SystemLog.objects.create(
            event_type="ERROR",
            message=str(e),
            raw_data={"trace": traceback.format_exc()}
        )
        logger.error(traceback.format_exc())


# =========================
# UPLOAD PHOTO
# =========================
@csrf_exempt
def upload_photo(request):
    if request.method == "POST":
        try:
            onboarding_id = request.POST.get("onboarding_id")
            photo = request.FILES.get("photo")
            raw_metadata = request.POST.get("metadata")

            if not onboarding_id or not photo:
                return JsonResponse({"error": "missing data"}, status=400)

            client_metadata = json.loads(raw_metadata) if raw_metadata else {}

            record = get_object_or_404(FOLocation, onboarding_id=onboarding_id)

            SystemLog.objects.create(
                onboarding=record,
                event_type="UPLOAD_START",
                message="Photo upload started",
                raw_data={"filename": photo.name}
            )

            record.photo.save(photo.name, photo, save=True)

            process_photo(record.id, record.photo.path, client_metadata)

            return JsonResponse({
                "status": "OK",
                "onboarding_id": onboarding_id,
                "message": "Image uploaded and processed successfully."
            })

        except Exception as e:
            SystemLog.objects.create(
                event_type="ERROR",
                message=str(e),
                raw_data={"trace": traceback.format_exc()}
            )
            return JsonResponse({"error": str(e)}, status=500)

    return JsonResponse({"error": "invalid request"}, status=400)