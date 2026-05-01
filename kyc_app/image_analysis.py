import cv2
import numpy as np
from PIL import Image, ImageChops, ExifTags
import os


# =========================
# 1. METADATA CHECK
# =========================
def check_metadata(path):
    reasons = []
    has_exif = False
    edited = False

    try:
        img = Image.open(path)
        exif = img.getexif()

        if exif and len(exif) > 0:
            has_exif = True

            found = {}
            for tag, value in exif.items():
                tag_name = ExifTags.TAGS.get(tag, tag)
                found[tag_name] = str(value)

            software = found.get("Software", "").lower()

            if "photoshop" in software:
                edited = True
                reasons.append("Software: Photoshop detected")

            elif "gimp" in software:
                edited = True
                reasons.append("Software: GIMP detected")

        else:
            reasons.append("No EXIF metadata detected")

    except Exception as e:
        reasons.append(f"EXIF error: {str(e)}")

    return {
        "has_exif": has_exif,
        "edited": edited,
        "reasons": reasons
    }


# =========================
# 2. ELA ANALYSIS
# =========================
def ela_analysis(path):
    anomaly = False
    reasons = []

    try:
        original = Image.open(path).convert("RGB")
        temp_path = "temp_ela.jpg"

        original.save(temp_path, "JPEG", quality=90)

        compressed = Image.open(temp_path)
        diff = ImageChops.difference(original, compressed)

        extrema = diff.getextrema()
        max_diff = max([ex[1] for ex in extrema])

        if max_diff > 50:
            anomaly = True
            reasons.append("ELA anomaly detected")

        os.remove(temp_path)

    except Exception as e:
        reasons.append(f"ELA error: {str(e)}")

    return {
        "ela_anomaly": anomaly,
        "reasons": reasons
    }


# =========================
# 3. EDGE ANALYSIS
# =========================
def edge_analysis(path):
    anomaly = False
    reasons = []

    try:
        img = cv2.imread(path)

        if img is None:
            return {"edge_anomaly": False, "reasons": ["Image read failed"]}

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 100, 200)

        edge_density = np.sum(edges) / edges.size

        if edge_density > 0.2:
            anomaly = True
            reasons.append("Edge irregularity detected")

    except Exception as e:
        reasons.append(f"Edge analysis error: {str(e)}")

    return {
        "edge_anomaly": anomaly,
        "reasons": reasons
    }


# =========================
# 4. NOISE ANALYSIS
# =========================
def noise_analysis(path):
    anomaly = False
    reasons = []

    try:
        img = cv2.imread(path)

        if img is None:
            return {"noise_anomaly": False, "reasons": ["Image read failed"]}

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        variance = np.var(gray)

        if variance < 300:
            anomaly = True
            reasons.append("Low noise detected (possible smoothing)")

    except Exception as e:
        reasons.append(f"Noise analysis error: {str(e)}")

    return {
        "noise_anomaly": anomaly,
        "reasons": reasons
    }


# =========================
# 5. CLONE DETECTION
# =========================
def clone_detection(path):
    anomaly = False
    reasons = []

    try:
        img = cv2.imread(path, 0)

        if img is None:
            return {"clone_anomaly": False, "reasons": ["Image read failed"]}

        h, w = img.shape
        patch = img[h//4:h//2, w//4:w//2]

        result = cv2.matchTemplate(img, patch, cv2.TM_CCOEFF_NORMED)
        loc = np.where(result >= 0.9)

        if len(loc[0]) > 5:
            anomaly = True
            reasons.append("Clone pattern detected")

    except Exception as e:
        reasons.append(f"Clone detection error: {str(e)}")

    return {
        "clone_anomaly": anomaly,
        "reasons": reasons
    }


# =========================
# FINAL SIGNAL AGGREGATOR (NO DECISIONS)
# =========================
def analyze_image(path):

    metadata = check_metadata(path)
    ela = ela_analysis(path)
    edge = edge_analysis(path)
    noise = noise_analysis(path)
    clone = clone_detection(path)

    all_reasons = (
        metadata["reasons"]
        + ela["reasons"]
        + edge["reasons"]
        + noise["reasons"]
        + clone["reasons"]
    )

    return {
        # identity signals
        "has_exif": metadata["has_exif"],
        "edited": metadata["edited"],

        # anomaly signals
        "ela_anomaly": ela["ela_anomaly"],
        "edge_anomaly": edge["edge_anomaly"],
        "noise_anomaly": noise["noise_anomaly"],
        "clone_anomaly": clone["clone_anomaly"],

        # raw explanations only
        "reasons": all_reasons
    }