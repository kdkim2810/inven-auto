"""Render a readable HTML/text email and a compact PNG dashboard from the daily report."""
from __future__ import annotations

import argparse
import html
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

WIDTH = 760
BG, NAVY, TEXT, MUTED, BORDER, WHITE = "#111827", "#0B1220", "#E5E7EB", "#AAB6C5", "#374151", "#1F2937"
GREEN, GREEN_BG = "#4ADE80", "#15372E"
AMBER, AMBER_BG = "#FBBF24", "#3B2D16"
BLUE, BLUE_BG = "#7DB4FF", "#1B2E4B"
RED, RED_BG = "#F87171", "#3F2025"


@dataclass
class Section:
    title: str
    status: str
    summary: str
    details: list[str]

    @property
    def palette(self):
        return {
            "success": (GREEN, GREEN_BG, "정상 완료"),
            "warning": (AMBER, AMBER_BG, "확인 필요"),
            "pending": (BLUE, BLUE_BG, "적용 대기"),
            "failure": (RED, RED_BG, "실패"),
        }[self.status]


def font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf" if bold else "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    raise RuntimeError("한국어 표시용 글꼴이 없습니다. fonts-nanum 설치가 필요합니다.")


def plain(value: str) -> str:
    value = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", value)
    value = re.sub(chr(96) + r"([^" + chr(96) + r"]+)" + chr(96), r"\1", value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"\1", value)
    value = re.sub(r"^\s*[-*]\s+", "", value)
    value = value.replace("−", "-").replace("–", "-")
    return re.sub(r"\s+", " ", value).strip()


def split_sections(markdown: str):
    result, title, lines = [], "", []
    for line in markdown.splitlines():
        if line.startswith("### "):
            if title:
                result.append((title, lines))
            title, lines = line[4:].strip(), []
        elif title and not line.startswith("<!--"):
            lines.append(line)
    if title:
        result.append((title, lines))
    return result


def values(lines: Iterable[str], labels: tuple[str, ...]) -> list[str]:
    found = []
    for line in lines:
        value = plain(line)
        if value and any(label in value for label in labels) and value not in found:
            found.append(value)
    return found


def parse_report(markdown: str):
    sections = []
    for title, lines in split_sections(markdown):
        text = "\n".join(plain(line) for line in lines)
        clean = [plain(line) for line in lines if plain(line) and not set(plain(line)) <= {"-", "|", ":"}]
        if "인벤" in title or "출석" in title:
            status = "failure" if any(x in title for x in ("실패", "중단")) else "success"
            summary = "출석·마블 및 보상 내역"
            details = values(lines, ("로그인:", "출석:", "마블:", "주사위:", "순보상:", "포인트 변동:", "처리 내용:"))
            details += [x for x in clean if "시간 초과" in x and x not in details]
        elif "백업" in title or "wow" in title.lower():
            status = "warning" if any(x in text for x in ("확인 필요", "불일치", "확인 불가", "로그 없음")) else "success"
            summary = next((x for x in clean if "PC 백업" in x), "PC 백업 결과")
            details = values(lines, ("처리:", "검사:", "Drive 파일 대조:", "다음 조치:"))
        elif "poe" in title.lower() or "필터" in title:
            if "PC 적용 및 파일 검증 완료" in text:
                status = "success"
            elif "PC 적용 확인 대기" in text or "적용 확인 대기" in text:
                status = "pending"
            elif any(x in text for x in ("확인 필요", "실패", "오류")):
                status = "warning"
            else:
                status = "pending"
            summary = next((x for x in clean if "상태:" in x or "클라우드 원본" in x), "필터 업데이트 상태")
            details = values(lines, ("원본 버전", "업데이트 확인 시각", "버전 비교", "실제 변경 파일", "규칙 변경", "변경 판정", "PC 적용", "PC 검증", "실제 교체 파일", "다음 확인"))
        else:
            status = "warning" if any(x in text for x in ("확인 필요", "실패", "오류")) else "success"
            summary = clean[0] if clean else "결과 확인"
            details = clean[1:7]
        sections.append(Section(title, status, summary, details[:10] if ("poe" in title.lower() or "필터" in title) else details[:7]))

    if not sections:
        sections = [Section("자동화 결과", "warning", "보고서 내용을 찾지 못했습니다.", ["원본 보고서를 확인하세요."])]
    overall = "failure" if any(x.status == "failure" for x in sections) else (
        "warning" if any(x.status in ("warning", "pending") for x in sections) else "success")
    return sections, overall


def wrap(draw, value, face, width):
    """Wrap by words, then by characters for long Korean/URL-like tokens."""
    lines, current = [], ""
    for word in value.split():
        candidate = word if not current else current + " " + word
        if draw.textbbox((0, 0), candidate, font=face)[2] <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        chunk = ""
        for char in word:
            candidate = chunk + char
            if chunk and draw.textbbox((0, 0), candidate, font=face)[2] > width:
                lines.append(chunk)
                chunk = char
            else:
                chunk = candidate
        current = chunk
    if current:
        lines.append(current)
    return lines or [""]


