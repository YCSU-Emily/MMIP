"""Tests for the 11-Function registry: registration, real execution, consent."""

import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from tests.conftest import A2_ROOT, A3_ROOT, WORKSPACE
from erixnet_a3.function_registry import FunctionRegistry

EXPECTED = {
    "acquire_photo_pair": "assignment2_multimodal_agent/src/tools/acquisition.py:124",
    "inspect_image": "assignment2_multimodal_agent/src/tools/inspection.py:55",
    "detect_keypoints": "assignment2_multimodal_agent/src/tools/features.py:67",
    "match_features": "assignment2_multimodal_agent/src/tools/matching.py:49",
    "estimate_homography": "assignment2_multimodal_agent/src/tools/homography.py:51",
    "stitch_images": "assignment2_multimodal_agent/src/tools/stitching.py:69",
    "evaluate_stitch": "assignment2_multimodal_agent/src/tools/evaluation.py:65",
    "save_artifacts": "assignment2_multimodal_agent/src/tools/artifacts.py:140",
    "stt_transcribe": "assignment2_multimodal_agent/src/audio/stt/stt_engine.py:80",
    "tts_synthesize": "assignment2_multimodal_agent/src/audio/tts/tts_engine.py:97",
    "audio_record": "assignment2_multimodal_agent/src/audio/audio_io.py:107",
}

A2_HUMAN_WAV = (A2_ROOT / "phase7_6_supplement/voice_samples/human/converted"
                / "human_zh_natural_16k.wav")


@pytest.fixture(scope="module")
def reg() -> FunctionRegistry:
    return FunctionRegistry()


# ------------------------------------------------------------ registration
def test_11_functions_registered(reg):
    assert reg.count() == 11
    assert set(reg.list_ids()) == set(EXPECTED)


def test_unique_ids(reg):
    assert len(set(reg.list_ids())) == 11


def test_sources_match_phase1_document(reg):
    for fid, src in EXPECTED.items():
        assert reg.get(fid).source == src, fid


def test_all_importable(reg):
    for fid in reg.list_ids():
        assert reg.get(fid).importable, "%s not importable" % fid


def test_verified_initially_false(reg):
    """Import success must NOT count as execution."""
    fresh = FunctionRegistry()
    for fid in fresh.list_ids():
        assert fresh.get(fid).verified is False, fid


def test_snapshot_json_serializable(reg):
    s = json.dumps(reg.snapshot(), ensure_ascii=False)
    assert s


# -------------------------------------------------------- real execution:
# the 8 vision functions are executed end-to-end on the real photo pair
# (real outputs, recorded as evidence — never fabricated).
def test_vision_pipeline_real_execution(reg, input_img, input_img_right,
                                        out_dir):
    acq = reg.call("acquire_photo_pair",
                   {"sources": [str(input_img), str(input_img_right)],
                    "output_dir": str(out_dir / "acquired")})
    assert acq["status"] == "ok", acq.get("error")
    left, right = [r["file_path"] for r in acq["result"]["images"]]

    ins = reg.call("inspect_image", {"image": left})
    assert ins["status"] == "ok"
    assert ins["result"]["summary"]["width"] > 0

    kp1 = reg.call("detect_keypoints", {"image": left})
    kp2 = reg.call("detect_keypoints", {"image": right})
    assert kp1["status"] == "ok" and kp2["status"] == "ok"
    assert kp1["result"]["keypoint_count"] > 0
    assert kp2["result"]["keypoint_count"] > 0

    mat = reg.call("match_features",
                   {"descriptors1": kp1["result"]["descriptors"],
                    "descriptors2": kp2["result"]["descriptors"]})
    assert mat["status"] == "ok"
    assert mat["result"]["good_match_count"] > 0

    hom = reg.call("estimate_homography",
                   {"keypoints1": kp1["result"]["keypoints"],
                    "keypoints2": kp2["result"]["keypoints"],
                    "good_matches": mat["result"]["good_matches"]})
    assert hom["status"] == "ok", hom.get("error")
    assert hom["result"]["inlier_count"] > 0

    st = reg.call("stitch_images",
                  {"image1": left, "image2": right,
                   "homography": hom["result"]["homography_matrix"]})
    assert st["status"] == "ok", st.get("error")

    ev = reg.call("evaluate_stitch",
                  {"stitch_result": st["result"],
                   "homography_result": hom["result"],
                   "matching_result": mat["result"]})
    assert ev["status"] == "ok"
    assert ev["result"]["quality_pass"] is True

    sv = reg.call("save_artifacts",
                  {"panorama": st["result"],
                   "image1": left, "image2": right,
                   "output_dir": str(out_dir / "artifacts"),
                   "prefix": "a3_phase2"})
    assert sv["status"] == "ok", sv.get("error")

    # mark verified with real execution evidence
    for fid, evd in {
        "acquire_photo_pair": {"args_summary": "2 local real images",
                               "observed": "status=ok, 2 images decoded"},
        "inspect_image": {"args_summary": "acquired left image",
                          "observed": "summary.width>0"},
        "detect_keypoints": {"args_summary": "2 acquired images",
                             "observed": "keypoint_count: %s / %s" % (
                                 kp1["result"]["keypoint_count"],
                                 kp2["result"]["keypoint_count"])},
        "match_features": {"args_summary": "descriptor pairs",
                           "observed": "good_match_count=%s" %
                           mat["result"]["good_match_count"]},
        "estimate_homography": {"args_summary": "keypoints+matches",
                                "observed": "inlier_count=%s" %
                                hom["result"]["inlier_count"]},
        "stitch_images": {"args_summary": "2 images + H",
                          "observed": "overlap_pixels=%s" %
                          st["result"].get("overlap_pixels")},
        "evaluate_stitch": {"args_summary": "F6+F5+F4 results",
                            "observed": "quality_pass=True"},
        "save_artifacts": {"args_summary": "panorama to workspace",
                           "observed": "saved_files=%s" %
                           sv["result"].get("saved_files")},
    }.items():
        reg.mark_verified(fid, evd)

    # save the evidence JSON as a TEST-LOCAL artifact only (P1-B.1).
    # The FORMAL evidence file evidence/function_execution_evidence.json
    # is maintained exclusively by the explicit evidence generation
    # script (scripts/update_function_execution_evidence.py); pytest
    # runs must never overwrite it.
    summary = {
        "acquire": acq["result"]["images"],
        "inspect": ins["result"]["summary"],
        "keypoints": {"left": kp1["result"]["keypoint_count"],
                      "right": kp2["result"]["keypoint_count"]},
        "match_good_count": mat["result"]["good_match_count"],
        "homography_inliers": hom["result"]["inlier_count"],
        "stitch_overlap_pixels": st["result"].get("overlap_pixels"),
        "evaluate_quality_pass": ev["result"]["quality_pass"],
        "save_artifacts_saved_files": sv["result"].get("saved_files"),
        "durations_s": {"acquire": acq["duration_s"],
                        "stitch": st["duration_s"]},
    }
    (out_dir / "function_execution_evidence.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8")


