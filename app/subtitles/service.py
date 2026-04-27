import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import List, Tuple
from datetime import datetime

import httpx
import yaml
from dotenv import load_dotenv

from app.services.remotion_renderer import CaptionModel, render_subtitled_video

load_dotenv()


@dataclass
class SubtitleSegment:
    index: int
    start: float
    end: float
    text: str


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _subtitle_dir() -> Path:
    base = _project_root() / "download" / "subtitles"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", value)


def _subtitle_id(platform: str, aweme_id: str) -> str:
    return f"{_safe_name(platform)}_{_safe_name(aweme_id)}"


@lru_cache(maxsize=1)
def _config() -> dict:
    config_path = _project_root() / "config.yaml"
    with config_path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def subtitle_paths(platform: str, aweme_id: str) -> Tuple[str, Path, Path]:
    sid = _subtitle_id(platform, aweme_id)
    base = _subtitle_dir()
    return sid, base / f"{sid}.srt", base / f"{sid}.vtt"


def _subtitle_export_dir() -> Path:
    base = _subtitle_dir() / "exports"
    base.mkdir(parents=True, exist_ok=True)
    return base


EXPORT_STYLE_VERSION = "v4"


def subtitle_export_path(platform: str, aweme_id: str, preset: str = "bold-yellow") -> Tuple[str, Path]:
    sid = _subtitle_id(platform, aweme_id)
    safe_preset = _safe_name(preset or "bold-yellow")
    return sid, _subtitle_export_dir() / f"{sid}_{safe_preset}_{EXPORT_STYLE_VERSION}_subtitled.mp4"


def _format_srt_time(sec: float) -> str:
    td = timedelta(seconds=max(0, sec))
    total_ms = int(td.total_seconds() * 1000)
    hours = total_ms // 3600000
    total_ms %= 3600000
    minutes = total_ms // 60000
    total_ms %= 60000
    seconds = total_ms // 1000
    millis = total_ms % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _format_vtt_time(sec: float) -> str:
    return _format_srt_time(sec).replace(",", ".")


def _normalize_cue_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _to_srt(segments: List[SubtitleSegment]) -> str:
    blocks = []
    for seg in segments:
        cue_text = _normalize_cue_text(seg.text)
        blocks.append(
            f"{seg.index}\n{_format_srt_time(seg.start)} --> {_format_srt_time(seg.end)}\n{cue_text}\n"
        )
    return "\n".join(blocks).strip() + "\n"


def _to_vtt(segments: List[SubtitleSegment]) -> str:
    blocks = ["WEBVTT\n"]
    for seg in segments:
        cue_text = _normalize_cue_text(seg.text)
        blocks.append(
            f"{seg.index}\n{_format_vtt_time(seg.start)} --> {_format_vtt_time(seg.end)} line:70% position:50% align:center size:88%\n{cue_text}\n"
        )
    return "\n".join(blocks).strip() + "\n"


def _parse_srt(content: str) -> List[SubtitleSegment]:
    segments: List[SubtitleSegment] = []
    chunks = re.split(r"\n\s*\n", content.strip())
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        if len(lines) < 3:
            continue
        idx = int(lines[0].strip())
        times = lines[1].strip()
        text = "\n".join(lines[2:]).strip()
        m = re.match(
            r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2}[,.]\d{3})",
            times,
        )
        if not m:
            continue
        start = _time_to_seconds(m.group(1))
        end = _time_to_seconds(m.group(2))
        segments.append(SubtitleSegment(index=idx, start=start, end=end, text=text))
    return segments


def _time_to_seconds(value: str) -> float:
    hms, ms = re.split(r"[,.]", value)
    hh, mm, ss = hms.split(":")
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000


async def _download_video(video_url: str, output_path: Path):
    async with httpx.AsyncClient(timeout=120) as client:
        async with client.stream("GET", video_url) as response:
            response.raise_for_status()
            with output_path.open("wb") as f:
                async for chunk in response.aiter_bytes():
                    f.write(chunk)


@lru_cache(maxsize=1)
def _ffmpeg_bin() -> str:
    full = Path("/usr/local/opt/ffmpeg-full/bin/ffmpeg")
    return str(full) if full.exists() else "ffmpeg"


def _supports_subtitle_filter() -> bool:
    result = subprocess.run([_ffmpeg_bin(), "-hide_banner", "-filters"], capture_output=True, text=True)
    return result.returncode == 0 and " subtitles " in f" {result.stdout} "


