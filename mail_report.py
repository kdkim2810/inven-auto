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

WIDTH = 1200
BG, NAVY, TEXT, MUTED, BORDER, WHITE = "#F3F6FA", "#17243A", "#1F2A3A", "#68778C", "#E2E8F0", "#FFFFFF"
GREEN, GREEN_BG = "#16845B", "#E8F6EF"
AMBER, AMBER_BG = "#A96808", "#FFF4DF"
BLUE, BLUE_BG = "#3268B2", "#EAF1FC"
RED, RED_BG = "#B54747", "#FCECEC"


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
            details = values(lines, ("원본 버전", "이번 업데이트", "PC 적용", "PC 파일", "PC 검증", "다음 확인"))
        else:
            status = "warning" if any(x in text for x in ("확인 필요", "실패", "오류")) else "success"
            summary = clean[0] if clean else "결과 확인"
            details = clean[1:7]
        sections.append(Section(title, status, summary, details[:7]))

    if not sections:
        sections = [Section("자동화 결과", "warning", "보고서 내용을 찾지 못했습니다.", ["원본 보고서를 확인하세요."])]
    overall = "failure" if any(x.status == "failure" for x in sections) else (
        "warning" if any(x.status in ("warning", "pending") for x in sections) else "success")
    return sections, overall


def wrap(draw, value, face, width):
    words, lines, current = value.split(), [], ""
    for word in words:
        candidate = word if not current else current + " " + word
        if draw.textbbox((0, 0), candidate, font=face)[2] <= width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def render_png(sections, overall, date_label, output: Path):
    regular, small, medium = font(21), font(17), font(24, True)
    heading, label = font(40, True), font(17, True)
    probe = ImageDraw.Draw(Image.new("RGB", (WIDTH, 100), WHITE))

    def card_height(section):
        return max(210, 148 + sum(max(1, len(wrap(probe, item, small, 1000))) * 29 + 8 for item in section.details))

    heights = [card_height(item) for item in sections]
    total = 40 + 230 + 24 + 155 + 24 + sum(heights) + 30 + 100
    image = Image.new("RGB", (WIDTH, total), BG)
    draw = ImageDraw.Draw(image)

    def rounded(box, radius, fill, outline=None):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline)

    def put(x, y, value, face, color, anchor=None):
        draw.text((x, y), value, font=face, fill=color, anchor=anchor)

    rounded((40, 40, WIDTH - 40, 270), 26, NAVY)
    put(78, 72, "DAILY AUTOMATION REPORT", font(18, True), "#B9C9E2")
    put(78, 112, "자동화 작업 종합 보고", heading, WHITE)
    put(78, 178, date_label, font(20), "#CBD6E5")
    overall_color, overall_bg, overall_label = {
        "success": (GREEN, GREEN_BG, "전체 정상"),
        "warning": (AMBER, AMBER_BG, "확인 필요"),
        "failure": (RED, RED_BG, "실패 발생"),
    }[overall]
    rounded((850, 82, 1118, 132), 14, overall_bg)
    put(984, 106, overall_label, font(20, True), overall_color, "mm")

    y = 294
    rounded((40, y, WIDTH - 40, y + 155), 22, WHITE, BORDER)
    put(76, y + 24, "오늘의 핵심 요약", medium, TEXT)
    gap, cell_w = 16, (WIDTH - 152 - 32) // 3
    for index, section in enumerate(sections[:3]):
        x = 76 + index * (cell_w + gap)
        color, tint, status_label = section.palette
        rounded((x, y + 76, x + cell_w, y + 136), 13, tint)
        put(x + 15, y + 85, section.title[:26], label, color)
        short = status_label + " · " + section.summary
        put(x + 15, y + 111, wrap(draw, short, small, cell_w - 30)[0][:46], font(15), TEXT)

    y += 180
    for index, (section, height) in enumerate(zip(sections, heights), 1):
        color, tint, status_label = section.palette
        rounded((40, y, WIDTH - 40, y + height), 22, WHITE, BORDER)
        put(76, y + 26, f"{index:02d}", font(18, True), MUTED)
        put(132, y + 20, section.title[:42], medium, TEXT)
        rounded((900, y + 18, 1118, y + 60), 12, tint)
        put(1009, y + 29, status_label, label, color, "mm")
        yy = y + 78
        for line in wrap(draw, section.summary, regular, 1000)[:2]:
            put(76, yy, line, regular, TEXT)
            yy += 31
        draw.line((76, yy + 3, 1118, yy + 3), fill=BORDER, width=2)
        yy += 20
        for detail in section.details:
            for line in wrap(draw, detail, small, 1000)[:3]:
                put(82, yy, "• " + line, small, MUTED)
                yy += 29
            yy += 7
        y += height + 18

    rounded((40, y, WIDTH - 40, y + 100), 20, NAVY)
    put(76, y + 22, "상세 원인과 실행 로그는 메일 본문의 링크에서 확인할 수 있습니다.", font(18, True), WHITE)
    put(76, y + 59, "작업 성공과 Drive·PC 반영 검증은 별도로 판정합니다.", font(16), "#B9C9E2")
    image.save(output, format="PNG", optimize=True)