def test_unknown_function_id(reg):
    with pytest.raises(KeyError):
        reg.get("no_such_function")


# ------------------------------------------------------------------- audio
def test_stt_real_execution(reg, out_dir):
    assert A2_HUMAN_WAV.is_file(), "A2 human voice sample missing"
    res = reg.call("stt_transcribe", {"audio_path": str(A2_HUMAN_WAV),
                                      "language": "zh"})
    assert res["status"] == "ok", res.get("error")
    r = res["result"]
    assert r["success"] is True
    assert r["backend"] == "whisper"
    assert len(r["text"]) >= 5
    reg.mark_verified("stt_transcribe",
                      {"args_summary": "A2 human_zh_natural 16k wav",
                       "observed": "backend=whisper, text=%r" % r["text"],
                       "duration_s": res["duration_s"]})


def test_stt_error_path(reg, tmp_path):
    res = reg.call("stt_transcribe", {"audio_path": str(tmp_path / "nope.wav")})
    assert res["status"] == "error"
    assert res["error"]


def test_tts_real_execution(reg, out_dir):
    wav = out_dir / "tts_phase2.wav"
    res = reg.call("tts_synthesize", {"text": "照片拼接已經完成。",
                                      "output_path": str(wav)})
    assert res["status"] == "ok", res.get("error")
    assert wav.is_file()
    import soundfile as sf
    data, sr = sf.read(str(wav))
    assert sr > 0 and len(data) > 1000
    reg.mark_verified("tts_synthesize",
                      {"args_summary": "zh sentence, espeak backend",
                       "observed": "wav on disk, sr=%d, %d samples"
                                    % (sr, len(data))})


# -------------------------------------------- audio_record consent guard
def test_record_refused_without_consent(reg):
    calls = []

    def spy_recorder(duration, device):
        calls.append(duration)
        raise AssertionError("recorder must NOT be touched without consent")

    res = reg.call("audio_record",
                   {"consent": False, "consent_source": "test_consent",
                    "duration": 1, "recorder": spy_recorder})
    assert res["status"] == "refused"
    assert calls == [], "recorder was touched despite missing consent"
    assert "consent" in res["error"]


def test_record_refused_with_bad_source(reg):
    calls = []

    def spy(duration, device):
        calls.append(1)

    res = reg.call("audio_record",
                   {"consent": True, "consent_source": "made_up_source",
                    "duration": 1, "recorder": spy})
    assert res["status"] == "refused"
    assert calls == []


def test_record_consent_then_real_hardware_or_unavailable(reg):
    """Consent verified. This machine HAS an input device (ALC897), so a
    real 1s recording is legitimate; a hardware-less machine would report
    HARDWARE_UNAVAILABLE. Either outcome is acceptable; success must be
    real (correct duration/sr), never faked."""
    res = reg.call("audio_record",
                   {"consent": True, "consent_source": "test_consent",
                    "duration": 1})
    assert res["status"] in ("ok", "HARDWARE_UNAVAILABLE"), res
    if res["status"] == "ok":
        r = res["result"]
        assert r["success"] is True
        assert abs(r["duration"] - 1.0) < 0.5, r
        assert r["sample_rate"] > 0
        assert r["samples"]["shape"][0] > 0


def test_record_consent_with_injected_failure(reg):
    """Consent verified + failing recorder -> hardware flag, not success."""
    def failing(duration, device):
        raise RuntimeError("PortAudio Error: No input device found")

    res = reg.call("audio_record",
                   {"consent": True, "consent_source": "test_consent",
                    "duration": 1, "recorder": failing})
    assert res["status"] in ("HARDWARE_UNAVAILABLE", "error")
    assert res["result"].get("success") is not True