def _extract_audio(video_path: Path, audio_path: Path):
    cmd = [
        _ffmpeg_bin(),
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr}")


async def _whisper_segments(audio_path: Path) -> List[SubtitleSegment]:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GROQ_API_KEY in environment")

    url = "https://api.groq.com/openai/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"}

    data = {
        "model": "whisper-large-v3",
        "response_format": "verbose_json",
        "timestamp_granularities[]": "segment",
    }

    async with httpx.AsyncClient(timeout=300) as client:
        with audio_path.open("rb") as f:
            files = {"file": (audio_path.name, f, "audio/wav")}
            response = await client.post(url, headers=headers, data=data, files=files)
        response.raise_for_status()
        payload = response.json()

    segments = payload.get("segments") or []
    parsed: List[SubtitleSegment] = []
    for i, seg in enumerate(segments, 1):
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        parsed.append(
            SubtitleSegment(
                index=i,
                start=float(seg.get("start", 0.0)),
                end=float(seg.get("end", 0.0)),
                text=text,
            )
        )
    return parsed


async def _translate_to_vi(text: str) -> str:
    base_url = os.getenv("LOCAL_LLM_BASE_URL", "http://localhost:20128/v1")
    model = os.getenv("LOCAL_LLM_MODEL", "cx/gpt-5.2")
    api_key = os.getenv("LOCAL_LLM_API_KEY", "")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "Translate subtitle lines into natural Vietnamese. Keep meaning, keep punctuation concise, output only translated text.",
            },
            {"role": "user", "content": text},
        ],
        "temperature": 0,
    }

    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(f"{base_url.rstrip('/')}/chat/completions", headers=headers, json=payload)
        response.raise_for_status()
        body = response.json()
    return body["choices"][0]["message"]["content"].strip()


def _probe_resolution(video_path: str) -> tuple:
    """Get video width and height using ffprobe."""
    ffmpeg = _ffmpeg_bin()
    ffprobe = str(Path(ffmpeg).parent / Path(ffmpeg).name.replace("ffmpeg", "ffprobe"))
    cmd = [
        ffprobe,
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0 and "x" in result.stdout.strip():
        parts = result.stdout.strip().split("x")
        return int(parts[0]), int(parts[1])
    return 1080, 1920  # fallback for vertical video


def _get_preset_colors(preset: str) -> dict:
    """Return colors matching the CSS preview for each preset."""
    if preset == "classic":
        return {
            "bg": (0, 0, 0, 200),
            "text": (255, 255, 255, 255),
            "shadow": (0, 0, 0, 50),
        }
    if preset == "cinema":
        return {
            "bg": (24, 24, 24, 216),
            "text": (248, 243, 219, 255),
            "shadow": (0, 0, 0, 50),
        }
    # bold-yellow (default) — CSS: bg #FFE24A, text #111111
    return {
        "bg": (255, 226, 74, 255),
        "text": (17, 17, 17, 255),
        "shadow": (0, 0, 0, 50),
    }


_FONT_PATHS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def _load_font(size: int):
    """Load the best available bold font."""
    from PIL import ImageFont

    for path in _FONT_PATHS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _draw_rounded_rect(draw, xy, radius, fill, shadow_color=None, shadow_offset=4):
    """Draw a rounded rectangle with optional drop shadow."""
    x0, y0, x1, y1 = xy

    if shadow_color:
        sx0 = x0 + shadow_offset
        sy0 = y0 + shadow_offset
        sx1 = x1 + shadow_offset
        sy1 = y1 + shadow_offset
        draw.rounded_rectangle([sx0, sy0, sx1, sy1], radius=radius, fill=shadow_color)

    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill)


def _wrap_text(text: str, font, max_width: int, draw) -> List[str]:
    """Word-wrap text to fit within max_width pixels."""
    words = text.split()
    lines: List[str] = []
    current = ""

    for word in words:
        test = f"{current} {word}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    return lines if lines else [text]


