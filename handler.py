import os
import sys
import glob
import shutil
import traceback
import subprocess
import urllib.parse
import requests
import runpod

UPLOAD_ENDPOINT = os.environ.get("SOT_UPLOAD_URL", "https://demo.soundsofthai.com/index.php")
MODEL_DIR = "/tmp/audio-separator-models"


def upload_stem(file_path: str, folder: str) -> str:
    filename = os.path.basename(file_path)
    with open(file_path, "rb") as f:
        res = requests.post(
            UPLOAD_ENDPOINT,
            headers={"X-API-KEY": os.environ.get("SOT_UPLOAD_KEY", "SOT_SECRET_2026")},
            files={"file": (filename, f, "audio/wav")},
            data={"folder": folder},
            timeout=120,
        )
    res.raise_for_status()
    data = res.json()
    url = data.get("url") or data.get("file_url")
    if not url and data.get("file"):
        url = f"https://demo.soundsofthai.com/{str(data['file']).lstrip('/')}"
    if not url:
        raise RuntimeError(f"Upload failed for {filename}: {data}")
    return url


def infer_stem_meta(filename: str):
    low = filename.lower()
    mapping = [
        ("kick", "Kick"),
        ("snare", "Snare"),
        ("toms", "Toms"),
        ("tom", "Toms"),
        ("hihat", "Hi-Hat"),
        ("(hh)", "Hi-Hat"),
        ("_hh_", "Hi-Hat"),
        ("ride", "Ride"),
        ("crash", "Crash"),
        ("cymbals", "Cymbals"),
        ("vocals", "Vocals"),
        ("instrumental", "Instrumental"),
        ("no_vocals", "Instrumental"),
        ("bass", "Bass"),
        ("other", "Other"),
        ("drums", "Drums"),
    ]
    for key, label in mapping:
        if key in low:
            return key.strip("()_"), label
    base = os.path.splitext(filename)[0]
    return base, base.title()


def separate_with_audio_separator(input_path: str, out_dir: str, model_filename: str, output_format: str):
    from audio_separator.separator import Separator
    os.makedirs(MODEL_DIR, exist_ok=True)
    sep = Separator(
        output_dir=out_dir,
        output_format=output_format.upper(),
        model_file_dir=MODEL_DIR,
    )
    sep.load_model(model_filename=model_filename)
    outputs = sep.separate(input_path)
    return [os.path.join(out_dir, os.path.basename(p)) if not os.path.isabs(p) else p for p in outputs]


def separate_with_demucs(input_path: str, out_dir: str, model_name: str, two_stems: str = None):
    cmd = ["demucs", "-n", model_name, "--out", out_dir]
    if two_stems:
        cmd.extend(["--two-stems", two_stems])
    cmd.append(input_path)
    subprocess.run(cmd, check=True)
    return sorted(glob.glob(os.path.join(out_dir, "**", "*.wav"), recursive=True))


def handler(job):
    job_id = str(job.get("id", "local"))
    inp = job.get("input") or {}
    audio_url = str(inp.get("audio_url") or "").strip()
    mode = str(inp.get("mode") or inp.get("stems_mode") or "2_stems").strip()
    model = str(inp.get("model") or "mel_band_roformer").strip()
    output_format = str(inp.get("output_format") or "wav").strip().lower()

    if not audio_url:
        return {"error": "audio_url is required"}

    work_dir = os.path.join("/tmp/work", job_id)
    out_dir = os.path.join(work_dir, "out")
    os.makedirs(out_dir, exist_ok=True)

    try:
        parsed = urllib.parse.urlparse(audio_url)
        ext = os.path.splitext(parsed.path)[1] or ".mp3"
        input_path = os.path.join(work_dir, f"input{ext}")
        with requests.get(audio_url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(input_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)

        stem_files = []
        if mode == "drum_substems" or model == "drumsep":
            drum_dir = os.path.join(work_dir, "drums")
            os.makedirs(drum_dir, exist_ok=True)
            drum_wavs = separate_with_demucs(input_path, drum_dir, "htdemucs_ft", two_stems="drums")
            drums_only = next((p for p in drum_wavs if "drums" in os.path.basename(p).lower()), drum_wavs[0])
            stem_files = separate_with_audio_separator(
                drums_only, out_dir, "MDX23C-DrumSep-aufr33-jarredou.ckpt", output_format
            )
        elif mode == "4_stems" or model in ("htdemucs", "htdemucs_ft"):
            demucs_model = model if model in ("htdemucs", "htdemucs_ft") else "htdemucs_ft"
            stem_files = separate_with_demucs(input_path, out_dir, demucs_model)
        else:
            roformer_model = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
            stem_files = separate_with_audio_separator(input_path, out_dir, roformer_model, output_format)

        folder = f"MusicStems/job_{job_id}"
        stems = []
        for path in stem_files:
            if not os.path.exists(path):
                continue
            name, label = infer_stem_meta(os.path.basename(path))
            url = upload_stem(path, folder)
            stems.append({"name": name, "label": label, "url": url})

        return {"stems": stems, "mode": mode, "model": model}
    except Exception as exc:
        traceback.print_exc()
        sys.stdout.flush()
        return {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    print("[sot-music-separator] Starting RunPod serverless worker...", flush=True)
    runpod.serverless.start({"handler": handler})
