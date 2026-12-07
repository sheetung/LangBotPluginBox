import logging
import re
from urllib.parse import urljoin

import httpx
from langbot_plugin.api.entities import context


logger = logging.getLogger(__name__)
BING_URL = "https://www.bing.com"


def get_info() -> dict[str, str]:
    return {
        "keyword": "bing",
        "description": "获取Bing每日图片",
        "usage": "bing [day] [size]",
        "example": "bing\nbing 0 1920×1080\nbing 1",
    }


async def execute(event_context: context.EventContext, request_dict) -> str:
    args = request_dict.get("args", [])
    try:
        day = max(0, min(7, int(args[0]))) if args else 0
    except ValueError:
        day = 0
    size = args[1] if len(args) >= 2 else None
    image_url = await get_bing_image_url(day, size)
    if image_url:
        return f"必应每日图片：\n![Bing Image]({image_url})"
    return "获取 Bing 图片失败，请稍后再试。"


async def get_bing_image_url(day=0, size=None):
    params = {"format": "js", "idx": day, "n": 1, "mkt": "zh-CN"}
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
            response = await client.get(f"{BING_URL}/HPImageArchive.aspx", params=params)
            response.raise_for_status()
        image = response.json()["images"][0]
        if not isinstance(image, dict):
            return None
        normalized_size = size.lower().replace("×", "x") if size else ""
        if normalized_size == "4k":
            normalized_size = "uhd"
        if normalized_size == "uhd" or re.fullmatch(r"[0-9]{2,4}x[0-9]{2,4}", normalized_size):
            if base := image.get("urlbase"):
                resolution = "UHD" if normalized_size == "uhd" else normalized_size
                return urljoin(BING_URL, f"{base}_{resolution}.jpg")
        return urljoin(BING_URL, url) if (url := image.get("url")) else None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        logger.warning("Bing wallpaper unavailable: %s", exc)
        return None
