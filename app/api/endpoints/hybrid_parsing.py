import asyncio
from pathlib import Path

from fastapi import APIRouter, Body, Query, Request, HTTPException  # 导入FastAPI组件
from typing import Optional

from app.api.models.APIResponseModel import ResponseModel, ErrorResponseModel  # 导入响应模型

# 爬虫/Crawler
from crawlers.hybrid.hybrid_crawler import HybridCrawler  # 导入混合爬虫

HybridCrawler = HybridCrawler()  # 实例化混合爬虫

router = APIRouter()


def _netscape_cookie_to_header(cookie_text: str) -> str:
    pairs = []
    for raw_line in (cookie_text or '').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split('\t')
        if len(parts) < 7:
            continue
        name = parts[5].strip()
        value = parts[6].strip()
        if not name or not value:
            continue
        pairs.append(f"{name}={value}")
    return '; '.join(pairs)


def _normalize_cookie_input(cookie: str) -> str:
    text = (cookie or '').strip()
    if not text:
        return ''
    if '\t' in text or '\n' in text or text.startswith('# Netscape HTTP Cookie File'):
        converted = _netscape_cookie_to_header(text)
        return converted if converted else text
    return text


@router.get("/video_data", response_model=ResponseModel, tags=["Hybrid-API"],
            summary="混合解析单一视频接口/Hybrid parsing single video endpoint")
async def hybrid_parsing_single_video(request: Request,
                                      url: str = Query(example="https://v.douyin.com/L4FJNR3/"),
                                      minimal: bool = Query(default=False)):
    """
    # [中文]
    ### 用途:
    - 该接口用于解析抖音/TikTok单一视频的数据。
    ### 参数:
    - `url`: 视频链接、分享链接、分享文本。
    ### 返回:
    - `data`: 视频数据。

    # [English]
    ### Purpose:
    - This endpoint is used to parse data of a single Douyin/TikTok video.
    ### Parameters:
    - `url`: Video link, share link, or share text.
    ### Returns:
    - `data`: Video data.

    # [Example]
    url = "https://v.douyin.com/L4FJNR3/"
    """
    try:
        # 解析视频/Parse video
        data = await HybridCrawler.hybrid_parsing_single_video(url=url, minimal=minimal)
        # 返回数据/Return data
        return ResponseModel(code=200,
                             router=request.url.path,
                             data=data)
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(code=status_code,
                                    router=request.url.path,
                                    params=dict(request.query_params),
                                    )
        raise HTTPException(status_code=status_code, detail=detail.dict())

# 更新Cookie
@router.post("/update_cookie",
             response_model=ResponseModel,
             summary="更新Cookie/Update Cookie")
async def update_cookie_api(request: Request,
                           service: str = Body(example="douyin", description="服务名称/Service name"),
                           cookie: str = Body(example="YOUR_NEW_COOKIE", description="新的Cookie值/New Cookie value"),
                           cookie_file: Optional[str] = Body(default=None, description="Netscape cookie file path/可选 cookie 文件路径")):
    """
    # [中文]
    ### 用途:
    - 更新指定服务的Cookie
    ### 参数:
    - service: 服务名称 (如: douyin_web)
    - cookie: 新的Cookie值
    ### 返回:
    - 更新结果

    # [English]
    ### Purpose:
    - Update Cookie for specified service
    ### Parameters:
    - service: Service name (e.g.: douyin_web)
    - cookie: New Cookie value
    ### Return:
    - Update result

    # [示例/Example]
    service = "douyin_web"
    cookie = "YOUR_NEW_COOKIE"
    """
    try:
        raw_cookie = cookie or ""
        if cookie_file:
            file_path = Path(cookie_file).expanduser().resolve()
            if not file_path.exists():
                raise ValueError(f"cookie file not found: {file_path}")
            raw_cookie = file_path.read_text(encoding="utf-8")

        normalized_cookie = _normalize_cookie_input(raw_cookie)
        if not normalized_cookie:
            raise ValueError("cookie is empty after normalization")

        if service == "douyin":
            from crawlers.douyin.web.web_crawler import DouyinWebCrawler
            douyin_crawler = DouyinWebCrawler()
            await douyin_crawler.update_cookie(normalized_cookie)
            return ResponseModel(code=200,
                                router=request.url.path,
                                data={"message": f"Cookie for {service} updated successfully"})
        elif service == "tiktok":
            # 这里可以添加TikTok的cookie更新逻辑
            # from crawlers.tiktok.web.web_crawler import TikTokWebCrawler
            # tiktok_crawler = TikTokWebCrawler()
            # await tiktok_crawler.update_cookie(cookie)
            return ResponseModel(code=200,
                                router=request.url.path,
                                data={"message": f"Cookie for {service} will be updated (not implemented yet)"})
        elif service == "bilibili":
            # 这里可以添加Bilibili的cookie更新逻辑
            # from crawlers.bilibili.web.web_crawler import BilibiliWebCrawler
            # bilibili_crawler = BilibiliWebCrawler()
            # await bilibili_crawler.update_cookie(cookie)
            return ResponseModel(code=200,
                                router=request.url.path,
                                data={"message": f"Cookie for {service} will be updated (not implemented yet)"})
        else:
            raise ValueError(f"Service '{service}' is not supported. Supported services: douyin, tiktok, bilibili")
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(code=status_code,
                                    message=str(e),
                                    router=request.url.path,
                                    params=dict(request.query_params),
                                    )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.post("/update_cookie_from_file",
             response_model=ResponseModel,
             summary="从文件更新Cookie/Update Cookie from file")
