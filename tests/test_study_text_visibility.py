"""Real rendering conditions for PDF paint auditing."""

import pymupdf

from crosstalk.study_text_visibility import PaintClass, document_trace, paint_class


def test_distinguishes_white_text_on_dark_and_light_backgrounds() -> None:
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.draw_rect(pymupdf.Rect(10, 24, 240, 70), color=None, fill=(0, 0, 0))
        page.insert_text((24, 45), "visible white", color=(1, 1, 1))
        page.insert_text((24, 95), "blank white", color=(1, 1, 1))
        page = pdf.new_page()
        page.insert_text((24, 45), "hidden OCR", render_mode=3)
        counts, rows = document_trace(pdf, ("visible white", "blank white", "hidden OCR"))
    assert counts == {
        "pages": 2,
        "trace-pages": 2,
        "white-paint": 1,
        "ignore-mode": 1,
        "nonpainting-only-pages": 1,
    }
    assert [row.paint for row in rows] == [PaintClass.WHITE, PaintClass.WHITE, PaintClass.IGNORE]
    assert [row.blank for row in rows] == [False, True, True]


def test_classifies_nonwhite_and_transparent_fill_separately() -> None:
    assert paint_class(0, 0, (0, 0, 0)) == PaintClass.TRANSPARENT
    assert paint_class(0, 1, (0, 0, 0)) == PaintClass.OTHER
    assert paint_class(3, 0, (1, 1, 1)) == PaintClass.IGNORE
