import asyncio
import os
import time
from html import escape
from typing import Optional

import yaml
from pywebio.input import *
from pywebio.output import *
from pywebio.pin import pin, put_textarea

from app.subtitles.service import (
    generate_subtitle_assets,
    load_segments,
    subtitle_paths,
    update_segment_text,
)
from app.web.views.ViewsUtils import ViewsUtils
from crawlers.hybrid.hybrid_crawler import HybridCrawler

HybridCrawler = HybridCrawler()

config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), 'config.yaml')
with open(config_path, 'r', encoding='utf-8') as file:
    config = yaml.safe_load(file)


def valid_check(input_data: str):
    url_list = ViewsUtils.find_url(input_data)
    total_urls = len(url_list)
    if total_urls == 0:
        return ViewsUtils.t('没有检测到有效的链接，请检查输入的内容是否正确。',
                           'No valid link detected, please check if the input content is correct.')
    max_urls = config['Web']['Max_Take_URLs']
    if total_urls > int(max_urls):
        return ViewsUtils.t(f'输入的链接太多啦，当前只会处理输入的前{max_urls}个链接！',
                           f'Too many links input, only the first {max_urls} links will be processed!')


def error_do(reason: str, value: str) -> None:
    put_error(f"{ViewsUtils.t('解析失败', 'Parse failed')}: {value}")
    put_text(reason)


def _inject_studio_style():
    put_html("""
    <style>
      .studio-shell { background:#f5f4ed; border:1px solid #f0eee6; border-radius:16px; padding:12px; }
      .studio-title { color:#141413; font-size:20px; font-weight:600; margin:0 0 6px 0; }
      .studio-sub { color:#5e5d59; font-size:14px; margin:0 0 10px 0; }
      .studio-card { background:#faf9f5; border:1px solid #f0eee6; border-radius:12px; padding:10px; min-height:420px; }
      .studio-player { background:#faf9f5; border:1px solid #f0eee6; border-radius:16px; padding:10px; margin-bottom:10px; }
      .studio-chip { display:inline-block; padding:2px 8px; border-radius:999px; border:1px solid #e8e6dc; font-size:12px; color:#4d4c48; }
    </style>
    """)


def _fmt_time(seconds: float) -> str:
    ms = int(max(0, seconds) * 1000)
    hh = ms // 3600000
    ms %= 3600000
    mm = ms // 60000
    ms %= 60000
    ss = ms // 1000
    mss = ms % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d}.{mss:03d}"


def _render_player(video_url: str, vtt_url: Optional[str]):
    track = f'<track label="Vietnamese" kind="subtitles" srclang="vi" src="{escape(vtt_url)}" default />' if vtt_url else ''
    put_html(f"""
    <div class="studio-player">
      <video controls width="100%" style="max-width:100%; border-radius:12px;" crossorigin="anonymous">
        <source src="{escape(video_url)}" type="video/mp4" />
        {track}
      </video>
    </div>
    """)


def _status_label(item: dict) -> str:
    if item["type"] == "image":
        return "Image Unsupported"
    if item.get("subtitle_ready"):
        return "SRT Ready"
    if item.get("error"):
        return "Error"
    return "Parsed"


def _select_item(state: dict, idx: int):
    state["selected"] = idx
    _render_library(state)
    _render_preview(state)
    _render_editor(state)


def _generate_subtitle(state: dict):
    selected = state.get("selected")
    if selected is None:
        return
    item = state["items"][selected]
    with use_scope('studio_messages', clear=True):
        put_warning("Generating subtitle...")
    try:
        asyncio.run(generate_subtitle_assets(
            platform=item["platform"],
            aweme_id=item["aweme_id"],
            video_url=item["video_url"],
        ))
        item["subtitle_ready"] = True
        item["error"] = None
        with use_scope('studio_messages', clear=True):
            put_success("Subtitle generated")
    except Exception as e:
        item["error"] = str(e)
        with use_scope('studio_messages', clear=True):
            put_error(f"Generate failed: {e}")
    _render_library(state)
    _render_preview(state)
    _render_editor(state)


def _save_all_segments(state: dict):
    selected = state.get("selected")
    if selected is None:
        return
    item = state["items"][selected]
    segments = load_segments(item["platform"], item["aweme_id"])
    try:
        for seg in segments:
            pin_name = f"seg_{item['platform']}_{item['aweme_id']}_{seg['index']}"
            text = (pin[pin_name] or "").strip()
            if not text:
                raise ValueError(f"Empty text at segment {seg['index']}")
            update_segment_text(item["platform"], item["aweme_id"], int(seg["index"]), text)
        with use_scope('studio_messages', clear=True):
            put_success("Subtitle saved")
        _render_preview(state)
    except Exception as e:
        with use_scope('studio_messages', clear=True):
            put_error(f"Save failed: {e}")


def _render_library(state: dict):
    with use_scope('studio_library', clear=True):
        put_html('<div class="studio-card">')
        put_markdown("### Library")
        for idx, item in enumerate(state["items"]):
            status = _status_label(item)
            title = f"{item['platform']}_{item['aweme_id']}"
            put_row([
                put_button(title, onclick=lambda i=idx: _select_item(state, i), small=True, link_style=True),
                put_html(f'<span class="studio-chip">{status}</span>'),
            ], size='72% 28%')
            if item.get("desc"):
                text = item["desc"][:80] + "..." if len(item["desc"]) > 80 else item["desc"]
                put_text(text)
            put_html('<hr>')
        put_html('</div>')


