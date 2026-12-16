"""Seeing the screen: screenshot + OCR turned into a numbered list of elements.

Numbering what is on screen lets even a small text-only model act reliably
("click element 12") instead of guessing pixel coordinates.
"""

from __future__ import annotations

import base64
import difflib
import io
from dataclasses import dataclass
from typing import Protocol

from PIL import Image


@dataclass
class Element:
    id: int
    text: str
    box: tuple[int, int, int, int]  # x1, y1, x2, y2 in screenshot pixels

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.box
        return (x1 + x2) // 2, (y1 + y2) // 2


class OcrEngine(Protocol):
    def read(self, image: Image.Image) -> list[tuple[tuple[int, int, int, int], str, float]]:
        """Return (box, text, confidence) for each piece of text found."""
        ...


class RapidOcr:
    """Offline OCR (ONNX models bundled with the pip package; no internet needed).

    Its default models read Latin script and Chinese. For other scripts on screen,
    see the README: the vision-model option covers them.
    """

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR  # imported lazily: it is slow to load
        self._engine = RapidOCR()

    def read(self, image):
        result, _ = self._engine(image.convert("RGB"))
        out = []
        for points, text, score in result or []:
            xs = [int(p[0]) for p in points]
            ys = [int(p[1]) for p in points]
            out.append(((min(xs), min(ys), max(xs), max(ys)), text, float(score)))
        return out


@dataclass
class Observation:
    image: Image.Image
    elements: list[Element]

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size

    def describe(self, limit: int = 200) -> str:
        w, h = self.size
        lines = [f"Screen {w}x{h}. Text visible on screen (id, text, position):"]
        for el in self.elements[:limit]:
            x, y = el.center
            lines.append(f'[{el.id}] "{el.text}" at ({x},{y})')
        if len(self.elements) > limit:
            lines.append(f"... {len(self.elements) - limit} more not shown")
        if not self.elements:
            lines.append("(no readable text found)")
        return "\n".join(lines)

    def get(self, element_id: int) -> Element | None:
        for el in self.elements:
            if el.id == element_id:
                return el
        return None

    def find_text(self, text: str) -> Element | None:
        """Best match for visible text: exact, then contained, then fuzzy."""
        want = text.strip().lower()
        if not want:
            return None
        for el in self.elements:
            if el.text.strip().lower() == want:
                return el
        contained = [el for el in self.elements if want in el.text.lower()]
        if contained:
            return min(contained, key=lambda el: len(el.text))
        best, best_score = None, 0.0
        for el in self.elements:
            score = difflib.SequenceMatcher(None, want, el.text.lower()).ratio()
            if score > best_score:
                best, best_score = el, score
        return best if best_score >= 0.75 else None

    def png_b64(self, max_side: int = 1280) -> str:
        img = self.image.convert("RGB")
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()


def observe(image: Image.Image, ocr: OcrEngine, min_confidence: float = 0.5) -> Observation:
    found = [(box, text.strip(), conf) for box, text, conf in ocr.read(image)
             if conf >= min_confidence and text.strip()]
    # Reading order: top to bottom, then left to right (rows of ~12px).
    found.sort(key=lambda f: (f[0][1] // 12, f[0][0]))
    elements = [Element(i + 1, text, box) for i, (box, text, _) in enumerate(found)]
    return Observation(image=image, elements=elements)
