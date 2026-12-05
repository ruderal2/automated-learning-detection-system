from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "assets" / "studytrace.ico"


def rounded(draw: ImageDraw.ImageDraw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def make(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = int(size * 0.045)
    rounded(d, (pad, pad, size - pad, size - pad), int(size * 0.26), "#1C2421")
    # subtle inset ring
    inset = pad + int(size * 0.035)
    d.rounded_rectangle((inset, inset, size - inset, size - inset), radius=int(size * 0.22),
                        outline=(255, 255, 255, 22), width=max(1, int(size * 0.004)))
    # book pages
    left = [
        (int(size * 0.20), int(size * 0.35)),
        (int(size * 0.48), int(size * 0.29)),
        (int(size * 0.48), int(size * 0.74)),
        (int(size * 0.20), int(size * 0.80)),
    ]
    right = [
        (int(size * 0.52), int(size * 0.29)),
        (int(size * 0.80), int(size * 0.35)),
        (int(size * 0.80), int(size * 0.80)),
        (int(size * 0.52), int(size * 0.74)),
    ]
    d.polygon(left, fill="#F4F1E7")
    d.polygon(right, fill="#F4F1E7")
    d.line([(int(size * 0.50), int(size * 0.30)), (int(size * 0.50), int(size * 0.75))], fill="#1C2421", width=max(2, int(size * 0.012)))
    # page marks
    for i in range(3):
        y = int(size * (0.43 + i * 0.075))
        w = int(size * (0.17 if i != 1 else 0.13))
        d.line([(int(size * 0.25), y), (int(size * 0.25) + w, y)], fill="#9AB8AD", width=max(2, int(size * 0.012)))
        d.line([(int(size * 0.57), y), (int(size * 0.57) + w, y)], fill="#9AB8AD", width=max(2, int(size * 0.012)))
    # bookmark
    d.polygon(
        [(int(size * 0.62), int(size * 0.30)), (int(size * 0.70), int(size * 0.30)),
         (int(size * 0.70), int(size * 0.44)), (int(size * 0.66), int(size * 0.40)),
         (int(size * 0.62), int(size * 0.44))],
        fill="#4D6BFE",
    )
    return img


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    master = make(1024)
    master.save(OUT, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    master.resize((256, 256), Image.Resampling.LANCZOS).save(OUT.with_name("studytrace.png"))
    print(OUT)


if __name__ == "__main__":
    main()
