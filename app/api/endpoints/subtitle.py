from fastapi import APIRouter, Query, Request, HTTPException, Body
from starlette.responses import FileResponse

from app.api.models.APIResponseModel import ResponseModel, ErrorResponseModel
from app.subtitles.service import (
    generate_subtitle_assets,
    load_segments,
    update_segment_text,
    subtitle_paths,
    export_burned_video,
    load_exported_video,
    list_exported_videos,
    delete_subtitle_artifacts,
)

router = APIRouter()


@router.post("/generate", response_model=ResponseModel, summary="Generate Vietnamese subtitle for one video")
async def generate_subtitle(
    request: Request,
    platform: str = Body(..., example="douyin"),
    aweme_id: str = Body(..., example="7459914695675243783"),
    video_url: str = Body(..., example="https://example.com/video.mp4"),
):
    try:
        data = await generate_subtitle_assets(platform=platform, aweme_id=aweme_id, video_url=video_url)
        return ResponseModel(code=200, router=request.url.path, data=data)
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(
            code=status_code,
            message=str(e),
            router=request.url.path,
            params=dict(request.query_params),
        )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.get("/segments", response_model=ResponseModel, summary="Get subtitle segments")
async def get_segments(
    request: Request,
    platform: str = Query(...),
    aweme_id: str = Query(...),
):
    try:
        segments = load_segments(platform=platform, aweme_id=aweme_id)
        _, srt_path, vtt_path = subtitle_paths(platform, aweme_id)
        data = {
            "segments": segments,
            "has_subtitle": srt_path.exists(),
            "srt_url": f"/api/subtitle/file?platform={platform}&aweme_id={aweme_id}&fmt=srt" if srt_path.exists() else None,
            "vtt_url": f"/api/subtitle/file?platform={platform}&aweme_id={aweme_id}&fmt=vtt" if vtt_path.exists() else None,
        }
        return ResponseModel(code=200, router=request.url.path, data=data)
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(
            code=status_code,
            message=str(e),
            router=request.url.path,
            params=dict(request.query_params),
        )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.post("/segment/update", response_model=ResponseModel, summary="Update subtitle text by segment index")
async def update_segment(
    request: Request,
    platform: str = Body(...),
    aweme_id: str = Body(...),
    index: int = Body(...),
    text: str = Body(...),
):
    try:
        result = update_segment_text(platform=platform, aweme_id=aweme_id, index=index, text=text)
        return ResponseModel(code=200, router=request.url.path, data=result)
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(
            code=status_code,
            message=str(e),
            router=request.url.path,
            params=dict(request.query_params),
        )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.post("/export", response_model=ResponseModel, summary="Export MP4 video with burned-in subtitles")
async def export_subtitle_video(
    request: Request,
    platform: str = Body(..., example="douyin"),
    aweme_id: str = Body(..., example="7459914695675243783"),
    video_url: str = Body(..., example="https://example.com/video.mp4"),
    preset: str = Body("bold-yellow", example="bold-yellow"),
):
    try:
        data = await export_burned_video(platform=platform, aweme_id=aweme_id, video_url=video_url, preset=preset)
        return ResponseModel(code=200, router=request.url.path, data=data)
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(
            code=status_code,
            message=f"Export failed: {str(e)}",
            router=request.url.path,
            params=dict(request.query_params),
        )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.get("/export/file", summary="Download exported MP4 with burned-in subtitles")
async def subtitle_export_file(
    request: Request,
    platform: str = Query(...),
    aweme_id: str = Query(...),
    preset: str = Query("bold-yellow"),
):
    try:
        target = load_exported_video(platform=platform, aweme_id=aweme_id, preset=preset)
        return FileResponse(path=str(target), media_type="video/mp4")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Exported subtitle video not found")


@router.get("/export/history", response_model=ResponseModel, summary="List exported subtitle videos")
async def subtitle_export_history(
    request: Request,
    limit: int = Query(30, ge=1, le=200),
):
    try:
        items = list_exported_videos(limit=limit)
        return ResponseModel(code=200, router=request.url.path, data={"items": items})
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(
            code=status_code,
            message=str(e),
            router=request.url.path,
            params=dict(request.query_params),
        )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.delete("/artifacts", response_model=ResponseModel, summary="Delete exported subtitle artifacts")
async def delete_artifacts(
    request: Request,
    platform: str = Query(...),
    aweme_id: str = Query(...),
    preset: str = Query(None),
    include_subtitles: bool = Query(True),
):
    try:
        data = delete_subtitle_artifacts(
            platform=platform,
            aweme_id=aweme_id,
            preset=preset,
            include_subtitles=include_subtitles,
        )
        return ResponseModel(code=200, router=request.url.path, data=data)
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(
            code=status_code,
            message=str(e),
            router=request.url.path,
            params=dict(request.query_params),
        )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.get("/file", summary="Download generated subtitle file")
async def subtitle_file(
    request: Request,
    platform: str = Query(...),
    aweme_id: str = Query(...),
    fmt: str = Query("srt"),
):
    _, srt_path, vtt_path = subtitle_paths(platform, aweme_id)
    target = srt_path if fmt.lower() == "srt" else vtt_path
    if not target.exists():
        raise HTTPException(status_code=404, detail="Subtitle file not found")

    media = "application/x-subrip" if fmt.lower() == "srt" else "text/vtt"
    return FileResponse(path=str(target), filename=target.name, media_type=media)
