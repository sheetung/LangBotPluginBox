import logging

import httpx
from langbot_plugin.api.entities import context


logger = logging.getLogger(__name__)
IMAGE_SOURCES = (
    "https://60s.viki.moe/v2/60s?encoding=image",
    "https://uapis.cn/api/v1/daily/news-image",
)


def get_info() -> dict[str, str | bool]:
    return {
        "keyword": "早报",
        "description": "获取每日早报图片",
        "usage": "早报",
        "need_at": False,
    }


async def execute(event_context: context.EventContext, request_dict) -> str:
    async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
        for source in IMAGE_SOURCES:
            try:
                async with client.stream("GET", source) as response:
                    response.raise_for_status()
                    if response.headers.get("content-type", "").startswith("image/"):
                        return f"![早报图片]({response.url})"
                    logger.warning("Morning news source returned a non-image response: %s", source)
            except httpx.HTTPError as exc:
                logger.warning("Morning news source unavailable: %s", exc)
    return "暂时无法获取早报图片，请稍后再试。"
