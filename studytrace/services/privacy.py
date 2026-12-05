from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# Text redaction is applied to window titles and any future OCR excerpts before
# they are written to logs or included in an observation pack. It is not a
# substitute for not capturing a sensitive window.
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]{2,}")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
LANDLINE_RE = re.compile(r"(?<!\d)0\d{2,3}-?\d{7,8}(?!\d)")
ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
BANK_RE = re.compile(r"(?<!\d)(?:\d[ -]?){16,19}(?!\d)")
TOKEN_RE = re.compile(
    r"(?i)(?:sk-[a-z0-9_\-]{8,}|gh[pousr]_[a-z0-9]{8,}|"
    r"(?:api[_-]?key|token|secret|password|passwd)\s*[:=]\s*\S+)"
)
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
HOST_RE = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?([a-z0-9][a-z0-9-]{1,62}(?:\.[a-z0-9-]{1,62})+\.[a-z]{2,})"
)

SENSITIVE_TITLE_RE = re.compile(
    r"(?i)(密码|password|passwd|验证码|otp|一次性代码|登录|sign\s*in|log\s*in|"
    r"银行卡|信用卡|支付|付款|转账|银行|网银|支付宝|微信支付|"
    r"身份证|护照|驾驶证|社保|公积金|私密|无痕|隐私浏览|"
    r"inprivate|incognito|private browsing|secret|token|api[ _-]?key|密钥|"
    r"恢复代码|助记词|seed phrase|wallet|钱包)"
)

DESKTOP_PET_RE = re.compile(
    r"(桌宠|桌面宠物|dsh-pet|desktop\s*pet|shimeji|live2d|bongo\s*cat|desktop\s*goose)",
    re.IGNORECASE,
)

CHAT_APPS = {
    "wechat.exe", "weixin.exe", "qq.exe", "telegram.exe", "discord.exe",
    "whatsapp.exe", "skype.exe", "dingtalk.exe", "feishu.exe", "lark.exe",
}


@dataclass
class PrivacyDecision:
    skip: bool = False
    local_only: bool = False
    is_private: bool = False
    reason: str = ""
    rule_id: str = ""
    rule_category: str = ""


@dataclass
class PrivacyPolicy:
    rules: list[dict[str, Any]] = field(default_factory=list)
    block_sensitive_titles: bool = True
    redact_titles: bool = True

    @classmethod
    def from_db(cls, db, block_sensitive_titles: bool = True, redact_titles: bool = True):
        return cls(db.rules(), block_sensitive_titles=block_sensitive_titles, redact_titles=redact_titles)

    def evaluate(self, window) -> PrivacyDecision:
        if window is None:
            return PrivacyDecision(skip=True, reason="no_window")
        if window.is_self:
            return PrivacyDecision(skip=True, reason="self_window")
        if window.is_desktop:
            return PrivacyDecision(skip=True, reason="desktop")
        proc = (window.process_name or "").lower()
        title = window.title or ""
        host = extract_host(title)

        for rule in self.rules:
            if not rule.get("enabled", 1):
                continue
            if not _match_rule(rule, proc, title, host):
                continue
            action = rule.get("action", "flag")
            category = rule.get("category", "other")
            if action == "pause":
                return PrivacyDecision(
                    skip=True,
                    is_private=True,
                    reason=f"rule:{rule.get('pattern', '')[:40]}",
                    rule_id=rule.get("id", ""),
                    rule_category=category,
                )
            if action == "flag":
                local_only = category in {"social", "security", "finance", "privacy"} or proc in CHAT_APPS
                return PrivacyDecision(
                    skip=False,
                    local_only=local_only,
                    is_private=local_only,
                    reason=f"flagged:{category}",
                    rule_id=rule.get("id", ""),
                    rule_category=category,
                )
            if action == "allow":
                return PrivacyDecision(is_private=False, reason="rule:allow", rule_id=rule.get("id", ""))

        if self.block_sensitive_titles and SENSITIVE_TITLE_RE.search(title):
            return PrivacyDecision(skip=True, is_private=True, reason="sensitive_title")
        if proc in CHAT_APPS:
            return PrivacyDecision(local_only=True, is_private=True, reason="chat_app_local_only")
        return PrivacyDecision()


def _match_rule(rule: dict[str, Any], proc: str, title: str, host: str) -> bool:
    match_type = rule.get("match_type", "app")
    pattern = str(rule.get("pattern", ""))
    haystack = {"app": proc, "title": title, "domain": host}.get(match_type, title)
    if not haystack:
        return False
    try:
        return re.search(pattern, haystack, re.IGNORECASE) is not None
    except re.error:
        return pattern.lower() in haystack.lower()


def extract_host(text: str) -> str:
    if not text:
        return ""
    m = HOST_RE.search(text)
    return m.group(1).lower() if m else ""


def redact_text(text: str, enabled: bool = True) -> str:
    if not text:
        return ""
    if not enabled:
        return text[:300]
    text = URL_RE.sub(lambda m: _url_redact(m.group(0)), text)
    text = TOKEN_RE.sub("[已隐藏]", text)
    text = EMAIL_RE.sub("[已隐藏]", text)
    text = ID_RE.sub("[已隐藏]", text)
    text = PHONE_RE.sub("[已隐藏]", text)
    text = LANDLINE_RE.sub("[已隐藏]", text)
    text = BANK_RE.sub("[已隐藏]", text)
    text = IP_RE.sub("[已隐藏]", text)
    return text[:300]


def _url_redact(url: str) -> str:
    try:
        from urllib.parse import urlsplit

        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.hostname or ''}"
    except Exception:
        return "[链接已隐藏]"


def sanitize_title(text: str, redact: bool = True) -> str:
    text = "".join(ch for ch in (text or "") if ch >= " " or ch == "\t")
    text = " ".join(text.split())
    if redact:
        text = redact_text(text, True)
    return text[:160]


def redact_observation_text(obj: Any, enabled: bool = True) -> Any:
    """Recursively redact text values before an observation pack is uploaded."""
    if not enabled:
        return obj
    if isinstance(obj, str):
        return redact_text(obj, True)
    if isinstance(obj, list):
        return [redact_observation_text(v, enabled) for v in obj]
    if isinstance(obj, dict):
        return {k: redact_observation_text(v, enabled) for k, v in obj.items()}
    return obj


def is_probably_pii(text: str) -> bool:
    return any(p.search(text or "") for p in (EMAIL_RE, PHONE_RE, ID_RE, BANK_RE, TOKEN_RE))
