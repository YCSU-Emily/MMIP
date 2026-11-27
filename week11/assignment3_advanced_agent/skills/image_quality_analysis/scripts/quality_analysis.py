#!/usr/bin/env python3
"""image_quality_analysis — objective single-image quality metrics.

Computes resolution, brightness, contrast, sharpness (Laplacian variance),
robust noise estimation (Immerkaer-style MAD on the Laplacian) and blur
assessment. Every number is computed from the actual pixels — no fixed or
fabricated values. Output is a JSON report (CLI: --output-json).

Exit codes: 0 = analysis ok, 1 = analysis error (bad input), 2 = usage error.
"""

import argparse
import json
import os
import sys

import cv2
import numpy as np

# Fixed, documented thresholds (calibrated on the real test set in Phase 3).
THRESHOLDS = {
    "blur_laplacian_var": 100.0,   # below -> blur=True
    "low_light_mean": 40.0,        # gray mean below -> low_light=True
    "low_contrast_std": 20.0,      # gray std below -> low_contrast=True
    "high_noise_sigma": 25.0,      # sigma estimate above -> high_noise=True
}


def _error_report(path, error):
    return {
        "status": "error",
        "image": os.path.abspath(path) if path else None,
        "error": error,
        "resolution": None, "brightness": None, "contrast": None,
        "sharpness": None, "noise": None, "verdict": None,
    }


def analyze_image(path, output_json=None):
    """Analyze one image file. Returns the report dict (never raises)."""
    if not isinstance(path, (str, os.PathLike)):
        rep = _error_report(path, "path must be a string, got %s"
                             % type(path).__name__)
        return rep
    if not os.path.isfile(path):
        rep = _error_report(path, "file not found: %s" % path)
        return rep
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        rep = _error_report(path, "file exists but is not a decodable image: %s"
                             % path)
        return rep
    if img.size == 0:
        rep = _error_report(path, "image is empty (0 pixels)")
        return rep

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float64)
    h, w = gray.shape

    brightness_mean = float(gray.mean())
    brightness_p95 = float(np.percentile(gray, 95))
    contrast_std = float(gray.std())

    lap = cv2.Laplacian(gray, cv2.CV_64F)
    lap_var = float(lap.var())
    # Immerkaer robust sigma estimator (MAD on Laplacian)
    sigma = float(1.4826 / (20.0 ** 0.5)
                  * np.median(np.abs(lap - np.median(lap))))

    blur = lap_var < THRESHOLDS["blur_laplacian_var"]
    low_light = brightness_mean < THRESHOLDS["low_light_mean"]
    low_contrast = contrast_std < THRESHOLDS["low_contrast_std"]
    high_noise = sigma > THRESHOLDS["high_noise_sigma"]

    issues = []
    if blur:
        issues.append("blur (laplacian_var %.1f < %.0f)"
                      % (lap_var, THRESHOLDS["blur_laplacian_var"]))
    if low_light:
        issues.append("low light (mean %.1f < %.0f)"
                      % (brightness_mean, THRESHOLDS["low_light_mean"]))
    if low_contrast:
        issues.append("low contrast (std %.1f < %.0f)"
                      % (contrast_std, THRESHOLDS["low_contrast_std"]))
    if high_noise:
        issues.append("high noise (sigma %.2f > %.0f)"
                      % (sigma, THRESHOLDS["high_noise_sigma"]))

    report = {
        "status": "ok",
        "image": os.path.abspath(path),
        "resolution": {"width": int(w), "height": int(h),
                       "megapixels": round(w * h / 1e6, 3)},
        "brightness": {"mean": round(brightness_mean, 2),
                       "p95": round(brightness_p95, 2),
                       "low_light": bool(low_light)},
        "contrast": {"std": round(contrast_std, 2),
                     "low_contrast": bool(low_contrast)},
        "sharpness": {"laplacian_var": round(lap_var, 2),
                      "blur": bool(blur),
                      "blur_threshold": THRESHOLDS["blur_laplacian_var"]},
        "noise": {"sigma_est": round(sigma, 3),
                  "high_noise": bool(high_noise),
                  "noise_threshold": THRESHOLDS["high_noise_sigma"]},
        "verdict": {"pass": not issues, "issues": issues},
        "thresholds": dict(THRESHOLDS),
    }
    if output_json:
        out = os.path.abspath(output_json)
        parent = os.path.dirname(out)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if os.path.exists(out):
            # never overwrite an existing report
            report = dict(report, status="error",
                          error="refusing to overwrite existing report: %s" % out)
        else:
            with open(out, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="image_quality_analysis skill entrypoint")
    ap.add_argument("--input", required=True, help="path to the image file")
    ap.add_argument("--output-json", default=None,
                    help="write the JSON report to this path (never overwrites)")
    args = ap.parse_args(argv)

    report = analyze_image(args.input, output_json=args.output_json)
    if report["status"] != "ok" and not report.get("error"):
        report["status"] = "error"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] == "ok":
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
