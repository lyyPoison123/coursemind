#!/usr/bin/env python3
"""Make the small lecture-15 slide deck used to exercise the attachment feature.

Requires python-pptx (already installed in .venv for the demo).
"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo" / "courseware" / "lecture-15-旋转体体积.pptx"


def add_title(prs, title: str, subtitle: str | None = None):
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = title
    if subtitle and len(slide.placeholders) > 1:
        slide.placeholders[1].text = subtitle
    return slide


def add_bullets(prs, title: str, bullets: list[str]):
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = title
    tf = slide.placeholders[1].text_frame
    tf.clear()
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = b
        p.level = 0
        for r in p.runs:
            r.font.size = Pt(22)
    return slide


def main() -> int:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    add_title(prs, "定积分的应用：旋转体体积", "高等数学 · 第15讲")
    add_bullets(prs, "先看图形", [
        "平面图形：y=f(x)、x=a、x=b 与 x 轴围成",
        "把这个图形绕 x 轴旋转一周 → 旋转体",
        "问题：它的体积怎么算？",
    ])
    add_bullets(prs, "圆盘法（微元法）", [
        "在 x 处取厚度为 dx 的小薄片",
        "旋转后近似看成半径为 f(x) 的圆盘",
        "小圆盘体积 ≈ π[f(x)]² dx",
    ])
    add_bullets(prs, "公式", [
        "绕 x 轴：V = π∫ₐᵇ [f(x)]² dx",
        "绕 y 轴：V = π∫꜀ᵈ [g(y)]² dy",
        "本质：分割 → 近似 → 求和 → 取极限",
    ])
    add_bullets(prs, "易错提醒", [
        "绕 y 轴时，圆盘半径是 x = g(y)，不是 f(x)",
        "口诀：先看旋转轴，再写半径；变量跟着旋转轴走",
    ])
    add_bullets(prs, "例题与作业", [
        "f(x)=x，a=0，b=1：V = π∫₀¹ x² dx = π/3",
        "与圆锥体积公式一致",
        "作业：教材第210页 第1、3、5题",
    ])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
