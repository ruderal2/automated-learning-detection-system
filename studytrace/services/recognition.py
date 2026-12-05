from __future__ import annotations

import re
from dataclasses import replace

from .privacy import DESKTOP_PET_RE
from .prompts import SegmentResult

# Operating surfaces that contain technical words but are not learning.
# This local guard exists because a vision model can mistake a billing/API
# console for a computer-science study page. It never increases study time;
# it can only downgrade a doubtful result.
CONSOLE_RE = re.compile(
    r"(用户中心|费用|账单|计费|定价|充值|发票|订阅|"
    r"API\s*(?:密钥|key|keys)|用量|额度|套餐|购买|续费|登录|注册|"
    r"billing|pricing|api\s*keys?|usage|subscription)",
    re.IGNORECASE,
)
STUDY_EVIDENCE_RE = re.compile(
    r"(课程|教程|第\s*\d+\s*[章节讲]|教材|论文|笔记|作业|真题|题库|讲解|"
    r"阅读|读书|书籍|文献|刷题|"
    r"lecture|course|chapter|paper|notes?|homework|exercise|tutorial)",
    re.IGNORECASE,
)
SHORT_VIDEO_RE = re.compile(
    r"(抖音|快手|tiktok|小红书|微博视频|视频号|shorts|reels|"
    r"douyin|kuaishou|xiaohongshu)",
    re.IGNORECASE,
)
MUSIC_RE = re.compile(
    r"(网易云音乐|qq音乐|酷狗音乐|酷我音乐|spotify|apple music|"
    r"music\.163\.com|y\.qq\.com)",
    re.IGNORECASE,
)
VIDEO_PLATFORM_RE = re.compile(
    r"(bilibili|哔哩哔哩|youtube|netflix|爱奇艺|iqiyi|腾讯视频|优酷|youku|"
    r"芒果tv|disney\+|hbo|prime video|potplayer|vlc|mpv)",
    re.IGNORECASE,
)
GAME_PROCESS_RE = re.compile(
    r"(steam|epicgameslauncher|goggalaxy|genshinimpact|yuanshen|starrail|"
    r"league of legends|cs2|csgo|dota2|valorant|overwatch|minecraft|roblox|"
    r"pubg|fortnite|apex| destiny2|honkai|zzz|wuthering|"
    r"原神|崩坏|王者荣耀|和平精英|英雄联盟|穿越火线)",
    re.IGNORECASE,
)
GAME_TITLE_RE = re.compile(
    r"(游戏实况|实况解说|直播|王者荣耀|英雄联盟|原神|崩坏|绝地求生|"
    r"我的世界|永劫无间|cs2|dota|steam|gameplay|live stream)",
    re.IGNORECASE,
)
ENTERTAINMENT_TITLE_RE = re.compile(
    r"(动漫|番剧|动画|电影|电视剧|综艺|鬼畜|搞笑|娱乐|音乐\s*mv|\bmv\b|"
    r"追番|新番|剧场版|anime|movie|tv series|variety show|\bgameplay\b|"
    r"游戏实况|直播|电影解说|影视解说)",
    re.IGNORECASE,
)
SOCIAL_RE = re.compile(
    r"(微信|wechat|qq|telegram|discord|whatsapp|微博|weibo|知乎|"
    r"小红书|reddit|贴吧|tieba|instagram|facebook|twitter|x\.com)",
    re.IGNORECASE,
)


def local_media_kind(segment: dict) -> str:
    """Return a strong local entertainment/social hint, or an empty string.

    Video platforms are intentionally only a hint for the model because a
    Bilibili/YouTube page can be a course. Short-video feeds, games, music
    services, and explicit entertainment titles are strong enough to classify
    locally (still capped for confidence below).
    """
    app = str(segment.get("app_name", "") or "")
    proc = str(segment.get("process_name", "") or "")
    title = str(segment.get("window_title", "") or "")
    text = f"{app} {proc} {title}"
    if (SHORT_VIDEO_RE.search(text) or MUSIC_RE.search(text)) and not STUDY_EVIDENCE_RE.search(title):
        return "entertainment"
    if GAME_PROCESS_RE.search(f"{proc} {app}") or (
        GAME_TITLE_RE.search(title) and not STUDY_EVIDENCE_RE.search(title)
    ):
        return "entertainment"
    if SOCIAL_RE.search(f"{proc} {app}") and not STUDY_EVIDENCE_RE.search(title):
        return "social"
    if ENTERTAINMENT_TITLE_RE.search(title) and not STUDY_EVIDENCE_RE.search(title):
        return "entertainment"
    return ""


def entertainment_hint(segment: dict) -> bool:
    """True for ambiguous video platforms that should be judged visually."""
    if local_media_kind(segment) == "entertainment":
        return True
    text = f"{segment.get('app_name', '')} {segment.get('process_name', '')} {segment.get('window_title', '')}"
    return bool(VIDEO_PLATFORM_RE.search(text))
FILE_OPERATION_RE = re.compile(
    r"(文件资源管理器|任务管理器|设备管理器|控制面板|设置|卸载程序|安装程序|"
    r"下载|回收站|另存为|打开文件|file explorer|task manager|settings|installer|downloads?)",
    re.IGNORECASE,
)


def platform_console(segment: dict) -> bool:
    text = f"{segment.get('app_name', '')} {segment.get('window_title', '')}"
    return bool(CONSOLE_RE.search(text)) and not bool(STUDY_EVIDENCE_RE.search(text))


def file_operation(segment: dict) -> bool:
    text = f"{segment.get('app_name', '')} {segment.get('window_title', '')}"
    return bool(FILE_OPERATION_RE.search(text)) and not bool(STUDY_EVIDENCE_RE.search(text))


def apply_local_guard(segment: dict, result: SegmentResult) -> SegmentResult:
    """Downgrade obvious non-learning surfaces without guessing new facts."""
    if result.is_sensitive:
        return result
    pet_text = f"{segment.get('app_name', '')} {segment.get('window_title', '')}"
    if DESKTOP_PET_RE.search(pet_text):
        return replace(
            result,
            activity_type="other",
            focus_score=0,
            confidence=min(result.confidence, 0.40),
            engagement="away",
        )
    kind = local_media_kind(segment)
    if kind in {"entertainment", "social"}:
        evidence = result.evidence or ["窗口/应用命中本地娱乐识别规则"]
        summary = result.summary
        if result.activity_type != kind:
            summary = (
                "窗口/应用命中本地娱乐规则，画面以视频、游戏或社交内容为主。"
                if kind == "entertainment"
                else "窗口/应用命中本地社交规则，当前是聊天或社交信息流。"
            )
        return replace(
            result,
            activity_type=kind,
            focus_score=min(result.focus_score, 25 if kind == "entertainment" else 30),
            confidence=max(result.confidence, 0.82),
            engagement="passive",
            summary=summary,
            evidence=evidence,
        )
    if platform_console(segment):
        return replace(
            result,
            activity_type="other",
            focus_score=min(result.focus_score, 20),
            confidence=min(result.confidence, 0.45),
            engagement="passive",
        )
    if file_operation(segment) and result.activity_type == "study":
        return replace(
            result,
            activity_type="other",
            focus_score=min(result.focus_score, 25),
            confidence=min(result.confidence, 0.50),
        )
    return result