def render_png(sections, overall, date_label, output: Path):
    # Match the HTML email's 760px content width to avoid horizontal clipping.
    width, pad = 760, 28
    inner = width - pad * 2
    title_font, section_font = font(27, True), font(18, True)
    body_font, small_font, tiny_font = font(15), font(13), font(12)
    probe = ImageDraw.Draw(Image.new("RGB", (width, 100), BG))

    def wrapped_height(value, face, max_width, line_height):
        return max(1, len(wrap(probe, value, face, max_width))) * line_height

    def card_height(section):
        detail_height = sum(wrapped_height(item, small_font, inner - 38, 20) + 7
                            for item in section.details)
        summary_height = wrapped_height(section.summary, body_font, inner - 30, 23)
        return max(156, 100 + summary_height + 14 + detail_height + 18)

    heights = [card_height(item) for item in sections]
    summary_h = 132
    total = 24 + 146 + 16 + summary_h + 16 + sum(heights) + max(0, len(heights)-1)*12 + 16 + 78 + 24
    image = Image.new("RGB", (width, total), BG)
    draw = ImageDraw.Draw(image)

    def rounded(box, radius, fill, outline=None):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline)

    def put(x, y, value, face, color, anchor=None):
        draw.text((x, y), value, font=face, fill=color, anchor=anchor)

    # Header: consistent 24px inset; badge aligned to the same right edge.
    rounded((pad, 24, width-pad, 170), 18, NAVY)
    put(pad+22, 43, "DAILY AUTOMATION REPORT", font(11, True), "#B9C9E2")
    put(pad+22, 67, "자동화 작업 종합 보고", title_font, WHITE)
    put(pad+22, 111, date_label, font(13), "#CBD6E5")
    overall_color, overall_bg, overall_label = {
        "success": (GREEN, GREEN_BG, "전체 정상"),
        "warning": (AMBER, AMBER_BG, "확인 필요"),
        "failure": (RED, RED_BG, "실패 발생"),
    }[overall]
    badge_w = 104
    rounded((width-pad-22-badge_w, 43, width-pad-22, 73), 9, overall_bg)
    put(width-pad-22-badge_w/2, 58, overall_label, font(12, True), overall_color, "mm")

    y = 186
    rounded((pad, y, width-pad, y+summary_h), 16, WHITE, BORDER)
    put(pad+20, y+16, "오늘의 핵심 요약", font(17, True), TEXT)
    gap, cell_w = 10, (inner - 40 - 2*10) // 3
    for index, section in enumerate(sections[:3]):
        x = pad+20 + index*(cell_w+gap)
        color, tint, status_label = section.palette
        rounded((x, y+52, x+cell_w, y+112), 10, tint)
        short_title = ("인벤 자동화" if "인벤" in section.title or "출석" in section.title
                       else "WoW 백업" if "백업" in section.title or "wow" in section.title.lower()
                       else "PoE 필터" if "poe" in section.title.lower() or "필터" in section.title
                       else section.title)
        put(x+10, y+61, short_title, font(11, True), color)
        put(x+10, y+84, status_label, font(11, True), TEXT)

    y += summary_h + 16
    for index, (section, height) in enumerate(zip(sections, heights), 1):
        color, tint, status_label = section.palette
        rounded((pad, y, width-pad, y+height), 16, WHITE, BORDER)
        left = pad+20
        right = width-pad-20
        put(left, y+17, f"{index:02d}", font(12, True), MUTED)
        title_x = left+32
        # Reserve a fixed right column for the badge; title wraps instead of colliding.
        badge_w = 94
        title_max = right-badge_w-12-title_x
        title_lines = wrap(draw, section.title, section_font, title_max)
        for line_no, line in enumerate(title_lines[:2]):
            put(title_x, y+14+line_no*22, line, section_font, TEXT)
        rounded((right-badge_w, y+14, right, y+42), 8, tint)
        put(right-badge_w/2, y+28, status_label, font(10, True), color, "mm")

        yy = y + 58 + max(0, len(title_lines[:2])-1)*22
        for line in wrap(draw, section.summary, body_font, inner-44):
            put(left, yy, line, body_font, TEXT)
            yy += 22
        draw.line((left, yy+2, right, yy+2), fill=BORDER, width=1)
        yy += 14
        for detail in section.details:
            for line in wrap(draw, detail, small_font, inner-58):
                put(left+4, yy, "• " + line, small_font, "#B8C4D5")
                yy += 20
            yy += 7
        y += height + 12

    footer_y = y if sections else 0
    rounded((pad, footer_y, width-pad, footer_y+78), 15, NAVY)
    put(pad+20, footer_y+17, "상세 원인과 실행 로그는 메일 본문의 링크에서 확인할 수 있습니다.", font(12, True), WHITE)
    put(pad+20, footer_y+43, "작업 성공과 Drive·PC 반영 검증은 별도로 판정합니다.", font(11), "#B9C9E2")
    image.save(output, format="PNG", optimize=True)

