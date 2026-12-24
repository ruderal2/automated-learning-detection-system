"""Optional on-device masking. No OCR strings are persisted."""

import asyncio
import re
from PIL import ImageDraw
from . import privacy


def sensitive(text):
    text = re.sub(r"\s+", "", text)
    return any(
        p.search(text)
        for p in (
            privacy.PHONE_RE,
            privacy.EMAIL_RE,
            privacy.BANK_RE,
            privacy.ID_RE,
            privacy.TOKEN_RE,
            privacy.SENSITIVE_TITLE_RE,
            privacy.LANDLINE_RE,
            re.compile(r"邮箱|手机号|联系电话|@|1[3-9]\d{9}"),
        )
    )


async def _mask(image):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import Buffer

    engine = OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        raise RuntimeError("Missing Windows OCR language")
    temp = image.convert("RGBA")
    cap = min(3000, OcrEngine.max_image_dimension)
    temp.thumbnail((cap, cap))
    w, h = temp.size
    data = Buffer(w * h * 4)
    data.length = data.capacity
    memoryview(data)[:] = temp.tobytes("raw", "BGRA")
    bitmap = SoftwareBitmap.create_copy_from_buffer(data, BitmapPixelFormat.BGRA8, w, h)
    try:
        result = await engine.recognize_async(bitmap)
        draw = ImageDraw.Draw(image)
        count = 0
        for line in result.lines:
            if not sensitive(line.text):
                continue
            boxes = [word.bounding_rect for word in line.words]
            if boxes:
                top = int(min(b.y for b in boxes) * image.height / h) - 6
                bottom = int(max(b.y + b.height for b in boxes) * image.height / h) + 6
                draw.rectangle((0, top, image.width, bottom), fill="#273934")
                count += 1
        return count
    finally:
        bitmap.close()
        temp.close()


def mask(image):
    return asyncio.run(asyncio.wait_for(_mask(image), 8))
