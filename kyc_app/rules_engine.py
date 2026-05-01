from datetime import datetime
from zoneinfo import ZoneInfo


# =========================
# PARSE EXIF TIME
# =========================
def parse_capture_time(value):
    if not value:
        return None

    formats = [
        "%Y:%m:%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value, fmt)
        except Exception:
            continue

    return None


# =========================
# RULE ENGINE (FINAL VERSION WITH FINGERPRINT)
# =========================
def evaluate_rules(exif_data, onboarding_obj, image_signals=None, file_hash=None):

    if image_signals is None:
        image_signals = {}

    reasons = []
    score = 0

    device_make = exif_data.get("device_make")
    device_model = exif_data.get("device_model")
    capture_time_raw = exif_data.get("capture_time")

    capture_dt = parse_capture_time(capture_time_raw)

    time_diff_minutes = None
    onboarding_time = None

    # =========================
    # RULE 0: IMAGE FINGERPRINT (DUPLICATE CHECK)
    # =========================
    duplicate_detected = False
    duplicate_owner = None

    if file_hash:
        try:
            from .models import PhotoAnalysis

            existing = PhotoAnalysis.objects.filter(file_hash=file_hash).first()

            if existing:
                duplicate_detected = True
                duplicate_owner = existing
                reasons.append(
                    f"Duplicate image detected (matches analysis ID {existing.id})"
                )
        except Exception:
            # Fail-safe: never break pipeline due to DB lookup
            pass

    # =========================
    # RULE 1: DEVICE CHECK (HARD RULE)
    # =========================
    if not device_make or not device_model:
        return {
            "score": 0,
            "status": "REJECT",
            "confidence": 0.0,
            "origin": "MISSING_DEVICE",
            "reasons": ["Device missing"],

            "duplicate_detected": duplicate_detected,
            "duplicate_of": duplicate_owner.id if duplicate_owner else None,

            "time_diff_minutes": None,
            "time_rule_passed": False
        }

    reasons.append(f"Device OK: {device_make} {device_model}")

    # =========================
    # RULE 2: MISSING CAPTURE TIME
    # =========================
    if not capture_dt:
        return {
            "score": 50,
            "status": "REVIEW",
            "confidence": 0.5,
            "origin": "DEVICE_ONLY_NO_TIME",
            "reasons": reasons,

            "duplicate_detected": duplicate_detected,
            "duplicate_of": duplicate_owner.id if duplicate_owner else None,

            "time_diff_minutes": None,
            "time_rule_passed": False
        }

    # =========================
    # RULE 3: TIME COMPARISON
    # =========================
    try:
        onboarding_time = onboarding_obj.created_at

        capture_utc = capture_dt.replace(
            tzinfo=ZoneInfo("Africa/Nairobi")
        ).astimezone(ZoneInfo("UTC"))

        onboarding_utc = onboarding_time.astimezone(ZoneInfo("UTC"))

        diff_seconds = abs((onboarding_utc - capture_utc).total_seconds())
        time_diff_minutes = diff_seconds / 60

        if time_diff_minutes <= 10:
            score = 90
            status = "APPROVED"
            origin = "TRUSTED_IMAGE"
            reasons.append(f"Fresh image ({time_diff_minutes:.1f} min)")
            time_passed = True
        else:
            score = 10
            status = "REJECT"
            origin = "OUTDATED_IMAGE"
            reasons.append(f"Old image ({time_diff_minutes:.1f} min)")
            time_passed = False

    except Exception as e:
        return {
            "score": 50,
            "status": "REVIEW",
            "confidence": 0.5,
            "origin": "TIME_ERROR",
            "reasons": reasons + [str(e)],

            "duplicate_detected": duplicate_detected,
            "duplicate_of": duplicate_owner.id if duplicate_owner else None,

            "time_diff_minutes": None,
            "time_rule_passed": False
        }

    # =========================
    # RULE 4: IMAGE FORENSIC SIGNALS (LOG ONLY)
    # =========================
    if image_signals.get("edited"):
        reasons.append("Edited image detected")

    if image_signals.get("ela_anomaly"):
        reasons.append("ELA anomaly detected")

    if image_signals.get("clone_anomaly"):
        reasons.append("Clone pattern detected")

    if image_signals.get("edge_anomaly"):
        reasons.append("Edge anomaly detected")

    if image_signals.get("noise_anomaly"):
        reasons.append("Noise anomaly detected")

    # =========================
    # SCORE ADJUSTMENT (DUPLICATE PENALTY)
    # =========================
    if duplicate_detected:
        score = max(0, score - 15)
        reasons.append("Score reduced due to duplicate fingerprint match")

    # =========================
    # FINAL OUTPUT
    # =========================
    confidence = round(score / 100, 2)

    return {
        "score": score,
        "status": status,
        "confidence": confidence,
        "origin": origin,
        "reasons": reasons,

        "duplicate_detected": duplicate_detected,
        "duplicate_of": duplicate_owner.id if duplicate_owner else None,

        "capture_time_raw": capture_time_raw,
        "parsed_capture_time": str(capture_dt) if capture_dt else None,

        "onboarding_time": str(onboarding_time) if onboarding_time else None,
        "time_diff_minutes": time_diff_minutes,
        "time_rule_passed": time_passed
    }