"""Export the compiled Beamer deck to PowerPoint with native speaker notes."""

import re
from io import BytesIO
from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.util import Inches

PARTS = (
    "front",
    "01-duc",
    "02-manh-hung",
    "03-duc-hung",
    "04-quyen",
)


def braced_arguments(source, start, count):
    values = []
    end = start
    for _ in range(count):
        while end < len(source) and source[end].isspace():
            end += 1
        if source[end] != "{":
            raise ValueError(f"Expected a braced argument near {source[end : end + 45]!r}")
        start = end + 1
        end = start
        depth = 1
        while depth and end < len(source):
            char = source[end]
            if char == "\\" and source[end + 1 : end + 2] in {"{", "}"}:
                end += 2
                continue
            depth += (char == "{") - (char == "}")
            end += 1
        if depth:
            raise ValueError("Unclosed TeX argument")
        values.append(source[start : end - 1])
    return end, values


def read_notes(root):
    notes = []
    arities = {"owner": 1, "say": 1}
    for part in PARTS:
        source = (root / "parts" / f"{part}.tex").read_text(encoding="utf-8")
        speaker = ""
        offset = 0
        while match := re.search(r"\\(owner|say)\b", source[offset:]):
            macro = match[1]
            offset, values = braced_arguments(source, offset + match.end(), arities[macro])
            if macro == "owner":
                speaker = values[0]
                continue
            body = " ".join(values[-1].split())
            if not speaker or not body or "\\" in body:
                raise ValueError(f"{part}: speaker notes must be plain Vietnamese text")
            notes.append((speaker, body))
    return notes


def export(root):
    stem = "AIP491-G10-slides-final"
    notes = read_notes(root)
    deck = Presentation()
    deck.slide_width = Inches(40 / 3)
    deck.slide_height = Inches(7.5)
    with pymupdf.open(root / f"{stem}.pdf") as pdf:
        if len(pdf) != 50 or len(notes) != 50:
            raise ValueError("Expected exactly 50 slides and one speaker note per slide")
        for index, (page, (speaker, body)) in enumerate(zip(pdf, notes, strict=True), 1):
            expected = f"{index}/50"
            if not page.get_text().splitlines()[-1].strip().endswith(expected):
                raise ValueError(f"Page {index} must end with footer {expected}")
            scale_x = (1920 - 0.02) / page.rect.width
            scale_y = (1080 - 0.02) / page.rect.height
            pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale_x, scale_y), alpha=False)
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            slide.shapes.add_picture(
                BytesIO(pixels.tobytes("png")),
                0,
                0,
                width=deck.slide_width,
                height=deck.slide_height,
            )
            slide.notes_slide.notes_text_frame.text = f"{speaker}\n\n{body}"
    deck.core_properties.title = "AIP491 G10 · Capstone Project Defense"
    deck.core_properties.subject = "Day-ahead EV charging demand forecasting"
    deck.save(root / f"{stem}-Canva.pptx")


if __name__ == "__main__":
    export(Path(__file__).resolve().parent)
