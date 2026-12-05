"""28 O: a drawn signature for tests (a PNG data URL with a few strokes)."""
import base64
import io

from PIL import Image, ImageDraw


def drawing() -> str:
    img = Image.new("RGBA", (300, 100), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    d.line([(10, 70), (60, 20), (110, 80), (160, 25), (220, 75), (290, 30)], fill=(10, 10, 60, 255), width=5)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


SIG = drawing()
