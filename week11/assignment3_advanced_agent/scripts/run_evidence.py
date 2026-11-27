#!/usr/bin/env python3
"""Phase 2 evidence collection (real executions only).

Produces under evidence/:
  function_registry_list.json   11-function registry snapshot (verified states)
  skill_registry_list.json      skill registry metadata
  skill1_outputs/*.json         quality reports for real/blur/lowlight/noisy
  skill2_outputs/*.{jpg,json}   resize/crop/rotate/perspective/align results
  stt_tts_evidence.json         real STT transcription + TTS artifact
  run_evidence.log              stdout log of this script
"""

import datetime
import json
import subprocess
import sys
from pathlib import Path

A3 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(A3))
sys.path.insert(0, str(A3.parent / "assignment2_multimodal_agent"))

from erixnet_a3.function_registry import FunctionRegistry  # noqa: E402
from erixnet_a3.skill_registry import SkillRegistry  # noqa: E402

EV = A3 / "evidence"
IN = A3 / "workspace/input"
log_lines = []


def log(msg):
    log_lines.append("%s %s" % (datetime.datetime.now().isoformat(), msg))
    print(msg)


def main():
    EV.mkdir(exist_ok=True)
    freg = FunctionRegistry()

    # ------------------------------------------- real execution of 11 functions
    # (verified is only ever set from real execution evidence)
    log("== executing 8 vision functions on the real photo pair ==")
    outroot = A3 / "workspace/output/evidence_run"
    outroot.mkdir(parents=True, exist_ok=True)

    acq = freg.call("acquire_photo_pair",
                    {"sources": [str(IN / "real_left.jpg"),
                                 str(IN / "real_right.jpg")],
                     "output_dir": str(outroot / "acquired")})
    assert acq["status"] == "ok", acq
    left, right = [r["file_path"] for r in acq["result"]["images"]]
    freg.mark_verified("acquire_photo_pair",
                       {"args_summary": "2 local real images (4000x2248)",
                        "observed": "status=ok, 2 images decoded, "
                                    "bytes=%s/%s" % (
                                        acq["result"]["images"][0]["file_size_bytes"],
                                        acq["result"]["images"][1]["file_size_bytes"])})

    ins = freg.call("inspect_image", {"image": left})
    assert ins["status"] == "ok", ins
    freg.mark_verified("inspect_image",
                       {"args_summary": "acquired left image",
                        "observed": json.dumps(ins["result"]["summary"],
                                               ensure_ascii=False)})

    kp1 = freg.call("detect_keypoints", {"image": left})
    kp2 = freg.call("detect_keypoints", {"image": right})
    assert kp1["status"] == "ok" and kp2["status"] == "ok"
    freg.mark_verified("detect_keypoints",
                       {"args_summary": "2 acquired images",
                        "observed": "keypoint_count: %s / %s" % (
                            kp1["result"]["keypoint_count"],
                            kp2["result"]["keypoint_count"])})

    mat = freg.call("match_features",
                    {"descriptors1": kp1["result"]["descriptors"],
                     "descriptors2": kp2["result"]["descriptors"]})
    assert mat["status"] == "ok"
    freg.mark_verified("match_features",
                       {"args_summary": "descriptor pairs",
                        "observed": "good_match_count=%s" %
                        mat["result"]["good_match_count"]})

    hom = freg.call("estimate_homography",
                    {"keypoints1": kp1["result"]["keypoints"],
                     "keypoints2": kp2["result"]["keypoints"],
                     "good_matches": mat["result"]["good_matches"]})
    assert hom["status"] == "ok", hom
    freg.mark_verified("estimate_homography",
                       {"args_summary": "keypoints+good_matches",
                        "observed": "inlier_count=%s ratio=%s" % (
                            hom["result"]["inlier_count"],
                            hom["result"]["inlier_ratio"])})

    st = freg.call("stitch_images",
                   {"image1": left, "image2": right,
                    "homography": hom["result"]["homography_matrix"]})
    assert st["status"] == "ok", st
    freg.mark_verified("stitch_images",
                       {"args_summary": "2 images + homography",
                        "observed": "overlap_pixels=%s" %
                        st["result"].get("overlap_pixels")})

    ev = freg.call("evaluate_stitch",
                   {"stitch_result": st["result"],
                    "homography_result": hom["result"],
                    "matching_result": mat["result"]})
    assert ev["status"] == "ok" and ev["result"]["quality_pass"] is True
    freg.mark_verified("evaluate_stitch",
                       {"args_summary": "F6+F5+F4 results",
                        "observed": "quality_pass=True, metrics=%s" %
                        json.dumps(ev["result"].get("metrics", {}),
                                   ensure_ascii=False)[:400]})

    sv = freg.call("save_artifacts",
                   {"panorama": st["result"],
                    "image1": left, "image2": right,
                    "output_dir": str(outroot / "artifacts"),
                    "prefix": "a3_phase2"})
    assert sv["status"] == "ok", sv
    freg.mark_verified("save_artifacts",
                       {"args_summary": "panorama + evaluation to workspace",
                        "observed": "saved_files=%s" %
                        sv["result"].get("saved_files")})
    log("vision pipeline ok: match=%s inliers=%s quality_pass=%s" % (
        mat["result"]["good_match_count"], hom["result"]["inlier_count"],
        ev["result"]["quality_pass"]))

    # ---------------------------------------------------------- registries list
    snap = freg.snapshot()
    (EV / "function_registry_list.json").write_text(
        json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    log("function registry: %d functions (importable=%d, verified=%d)" % (
        len(snap), sum(e["importable"] for e in snap),
        sum(e["verified"] for e in snap)))

    sreg = SkillRegistry()
    (EV / "skill_registry_list.json").write_text(
        json.dumps(sreg.list_metadata(), ensure_ascii=False, indent=2),
        encoding="utf-8")
    log("skill registry: %d skills (%s)" % (sreg.count(), ", ".join(sreg.names())))

    # ------------------------------------------------------- skill 1 real runs
    s1 = EV / "skill1_outputs"
    s1.mkdir(exist_ok=True)
    q = A3 / "skills/image_quality_analysis/scripts/quality_analysis.py"
    for name in ("real_left", "blur_real", "lowlight_real", "noisy_real"):
        src = IN / (name + ".jpg")
        out = s1 / (name + "_report.json")
        if out.exists():
            out.unlink()
        p = subprocess.run(
            [sys.executable, str(q), "--input", str(src),
             "--output-json", str(out)],
            capture_output=True, text=True, timeout=120)
        rep = json.loads(p.stdout)
        log("skill1 %s: status=%s pass=%s issues=%s (exit=%d)" % (
            name, rep["status"],
            rep.get("verdict", {}).get("pass"),
            rep.get("verdict", {}).get("issues"), p.returncode))

    # ------------------------------------------------------- skill 2 real runs
    s2 = EV / "skill2_outputs"
    s2.mkdir(exist_ok=True)
    g = A3 / "skills/image_geometry_transform/scripts/geometry_transform.py"

    def g2(op_args, out_img):
        p = subprocess.run(
            [sys.executable, str(g), *op_args, "--output", str(out_img)],
            capture_output=True, text=True, timeout=300)
        res = json.loads(p.stdout)
        log("skill2 %s: status=%s after=%s (exit=%d)" % (
            op_args[3], res["status"], res.get("after"), p.returncode))
        return res

    base = ["--input", str(IN / "real_left.jpg"), "--op"]
    g2(base + ["resize", "--width", "1024"], s2 / "resize_1024.jpg")
    g2(["--input", str(IN / "real_left.jpg"), "--op", "crop",
        "--box", "0,0,1500,1000"], s2 / "crop_1500x1000.jpg")
    g2(["--input", str(IN / "real_left.jpg"), "--op", "rotate",
        "--angle", "90"], s2 / "rotate_90.jpg")
    g2(["--input", str(IN / "real_left.jpg"), "--op", "perspective",
        "--matrix", "1,0.1,0,0,1,0,0,0,1"], s2 / "perspective_shear.jpg")
    g2(["--input", str(IN / "align_input.jpg"), "--op", "align",
        "--ref", str(IN / "align_ref.jpg")], s2 / "aligned.jpg")

    # copy the processed outputs' JSON (script already printed; persist here)
    # ------------------------------------------------- STT / TTS real evidence
    wav = (A3.parent / "assignment2_multimodal_agent/phase7_6_supplement/"
           "voice_samples/human/converted/human_zh_natural_16k.wav")
    res = freg.call("stt_transcribe", {"audio_path": str(wav), "language": "zh"})
    assert res["status"] == "ok" and res["result"]["success"] is True
    freg.mark_verified("stt_transcribe",
                       {"args_summary": "A2 human_zh_natural 16k wav",
                        "observed": "backend=%s text=%r duration_s=%s" % (
                            res["result"]["backend"], res["result"]["text"],
                            res["duration_s"])})
    log("stt ok: %r (%.2fs)" % (res["result"]["text"], res["duration_s"]))

    tts_out = EV / "tts_phase2_evidence.wav"
    res2 = freg.call("tts_synthesize", {"text": "照片拼接已經完成。",
                                        "output_path": str(tts_out)})
    assert res2["status"] == "ok", res2
    freg.mark_verified("tts_synthesize",
                       {"args_summary": "zh sentence, espeak backend",
                        "observed": "audio_path=%s sr=%s" % (
                            res2["result"]["audio_path"],
                            res2["result"]["sample_rate"])})
    log("tts ok: %s" % res2["result"]["audio_path"])

    # audio_record: real 1s recording (consent verified; this machine HAS an
    # input device). If hardware were absent, status would be
    # HARDWARE_UNAVAILABLE — asserted in the pytest suite instead.
    res3 = freg.call("audio_record",
                     {"consent": True, "consent_source": "test_consent",
                      "duration": 1})
    log("record: status=%s duration=%s sr=%s" % (
        res3["status"], res3["result"].get("duration"),
        res3["result"].get("sample_rate")))
    if res3["status"] == "ok":
        freg.mark_verified("audio_record",
                           {"args_summary": "consent=test_consent, 1s",
                            "observed": ("REAL 1s recording on this machine "
                                         "(ALC897, sr=%s, shape=%s). "
                                         "Machine-dependent: a host without "
                                         "input hardware would report "
                                         "HARDWARE_UNAVAILABLE instead."
                                         % (res3["result"].get("sample_rate"),
                                            res3["result"].get("samples", {}).get("shape")))})
    (EV / "function_registry_list.json").write_text(
        json.dumps(freg.snapshot(), ensure_ascii=False, indent=2),
        encoding="utf-8")  # refresh with audio verification states

    (EV / "stt_tts_evidence.json").write_text(json.dumps({
        "stt": {
            "audio": str(wav),
            "status": res["status"],
            "result": {k: v for k, v in res["result"].items()
                       if k != "status"},
            "duration_s": res["duration_s"],
        },
        "tts": {
            "text": "照片拼接已經完成。",
            "status": res2["status"],
            "result": res2["result"],
        },
        "record": {
            "consent_source": "test_consent",
            "status": res3["status"],
            "result": {k: v for k, v in res3["result"].items()
                       if k not in ("status", "samples")},
            "samples_shape": res3["result"].get("samples", {}).get("shape"),
            "note": ("This machine has a real input device (ALC897, "
                     "44.1kHz). The HARDWARE_UNAVAILABLE branch is covered "
                     "by test_record_consent_with_injected_failure."),
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    (EV / "run_evidence.log").write_text("\n".join(log_lines) + "\n",
                                         encoding="utf-8")
    log("evidence collection complete")


if __name__ == "__main__":
    main()