def linkify(value: str) -> str:
    escaped = html.escape(value)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  lambda m: f'<a href="{html.escape(m.group(2), quote=True)}">{html.escape(m.group(1))}</a>',
                  escaped)


def render_html(sections, overall, issue_url, run_url, date_label):
    label = {"success": "전체 정상", "warning": "확인 필요", "failure": "실패 발생"}[overall]
    overall_color, overall_bg, _ = {
        "success": (GREEN, GREEN_BG, "전체 정상"),
        "warning": (AMBER, AMBER_BG, "확인 필요"),
        "failure": (RED, RED_BG, "실패 발생"),
    }[overall]
    cards = []
    for index, section in enumerate(sections, 1):
        color, tint, status = section.palette
        items = "".join(
            f'<li style="margin:7px 0;color:#B8C4D5;line-height:1.6">{linkify(x)}</li>'
            for x in section.details
        )
        cards.append(
            f'<tr><td style="padding:0 0 14px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #374151;border-radius:14px;background:#1F2937"><tr><td style="padding:18px 20px"><table role="presentation" width="100%"><tr><td style="font-size:18px;font-weight:700;color:#E5E7EB">{index:02d}. {html.escape(section.title)}</td><td align="right"><span style="display:inline-block;padding:7px 11px;border-radius:8px;background:{tint};color:{color};font-size:13px;font-weight:700">{status}</span></td></tr></table><p style="margin:14px 0 8px;color:#D1D5DB;font-size:15px;line-height:1.6">{html.escape(section.summary)}</p><ul style="padding-left:20px;margin:8px 0 0">{items}</ul></td></tr></table></td></tr>'
        )
    links = []
    if issue_url:
        links.append(f'<a href="{html.escape(issue_url, quote=True)}" style="color:#7DB4FF">장애 추적 Issue</a>')
    if run_url:
        links.append(f'<a href="{html.escape(run_url, quote=True)}" style="color:#7DB4FF">오늘 실행 로그</a>')
    link_html = " &nbsp;·&nbsp; ".join(links) if links else "상세 링크는 실행 기록에서 확인할 수 있습니다."
    return f'''<!doctype html><html lang="ko"><body style="margin:0;padding:24px 10px;background:#111827;font-family:Arial,'Malgun Gothic',sans-serif;color:#E5E7EB">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#111827"><tr><td align="center">
<table role="presentation" width="760" cellpadding="0" cellspacing="0" style="max-width:760px;width:100%;background:#111827">
<tr><td style="padding:24px 28px;background:#0B1220;border:1px solid #374151;border-radius:18px;color:#fff">
<div style="font-size:12px;letter-spacing:1.4px;color:#B9C9E2;font-weight:700">DAILY AUTOMATION REPORT</div>
<div style="font-size:28px;font-weight:700;margin-top:12px;color:#F9FAFB">자동화 작업 종합 보고</div>
<div style="font-size:14px;color:#CBD6E5;margin-top:8px">{html.escape(date_label)}</div>
<div style="margin-top:18px"><span style="display:inline-block;padding:7px 12px;border-radius:8px;background:{overall_bg};color:{overall_color};font-size:13px;font-weight:700">{label}</span></div>
</td></tr>
<tr><td style="padding:16px 0 12px"><img src="cid:daily-report" alt="자동화 작업 요약 이미지" width="760" style="display:block;width:100%;max-width:760px;height:auto;border:1px solid #374151;border-radius:14px"></td></tr>
{''.join(cards)}
<tr><td style="padding:16px 4px 4px;color:#AAB6C5;font-size:13px;line-height:1.7">상세 기록: {link_html}<br>이미지가 표시되지 않아도 위의 상세 결과와 링크를 확인할 수 있습니다.</td></tr>
</table></td></tr></table></body></html>'''

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="notification-report.md")
    parser.add_argument("--output-dir", default="mail-preview")
    parser.add_argument("--issue-url", default=os.getenv("REPORT_ISSUE_URL"))
    parser.add_argument("--run-url", default=os.getenv("REPORT_RUN_URL"))
    parser.add_argument("--date-label", default=os.getenv("REPORT_DATE_LABEL", "일일 점검 결과"))
    args = parser.parse_args()
    source = Path(args.input)
    if not source.exists():
        raise SystemExit(f"보고서 파일을 찾지 못했습니다: {source}")
    markdown = source.read_text(encoding="utf-8")
    sections, overall = parse_report(markdown)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    render_png(sections, overall, args.date_label, output / "daily-report.png")
    (output / "daily-report.html").write_text(
        render_html(sections, overall, args.issue_url, args.run_url, args.date_label), encoding="utf-8")
    plain_text = markdown.rstrip() + "\n\n상세 기록:\n"
    if args.issue_url:
        plain_text += f"- 장애 추적 Issue: {args.issue_url}\n"
    if args.run_url:
        plain_text += f"- 오늘 실행 로그: {args.run_url}\n"
    (output / "daily-report.txt").write_text(plain_text, encoding="utf-8")
    print(f"메일 미리보기 생성 완료: {output}")


if __name__ == "__main__":
    main()