def linkify(value: str) -> str:
    escaped = html.escape(value)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  lambda m: f'<a href="{html.escape(m.group(2), quote=True)}">{html.escape(m.group(1))}</a>',
                  escaped)


def render_html(sections, overall, issue_url, run_url, date_label):
    label = {"success": "전체 정상", "warning": "확인 필요", "failure": "실패 발생"}[overall]
    cards = []
    for index, section in enumerate(sections, 1):
        color, tint, status = section.palette
        items = "".join(f'<li style="margin:7px 0;color:#526174;line-height:1.55">{linkify(x)}</li>' for x in section.details)
        cards.append(
            f'<tr><td style="padding:0 0 14px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #e2e8f0;border-radius:14px;background:#fff"><tr><td style="padding:18px 20px"><table role="presentation" width="100%"><tr><td style="font-size:18px;font-weight:700;color:#1f2a3a">{index:02d}. {html.escape(section.title)}</td><td align="right"><span style="display:inline-block;padding:7px 11px;border-radius:8px;background:{tint};color:{color};font-size:13px;font-weight:700">{status}</span></td></tr></table><p style="margin:14px 0 8px;color:#263449;font-size:15px;line-height:1.6">{html.escape(section.summary)}</p><ul style="padding-left:20px;margin:8px 0 0">{items}</ul></td></tr></table></td></tr>'
        )
    links = []
    if issue_url:
        links.append(f'<a href="{html.escape(issue_url, quote=True)}" style="color:#3268b2">장애 추적 Issue</a>')
    if run_url:
        links.append(f'<a href="{html.escape(run_url, quote=True)}" style="color:#3268b2">오늘 실행 로그</a>')
    link_html = " &nbsp;·&nbsp; ".join(links) if links else "상세 링크는 실행 기록에서 확인할 수 있습니다."
    return f'''<!doctype html><html lang="ko"><body style="margin:0;padding:24px 10px;background:#f3f6fa;font-family:Arial,'Malgun Gothic',sans-serif;color:#1f2a3a">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="760" cellpadding="0" cellspacing="0" style="max-width:760px;width:100%">
<tr><td style="padding:24px 28px;background:#17243a;border-radius:18px;color:#fff">
<div style="font-size:12px;letter-spacing:1.4px;color:#b9c9e2;font-weight:700">DAILY AUTOMATION REPORT</div>
<div style="font-size:28px;font-weight:700;margin-top:12px">자동화 작업 종합 보고</div>
<div style="font-size:14px;color:#cbd6e5;margin-top:8px">{html.escape(date_label)}</div>
<div style="margin-top:18px"><span style="display:inline-block;padding:7px 12px;border-radius:8px;background:#fff4df;color:#a96808;font-size:13px;font-weight:700">{label}</span></div>
</td></tr>
<tr><td style="padding:16px 0 12px"><img src="cid:daily-report" alt="자동화 작업 요약 이미지" width="760" style="display:block;width:100%;max-width:760px;height:auto;border:0;border-radius:14px"></td></tr>
{''.join(cards)}
<tr><td style="padding:16px 4px 4px;color:#68778c;font-size:13px;line-height:1.7">상세 기록: {link_html}<br>이미지가 표시되지 않아도 위의 상세 결과와 링크를 확인할 수 있습니다.</td></tr>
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
