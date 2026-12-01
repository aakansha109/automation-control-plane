"""Render a fixed synthetic clip. No untrusted text is passed to FFmpeg."""

import hashlib
import json
import os
from pathlib import Path
import subprocess


def render_pilot(run_id: str) -> dict:
    media = Path(os.getenv("MEDIA_ROOT", "/media"))
    media.mkdir(parents=True, exist_ok=True)
    output = media / f"{run_id}.mp4"
    if not output.exists():
        temp = media / f"{run_id}.partial.mp4"
        font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        lines = [
            ("SkillFelix", 70, 80, 56, "0x93c5fd"),
            ("Synthetic VLSI pilot", 70, 190, 40, "white"),
            ("Setup: stable before the clock edge", 70, 320, 32, "white"),
            ("Hold: stable after the clock edge", 70, 390, 32, "white"),
            ("Instructor review required before publishing", 70, 580, 24, "0xfbbf24"),
        ]
        textfiles = [media / f"{run_id}-{index}.txt" for index in range(len(lines))]
        for textfile, (label, *_rest) in zip(textfiles, lines):
            textfile.write_text(label)
        filters = [f"drawtext=fontfile={font}:textfile={textfile}:x={x}:y={y}:fontsize={size}:fontcolor={color}" for textfile, (_label, x, y, size, color) in zip(textfiles, lines)]
        try:
            try:
                subprocess.run([
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=0x111827:s=1280x720:r=24:d=12", "-vf", ",".join(filters),
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temp)
                ], check=True, timeout=120, capture_output=True)
                os.replace(temp, output)
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(f"FFmpeg render failed: {exc.stderr.decode(errors='replace')[-500:]}") from None
        finally:
            temp.unlink(missing_ok=True)
            for textfile in textfiles:
                textfile.unlink(missing_ok=True)
    info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(output)], check=True, timeout=20, capture_output=True, text=True)
    metadata = json.loads(info.stdout)
    return {"sha256": hashlib.sha256(output.read_bytes()).hexdigest(), "bytes": output.stat().st_size, "duration_seconds": round(float(metadata["format"]["duration"]), 2), "format": "mp4", "status": "rendered"}
