"""Genera assets/icon.ico (icono simple) con Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw

out = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
out.parent.mkdir(exist_ok=True)
img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, 248, 248), radius=56, fill=(31, 106, 165, 255))
d.polygon([(88, 70), (168, 70), (168, 130), (200, 130), (128, 205), (56, 130), (88, 130)], fill="white")
d.rectangle((70, 215, 186, 230), fill="white")
img.save(out, sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
img.save(out.with_name("icon.icns"))
print("Iconos creados en", out.parent)
