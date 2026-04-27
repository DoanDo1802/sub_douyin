import json
import os
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional

from typing_extensions import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


SubtitlePreset = Literal['classic', 'bold-yellow', 'cinema']


class CaptionModel(BaseModel):
    text: str
    startMs: int = Field(ge=0)
    endMs: int = Field(gt=0)
    timestampMs: Optional[int] = None
    confidence: Optional[float] = None

    @field_validator('text')
    @classmethod
    def validate_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Caption text cannot be empty')
        return value

    @field_validator('confidence')
    @classmethod
    def validate_confidence(cls, value: Optional[float]) -> Optional[float]:
        if value is not None and not 0 <= value <= 1:
            raise ValueError('Caption confidence must be between 0 and 1')
        return value

    @model_validator(mode='after')
    def validate_time_range(self):
        if self.endMs <= self.startMs:
            raise ValueError('Caption endMs must be greater than startMs')
        return self


class SubtitleRenderRequest(BaseModel):
    url: str
    prefix: bool = True
    with_watermark: bool = False
    preset: SubtitlePreset = 'bold-yellow'
    captions: List[CaptionModel]
    forceRender: bool = False

    @field_validator('captions')
    @classmethod
    def validate_captions(cls, value: List[CaptionModel]) -> List[CaptionModel]:
        if not value:
            raise ValueError('Captions cannot be empty')
        return sorted(value, key=lambda caption: caption.startMs)


class VideoMetadata(BaseModel):
    width: int
    height: int
    durationInSeconds: float
    fps: int


def _parse_fps(value: Optional[str]) -> int:
    if not value or value == '0/0':
        return 30
    try:
        fps = float(Fraction(value))
    except (ValueError, ZeroDivisionError):
        return 30
    return max(1, round(fps))


def probe_video_metadata(video_path: str) -> VideoMetadata:
    command = [
        'ffprobe',
        '-v',
        'error',
        '-select_streams',
        'v:0',
        '-show_entries',
        'stream=width,height,r_frame_rate,duration',
        '-show_entries',
        'format=duration',
        '-of',
        'json',
        video_path,
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f'ffprobe failed: {result.stderr.strip()}')

    try:
        data = json.loads(result.stdout)
        stream = data['streams'][0]
    except (json.JSONDecodeError, KeyError, IndexError) as exc:
        raise RuntimeError('ffprobe returned invalid video metadata') from exc

    duration = stream.get('duration') or data.get('format', {}).get('duration')
    if duration is None:
        raise RuntimeError('ffprobe did not return video duration')

    return VideoMetadata(
        width=int(stream['width']),
        height=int(stream['height']),
        durationInSeconds=float(duration),
        fps=_parse_fps(stream.get('r_frame_rate')),
    )


def build_render_payload(
    video_path: str,
    output_path: str,
    captions: List[CaptionModel],
    preset: SubtitlePreset,
    metadata: VideoMetadata,
    video_src: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        'videoSrc': video_src or str(Path(video_path).resolve()),
        'captions': [caption.model_dump() for caption in captions],
        'preset': preset,
        'width': metadata.width,
        'height': metadata.height,
        'durationInSeconds': metadata.durationInSeconds,
        'fps': metadata.fps,
        'outputPath': str(Path(output_path).resolve()),
    }


def write_render_payload(payload: Dict[str, Any], output_path: str) -> str:
    payload_path = f'{os.path.splitext(output_path)[0]}.payload.json'
    with open(payload_path, 'w', encoding='utf-8') as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    return payload_path


def render_subtitled_video(
    video_path: str,
    output_path: str,
    captions: List[CaptionModel],
    preset: SubtitlePreset,
    remotion_config: Optional[Dict[str, Any]] = None,
    video_src: Optional[str] = None,
) -> str:
    remotion_config = remotion_config or {}
    if not remotion_config.get('Enable', True):
        raise RuntimeError('Remotion rendering is disabled in config')

    frontend_path = Path(remotion_config.get('Frontend_Path', './frontend')).resolve()
    package_json = frontend_path / 'package.json'
    if not package_json.exists():
        raise RuntimeError(f'Remotion frontend package.json not found: {package_json}')

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    metadata = probe_video_metadata(video_path)
    payload = build_render_payload(video_path, output_path, captions, preset, metadata, video_src=video_src)
    payload_path = write_render_payload(payload, output_path)

    timeout = int(remotion_config.get('Timeout_Seconds', 600))
    command = ['npm', 'run', 'remotion:render-subtitle', '--', payload_path]
    try:
        result = subprocess.run(command, cwd=frontend_path, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f'Remotion render timed out after {timeout} seconds') from exc

    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f'Remotion render failed: {stderr}')

    if not os.path.exists(output_path):
        raise RuntimeError('Remotion render finished but output file was not created')

    if not remotion_config.get('Keep_Payload_JSON', True):
        try:
            os.remove(payload_path)
        except OSError:
            pass

    return output_path