async def update_cookie_from_file(request: Request,
                                  service: str = Body(example="douyin", description="服务名称/Service name"),
                                  cookie_file: str = Body(default="/Users/doando/Documents/dat/Douyin_TikTok_Download_API/crawlers/douyin/web/cookie.txt",
                                                          description="Netscape cookie file path")):
    try:
        file_path = Path(cookie_file).expanduser().resolve()
        if not file_path.exists():
            raise ValueError(f"cookie file not found: {file_path}")

        raw_cookie = file_path.read_text(encoding="utf-8")
        normalized_cookie = _normalize_cookie_input(raw_cookie)
        if not normalized_cookie:
            raise ValueError("cookie is empty after normalization")

        if service == "douyin":
            from crawlers.douyin.web.web_crawler import DouyinWebCrawler
            douyin_crawler = DouyinWebCrawler()
            await douyin_crawler.update_cookie(normalized_cookie)
            return ResponseModel(code=200,
                                 router=request.url.path,
                                 data={
                                     "message": f"Cookie for {service} updated successfully",
                                     "cookie_file": str(file_path),
                                 })

        raise ValueError(f"Service '{service}' is not supported. Supported services: douyin")
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(code=status_code,
                                    message=str(e),
                                    router=request.url.path,
                                    params=dict(request.query_params),
                                    )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.post("/update_douyin_cookie_from_default_file",
             response_model=ResponseModel,
             summary="从默认文件更新抖音Cookie/Update Douyin Cookie from default file")
async def update_douyin_cookie_from_default_file(request: Request):
    try:
        default_file = Path(__file__).resolve().parents[3] / "crawlers" / "douyin" / "web" / "cookie.txt"
        if not default_file.exists():
            raise ValueError(f"default cookie file not found: {default_file}")

        raw_cookie = default_file.read_text(encoding="utf-8")
        normalized_cookie = _normalize_cookie_input(raw_cookie)
        if not normalized_cookie:
            raise ValueError("cookie is empty after normalization")

        from crawlers.douyin.web.web_crawler import DouyinWebCrawler
        douyin_crawler = DouyinWebCrawler()
        await douyin_crawler.update_cookie(normalized_cookie)

        return ResponseModel(code=200,
                             router=request.url.path,
                             data={
                                 "message": "Cookie for douyin updated successfully",
                                 "cookie_file": str(default_file),
                             })
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(code=status_code,
                                    message=str(e),
                                    router=request.url.path,
                                    params=dict(request.query_params),
                                    )
        raise HTTPException(status_code=status_code, detail=detail.dict())


@router.get("/cookie_file_preview",
            response_model=ResponseModel,
            summary="预览cookie文件解析结果/Preview cookie file parse result")
async def cookie_file_preview(request: Request,
                              cookie_file: str = Query(default="/Users/doando/Documents/dat/Douyin_TikTok_Download_API/crawlers/douyin/web/cookie.txt")):
    try:
        file_path = Path(cookie_file).expanduser().resolve()
        if not file_path.exists():
            raise ValueError(f"cookie file not found: {file_path}")
        raw_cookie = file_path.read_text(encoding="utf-8")
        normalized_cookie = _normalize_cookie_input(raw_cookie)
        parts = [p for p in normalized_cookie.split("; ") if p]
        return ResponseModel(code=200,
                             router=request.url.path,
                             data={
                                 "cookie_file": str(file_path),
                                 "pair_count": len(parts),
                                 "preview": "; ".join(parts[:8]),
                             })
    except Exception as e:
        status_code = 400
        detail = ErrorResponseModel(code=status_code,
                                    message=str(e),
                                    router=request.url.path,
                                    params=dict(request.query_params),
                                    )
        raise HTTPException(status_code=status_code, detail=detail.dict())