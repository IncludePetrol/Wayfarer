"""Draw packaging/wayfarer.ico, the icon Windows shows for the built executable.

The tray icon is drawn at runtime in whatever colour the commander's HUD is using,
which an .ico cannot be: the file has to exist before the app does. So this renders
the same chevrons in the stock Elite orange, at every size Windows asks for, and packs
them into one icon file.

    python tools/make_icon.py

The mark is defined in three places because each needs it in a different form, and all
three are laid out on the same 0-100 grid so they stay the same shape. Change one and
change the others:

  * assets/wayfarer-mark.svg          - vector original, and the logo built from it
  * this file                         - the .ico Windows shows on the executable
  * WayfarerApp._make_icon in app.py  - the tray icon, in the commander's HUD colour
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QBuffer, QByteArray, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap  # noqa: E402

# The stock HUD orange, matching ThemeSettings.custom_hex.
CHEVRON = QColor("#FF7100")
# Windows picks the nearest size and scales; supplying all of them avoids blurring.
SIZES = (16, 24, 32, 48, 64, 128, 256)

OUT = Path(__file__).resolve().parents[1] / "packaging" / "wayfarer.ico"


def render(size: int) -> QPixmap:
    """The chevron on transparency, sized so it reads at 16px as well as 256."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Everything is a fraction of the canvas so the shape is identical at every size.
    # A stroke thin enough to look elegant at 256 disappears at 16, so the weight is
    # proportional rather than fixed. Much heavier than this and the two arms meet at
    # the apex, turning the chevron into a solid triangle.
    pen = QPen(CHEVRON, size * 0.105)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    # Two stacked chevrons rather than the tray's one: a single one is just an arrow,
    # while the pair reads as onward motion, which is what the tool is for.
    for apex_y in (0.30, 0.56):
        path = QPainterPath()
        path.moveTo(QPointF(size * 0.20, size * (apex_y + 0.22)))
        path.lineTo(QPointF(size * 0.50, size * apex_y))
        path.lineTo(QPointF(size * 0.80, size * (apex_y + 0.22)))
        painter.drawPath(path)
    painter.end()
    return pixmap


def png_bytes(pixmap: QPixmap) -> bytes:
    # The QByteArray has to outlive the call: QBuffer writes into it by reference, so
    # handing it over as a temporary frees the storage while it is still being used.
    storage = QByteArray()
    buffer = QBuffer(storage)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    buffer.close()
    return bytes(storage)


def build_ico(images: list[tuple[int, bytes]]) -> bytes:
    """Pack PNGs into an .ico container.

    Windows has accepted PNG-compressed icon entries since Vista, so the frames go in
    as they came out of Qt rather than being re-encoded as bitmaps.
    """
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)

    entries = bytearray()
    payload = bytearray()
    for size, data in images:
        # 256 is stored as 0; the field is a single byte.
        entries += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,
            size if size < 256 else 0,
            0,      # palette colours: 0 for truecolour
            0,      # reserved
            1,      # colour planes
            32,     # bits per pixel
            len(data),
            offset,
        )
        payload += data
        offset += len(data)

    return bytes(header + entries + payload)


def main() -> int:
    # Held in a name: letting it be collected takes the paint device with it.
    app = QGuiApplication(sys.argv)
    images = [(size, png_bytes(render(size))) for size in SIZES]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(build_ico(images))
    print(f"wrote {OUT}  ({OUT.stat().st_size:,} bytes, {len(SIZES)} sizes)")

    preview = Path(__file__).resolve().parents[1] / "packaging" / "icon-preview.png"
    render(256).save(str(preview), "PNG")
    print(f"preview {preview}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
