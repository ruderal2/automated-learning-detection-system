from __future__ import annotations

from studytrace.services import recognition
from studytrace.services.prompts import SegmentResult


def _result(**kwargs):
    base = dict(
        activity_type="study", subject_raw="计算机", topic="API 密钥",
        focus_score=54, engagement="passive", confidence=0.52,
        summary="在 DeepSeek 开放平台查看 API Key。",
        evidence=["页面为 DeepSeek"], distractions=[], is_sensitive=False,
        suggested_subject="计算机",
    )
    base.update(kwargs)
    return SegmentResult(**base)


def test_api_console_is_downgraded():
    seg = {"app_name": "Edge", "window_title": "DeepSeek 开放平台 · 费用 · 用户中心"}
    result = recognition.apply_local_guard(seg, _result())
    assert result.activity_type == "other"
    assert result.confidence <= 0.45
    assert result.focus_score <= 20


def test_normal_course_is_not_downgraded():
    seg = {"app_name": "Chrome", "window_title": "线性代数 第5章 特征值 - YouTube"}
    result = recognition.apply_local_guard(seg, _result(activity_type="study", confidence=0.9))
    assert result.activity_type == "study"
    assert result.confidence == 0.9


def test_console_with_explicit_course_keeps_study():
    seg = {"app_name": "Chrome", "window_title": "DeepSeek 开放平台 API 教程 第 3 章"}
    result = recognition.apply_local_guard(seg, _result(activity_type="study", confidence=0.9))
    assert result.activity_type == "study"


def test_desktop_pet_is_never_study():
    seg = {"app_name": "electron", "window_title": "dsh-pet 桌宠（桌宠模式）"}
    result = recognition.apply_local_guard(seg, _result(activity_type="study", confidence=0.9))
    assert result.activity_type == "other"
    assert result.focus_score == 0
    assert result.confidence <= 0.40


def test_default_pet_rule_seeded(db):
    row = db.query_one("SELECT * FROM app_rules WHERE id='rule-desktoppet'")
    assert row is not None
    assert row["action"] == "pause"


def test_strong_entertainment_signals():
    assert recognition.local_media_kind({
        "app_name": "Chrome", "process_name": "chrome.exe", "window_title": "抖音 - 推荐"
    }) == "entertainment"
    assert recognition.local_media_kind({
        "app_name": "哔哩哔哩", "process_name": "chrome.exe", "window_title": "某番剧 第3集 - 哔哩哔哩"
    }) == "entertainment"
    assert recognition.local_media_kind({
        "app_name": "Steam", "process_name": "cs2.exe", "window_title": "Counter-Strike 2"
    }) == "entertainment"
    assert recognition.local_media_kind({
        "app_name": "WeChat", "process_name": "WeChat.exe", "window_title": "微信"
    }) == "social"
    assert recognition.local_media_kind({
        "app_name": "Chrome", "process_name": "chrome.exe",
        "window_title": "抖音 - Python 教程 第3讲"
    }) == ""
    assert recognition.local_media_kind({
        "app_name": "WeChat", "process_name": "WeChat.exe", "window_title": "微信读书"
    }) == ""


def test_video_platform_is_only_a_hint():
    bili = {"app_name": "Chrome", "process_name": "chrome.exe",
            "window_title": "哔哩哔哩 (゜-゜)つロ 干杯~-bilibili"}
    assert recognition.local_media_kind(bili) == ""
    assert recognition.entertainment_hint(bili)
    course = {"app_name": "Chrome", "process_name": "chrome.exe",
              "window_title": "Python 教程 - bilibili"}
    assert recognition.local_media_kind(course) == ""
    assert recognition.entertainment_hint(course)


def test_entertainment_guard_overrides_study():
    seg = {"app_name": "Steam", "process_name": "cs2.exe", "window_title": "Counter-Strike 2"}
    result = recognition.apply_local_guard(seg, _result(activity_type="study", confidence=0.9))
    assert result.activity_type == "entertainment"
    assert result.confidence >= 0.82
    assert result.focus_score <= 25