def _render_preview(state: dict):
    with use_scope('studio_preview', clear=True):
        put_html('<div class="studio-card">')
        put_markdown("### Preview")
        selected = state.get("selected")
        if selected is None:
            put_warning("Select one item from Library")
            put_html('</div>')
            return

        item = state["items"][selected]
        if item["type"] == "image":
            put_warning(ViewsUtils.t('不支持 image', 'Not supported for image'))
            put_html('</div>')
            return

        _, srt_path, vtt_path = subtitle_paths(item["platform"], item["aweme_id"])
        vtt_url = None
        if vtt_path.exists():
            vtt_url = f"/api/subtitle/file?platform={item['platform']}&aweme_id={item['aweme_id']}&fmt=vtt&t={int(time.time())}"

        _render_player(item["video_url"], vtt_url)

        put_row([
            put_button("Generate SRT", onclick=lambda: _generate_subtitle(state), color='success', outline=True),
            put_button("Regenerate", onclick=lambda: _generate_subtitle(state), color='warning', outline=True),
            put_link("Download SRT", f"/api/subtitle/file?platform={item['platform']}&aweme_id={item['aweme_id']}&fmt=srt", new_window=True),
            put_link("Download VTT", f"/api/subtitle/file?platform={item['platform']}&aweme_id={item['aweme_id']}&fmt=vtt", new_window=True),
        ])

        if srt_path.exists():
            put_success("Subtitle ready")
        else:
            put_info("No subtitle generated yet")

        put_html('</div>')


def _render_editor(state: dict):
    with use_scope('studio_editor', clear=True):
        put_html('<div class="studio-card">')
        put_markdown("### Caption Editor")
        selected = state.get("selected")
        if selected is None:
            put_warning("Select one item from Library")
            put_html('</div>')
            return

        item = state["items"][selected]
        if item["type"] == "image":
            put_warning(ViewsUtils.t('不支持 image', 'Not supported for image'))
            put_html('</div>')
            return

        segments = load_segments(item["platform"], item["aweme_id"])
        if not segments:
            put_info("Generate SRT first")
            put_html('</div>')
            return

        for seg in segments:
            pin_name = f"seg_{item['platform']}_{item['aweme_id']}_{seg['index']}"
            put_markdown(f"`[{_fmt_time(seg['start'])} -> {_fmt_time(seg['end'])}]`")
            put_textarea(pin_name, value=seg["text"], rows=2)
            put_html('<br>')

        put_row([
            put_button("Save all", onclick=lambda: _save_all_segments(state), color='primary'),
            put_button("Reload", onclick=lambda: _render_editor(state), outline=True),
        ])
        put_html('</div>')


def parse_video():
    _inject_studio_style()

    placeholder = ViewsUtils.t(
        "批量解析请直接粘贴多个口令或链接，无需使用符号分开，支持抖音和TikTok链接混合，暂时不支持作者主页链接批量解析。",
        "Batch parsing, please paste multiple passwords or links directly, no need to use symbols to separate, support for mixing Douyin and TikTok links, temporarily not support for author home page link batch parsing.")
    input_data = textarea(
        ViewsUtils.t('请将抖音或TikTok的分享口令或网址粘贴于此',
                     "Please paste the share code or URL of [Douyin|TikTok] here"),
        type=TEXT,
        validate=valid_check,
        required=True,
        placeholder=placeholder,
        position=0)

    url_lists = ViewsUtils.find_url(input_data)
    items = []
    start = time.time()

    with use_scope('loading_text'):
        put_warning(ViewsUtils.t('正在解析链接，请稍等...', 'Parsing links, please wait...'))

    for url in url_lists:
        try:
            data = asyncio.run(HybridCrawler.hybrid_parsing_single_video(url, minimal=True))
        except Exception as e:
            error_do(str(e), url)
            continue

        data_type = data.get('type')
        item = {
            "url": url,
            "type": data_type,
            "platform": data.get('platform') or "unknown",
            "aweme_id": str(data.get('aweme_id') or data.get('video_id') or int(time.time())),
            "desc": data.get('desc') or "",
            "subtitle_ready": False,
            "error": None,
            "video_url": None,
        }
        if data_type == 'video':
            item["video_url"] = (data.get('video_data') or {}).get('nwm_video_url_HQ')
        items.append(item)

    clear('loading_text')

    if not items:
        put_error("No valid item parsed")
        return

    state = {"items": items, "selected": 0}

    put_html('<div class="studio-shell">')
    put_html(f'<p class="studio-title">Subtitle Studio</p><p class="studio-sub">{len(items)} items • {round(time.time() - start, 2)}s</p>')
    put_scope('studio_messages')
    put_row([put_scope('studio_library'), put_scope('studio_preview'), put_scope('studio_editor')], size='22% 48% 30%')
    put_html('</div>')

    _render_library(state)
    _render_preview(state)
    _render_editor(state)
