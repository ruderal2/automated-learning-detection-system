from __future__ import annotations

import json

from studytrace.services import images, privacy


def test_redaction_removes_pii():
    text = "联系 a@b.com 或 13800138000，token=sk-abcdefgh12345678，身份证 110101199001011234"
    cleaned = privacy.redact_text(text)
    assert "a@b.com" not in cleaned
    assert "13800138000" not in cleaned
    assert "sk-abcdefgh" not in cleaned
    assert "110101199001011234" not in cleaned
    assert "[已隐藏]" in cleaned


def test_host_extract_and_url_redaction():
    assert privacy.extract_host("标题 - https://www.youtube.com/watch?v=1") == "www.youtube.com"
    cleaned = privacy.redact_text("看 https://example.com/path?email=a@b.com 的课程")
    assert "a@b.com" not in cleaned
    assert cleaned.startswith("看 https://example.com")


class FakeWindow:
    def __init__(self, process="Code.exe", title="线性代数 - VS Code", self_=False, desktop=False):
        self.process_name = process
        self.title = title
        self.is_self = self_
        self.is_desktop = desktop


def test_policy_password_app_pauses():
    policy = privacy.PrivacyPolicy(rules=[
        {"match_type": "app", "pattern": "KeePass", "action": "pause", "category": "security", "enabled": 1}
    ])
    decision = policy.evaluate(FakeWindow(process="KeePass.exe"))
    assert decision.skip


def test_policy_chat_is_local_only():
    policy = privacy.PrivacyPolicy(rules=[])
    decision = policy.evaluate(FakeWindow(process="WeChat.exe", title="微信"))
    assert not decision.skip
    assert decision.local_only


def test_policy_own_window_skips():
    decision = privacy.PrivacyPolicy(rules=[]).evaluate(FakeWindow(self_=True))
    assert decision.skip


def test_dhash_similarity():
    from PIL import Image, ImageDraw

    a = Image.new("RGB", (320, 180), "white")
    b = Image.new("RGB", (320, 180), "white")
    c = Image.new("RGB", (320, 180), "white")
    ImageDraw.Draw(a).rectangle((10, 10, 100, 100), fill="black")
    ImageDraw.Draw(b).rectangle((12, 12, 102, 102), fill="black")
    ImageDraw.Draw(c).rectangle((200, 100, 310, 170), fill="black")
    da, db, dc = images.dhash(a), images.dhash(b), images.dhash(c)
    assert images.hamming(da, db) <= images.hamming(da, dc)


def test_keyframe_selection_avoids_duplicates():
    samples = [
        {"id": "1", "file_path": "a.jpg", "phash": "0000000000000000", "process_name": "a", "window_title": "t"},
        {"id": "2", "file_path": None, "phash": "0000000000000000", "process_name": "a", "window_title": "t"},
        {"id": "3", "file_path": "c.jpg", "phash": "ffffffffffffffff", "process_name": "b", "window_title": "u"},
    ]
    chosen = images.select_keyframes(samples, 3)
    assert chosen
    assert len({s["id"] for s, _ in chosen}) == len(chosen)
    assert all(s.get("file_path") for s, _ in chosen)


def test_mask_screen_regions():
    from PIL import Image

    img = Image.new("RGB", (400, 200), "white")
    img.paste((0, 0, 0), (180, 50, 280, 130))
    img.paste((255, 40, 40), (220, 80, 240, 100))
    before = img.tobytes()
    images.mask_screen_regions(img, (0, 0, 400, 200), [(180, 50, 280, 130)])
    assert img.tobytes() != before


def test_masks_blur_region(tmp_path):
    from PIL import Image

    src = tmp_path / "src.jpg"
    image = Image.new("RGB", (400, 200), "white")
    for x in range(10, 390):
        image.putpixel((x, 100), (0, 0, 0))
    image.save(src)
    out = images.prepare_keyframe(src, tmp_path / "out", "masked.jpg", max_edge=400, masks=[
        {"x": 0.1, "y": 0.3, "w": 0.4, "h": 0.4}
    ])
    assert out.path.exists()
    assert out.bytes > 0