def _render_subtitle_overlay(
    text: str,
    vid_w: int,
    vid_h: int,
    preset: str,
    output_path: Path,
):
    """Render a single subtitle overlay as a transparent PNG.

    Matches the CSS preview:
      - bottom: 20% from video bottom
      - width: 82% of video width
      - rounded-[22px] background
      - px-5 py-3 padding
      - shadow-[0_4px_14px_rgba(0,0,0,0.20)]
      - text centered inline-block
    """
    from PIL import Image, ImageDraw

    colors = _get_preset_colors(preset)

    # Font size scaled to video height (~24px CSS at ~820px preview = ~2.9%)
    font_size = max(20, int(vid_h * 0.028))
    font = _load_font(font_size)

    img = Image.new("RGBA", (vid_w, vid_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Text area constraints (82% of video width)
    text_area_width = int(vid_w * 0.82)
    pad_x = int(vid_w * 0.046)   # ~px-5 scaled
    pad_y = int(vid_h * 0.014)   # ~py-3 scaled
    radius = int(vid_h * 0.012)  # ~22px scaled

    # Wrap text
    lines = _wrap_text(text, font, text_area_width - 2 * pad_x, draw)

    # Measure text block
    line_spacing = int(font_size * 1.16)  # leading-[1.16]
    text_block_h = len(lines) * line_spacing
    max_line_w = 0
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        max_line_w = max(max_line_w, bbox[2] - bbox[0])

    box_w = max_line_w + 2 * pad_x
    box_h = text_block_h + 2 * pad_y

    # Position: center horizontally, 20% from bottom
    box_x = (vid_w - box_w) // 2
    box_y = vid_h - int(vid_h * 0.20) - box_h

    # Draw shadow + background
    _draw_rounded_rect(
        draw,
        (box_x, box_y, box_x + box_w, box_y + box_h),
        radius=radius,
        fill=colors["bg"],
        shadow_color=colors["shadow"],
        shadow_offset=int(vid_h * 0.003),
    )

    # Draw text lines centered
    y = box_y + pad_y
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        lw = bbox[2] - bbox[0]
        x = box_x + (box_w - lw) // 2
        draw.text((x, y), line, font=font, fill=colors["text"])
        y += line_spacing

    img.save(str(output_path), "PNG")


async def generate_subtitle_assets(platform: str, aweme_id: str, video_url: str) -> dict:
    sid, srt_path, vtt_path = subtitle_paths(platform, aweme_id)

    with tempfile.TemporaryDirectory(prefix="subgen_") as tmp:
        tmp_dir = Path(tmp)
        video_path = tmp_dir / "source.mp4"
        audio_path = tmp_dir / "audio.wav"

        await _download_video(video_url, video_path)
        _extract_audio(video_path, audio_path)
        segments = await _whisper_segments(audio_path)

    translated_segments: List[SubtitleSegment] = []
    for seg in segments:
        vi = await _translate_to_vi(seg.text)
        translated_segments.append(
            SubtitleSegment(index=seg.index, start=seg.start, end=seg.end, text=vi)
        )

    srt_path.write_text(_to_srt(translated_segments), encoding="utf-8")
    vtt_path.write_text(_to_vtt(translated_segments), encoding="utf-8")

    clear_exported_video(platform, aweme_id)

    return {
        "subtitle_id": sid,
        "segment_count": len(translated_segments),
        "srt_file": srt_path.name,
        "vtt_file": vtt_path.name,
    }


async def export_burned_video(platform: str, aweme_id: str, video_url: str, preset: str = "bold-yellow") -> dict:
    sid, srt_path, _ = subtitle_paths(platform, aweme_id)
    if not srt_path.exists():
        raise FileNotFoundError("Subtitle file not found. Generate subtitle first.")

    _, export_path = subtitle_export_path(platform, aweme_id, preset)
    if export_path.exists():
        return {
            "subtitle_id": sid,
            "file_name": export_path.name,
            "cached": True,
            "video_url": f"/api/subtitle/export/file?platform={platform}&aweme_id={aweme_id}&preset={preset}",
        }

    segments = _parse_srt(srt_path.read_text(encoding="utf-8"))
    if not segments:
        raise RuntimeError("No subtitle segments found in SRT file.")

    captions = [
        CaptionModel(
            text=seg.text,
            startMs=int(seg.start * 1000),
            endMs=max(int(seg.end * 1000), int(seg.start * 1000) + 1),
            timestampMs=None,
            confidence=None,
        )
        for seg in segments
    ]

    with tempfile.TemporaryDirectory(prefix="subexport_") as tmp:
        source_path = Path(tmp) / "source.mp4"
        await _download_video(video_url, source_path)

        remotion_config = _config().get("Remotion", {})
        frontend_path = (_project_root() / remotion_config.get("Frontend_Path", "./frontend")).resolve()
        media_dir = frontend_path / "public" / "remotion-media"
        media_dir.mkdir(parents=True, exist_ok=True)
        media_path = media_dir / f"{sid}_{_safe_name(preset)}_source.mp4"
        shutil.copyfile(source_path, media_path)

        try:
            render_subtitled_video(
                video_path=str(source_path),
                output_path=str(export_path),
                captions=captions,
                preset=preset,
                remotion_config=remotion_config,
                video_src=f"/remotion-media/{media_path.name}",
            )
        finally:
            try:
                media_path.unlink()
            except OSError:
                pass

    return {
        "subtitle_id": sid,
        "file_name": export_path.name,
        "cached": False,
        "video_url": f"/api/subtitle/export/file?platform={platform}&aweme_id={aweme_id}&preset={preset}",
    }


def load_exported_video(platform: str, aweme_id: str, preset: str = "bold-yellow") -> Path:
    _, export_path = subtitle_export_path(platform, aweme_id, preset)
    if not export_path.exists():
        raise FileNotFoundError("Exported subtitle video not found")
    return export_path


def list_exported_videos(limit: int = 30) -> List[dict]:
    export_dir = _subtitle_export_dir()
    files = sorted(
        export_dir.glob("*_subtitled.mp4"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    items: List[dict] = []
    for path in files[: max(1, limit)]:
        stem = path.stem
        if not stem.endswith("_subtitled"):
            continue
        core = stem[: -len("_subtitled")]
        parts = core.split("_")
        if len(parts) < 4:
            continue

        version = parts[-1]
        preset = parts[-2]
        aweme_id = parts[-3]
        platform = "_".join(parts[:-3])

        items.append(
            {
                "platform": platform,
                "aweme_id": aweme_id,
                "preset": preset,
                "version": version,
                "file_name": path.name,
                "updated_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
                "download_url": f"/api/subtitle/export/file?platform={platform}&aweme_id={aweme_id}&preset={preset}",
            }
        )

    return items


def clear_exported_video(platform: str, aweme_id: str) -> None:
    for key in ("classic", "bold-yellow", "cinema"):
        _, export_path = subtitle_export_path(platform, aweme_id, key)
        if export_path.exists():
            export_path.unlink()
        payload_path = export_path.with_suffix(".payload.json")
        if payload_path.exists():
            payload_path.unlink()


def delete_subtitle_artifacts(platform: str, aweme_id: str, preset: str = None, include_subtitles: bool = True) -> dict:
    deleted: List[str] = []
    presets = [preset] if preset else ["classic", "bold-yellow", "cinema"]

    for key in presets:
        _, export_path = subtitle_export_path(platform, aweme_id, key)
        for path in (export_path, export_path.with_suffix(".payload.json")):
            if path.exists():
                path.unlink()
                deleted.append(path.name)

    if include_subtitles:
        _, srt_path, vtt_path = subtitle_paths(platform, aweme_id)
        for path in (srt_path, vtt_path):
            if path.exists():
                path.unlink()
                deleted.append(path.name)

    return {"deleted": deleted}


def load_segments(platform: str, aweme_id: str) -> List[dict]:
    _, srt_path, _ = subtitle_paths(platform, aweme_id)
    if not srt_path.exists():
        return []
    content = srt_path.read_text(encoding="utf-8")
    segments = _parse_srt(content)
    return [
        {"index": s.index, "start": s.start, "end": s.end, "text": s.text}
        for s in segments
    ]


def update_segment_text(platform: str, aweme_id: str, index: int, text: str) -> dict:
    _, srt_path, vtt_path = subtitle_paths(platform, aweme_id)
    if not srt_path.exists():
        raise FileNotFoundError("Subtitle file not found")

    segments = _parse_srt(srt_path.read_text(encoding="utf-8"))
    updated = False
    for seg in segments:
        if seg.index == index:
            seg.text = _normalize_cue_text(text)
            updated = True
            break

    if not updated:
        raise ValueError("Subtitle segment index not found")

    srt_path.write_text(_to_srt(segments), encoding="utf-8")
    vtt_path.write_text(_to_vtt(segments), encoding="utf-8")
    clear_exported_video(platform, aweme_id)

    return {"updated": True, "index": index}
