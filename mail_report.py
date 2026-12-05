"""Render a readable HTML/text email and a compact PNG dashboard from the daily report."""
from __future__ import annotations

import argparse
import html
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


WIDTH = 760
BG, NAVY, TEXT, MUTED, BORDER, WHITE, CARD = "#111827", "#0B1220", "#E5E7EB", "#AAB6C5", "#374151", "#F9FAFB", "#1F2937"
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
            "available": (GREEN, GREEN_BG, "예매 가능"),
            "warning": (AMBER, AMBER_BG, "확인 필요"),
            "pending": (BLUE, BLUE_BG, "적용 대기"),
            "paused": (AMBER, AMBER_BG, "일시 중지"),
            "failure": (RED, RED_BG, "실패"),
        }[self.status]


def font(size: int, bold: bool = False):
    from PIL import ImageFont
    # Use one Noto Sans CJK family for consistent Korean glyph shapes.
    # Keep Nanum Gothic as a fallback for environments without Noto.
    local = Path(__file__).resolve().parent / ".cache" / "report-fonts"
    candidates = [
        local / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"),
        local / ("NanumGothicBold.ttf" if bold else "NanumGothic.ttf"),
        Path("/usr/share/fonts/opentype/noto") / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/nanum") / ("NanumGothicBold.ttf" if bold else "NanumGothic.ttf"),
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    raise RuntimeError("한국어 표시용 글꼴이 없습니다. fonts-nanum 설치가 필요합니다.")


def plain(value: str) -> str:
    # Replace checkbox glyphs with Korean labels before rasterizing.
    value = value.replace("☒", "실패").replace("☑", "완료")
    value = value.replace("☐", "미완료").replace("□", "미완료")
    # Strip pictographs unsupported by the monochrome CJK font to prevent tofu squares.
    value = re.sub(r"[\U0001F000-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200D]", "", value)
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
        # Level-3 headings start automation cards. Most level-4 headings are
        # subsections, but the Happy review is an independent automation and
        # must be promoted to its own card rather than duplicated as Inven.
        if line.startswith("### ") or (line.startswith("#### ") and "해피대낙" in line):
            if title:
                result.append((title, lines))
            title = line[5:].strip() if line.startswith("#### ") else line[4:].strip()
            lines = []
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
            # Put EXP and level statistics first so they are visible near the
            # top of the Inven card, rather than buried after attendance details.
            exp_details = values(lines, (
                "현재 레벨:", "현재 경험치:", "다음 레벨까지:",
                "이번 자동화 획득 경험치:", "오늘 로그인·마블 누적:",
                "최근 3일 일평균:", "일평균 경험치:", "레벨업 예상:",
            ))
            # Read-only connection checks intentionally do not collect rewards,
            # spend currency, or mark notes as read. Do not display zero-filled
            # settlement defaults as if they were real daily totals.
            check_mode = "점검 모드" in text or "연결 검사 성공" in title
            activity_labels = (
                ("로그인:", "출석:", "마블:", "보상 쪽지:")
                if check_mode else
                ("로그인:", "출석:", "마블:", "주사위:", "순보상:",
                 "포인트 변동:", "처리 내용:", "보상 쪽지:",
                 "이니 정산:", "오늘 합계:")
            )
            activity_details = values(lines, activity_labels)
            details = exp_details + [x for x in activity_details if x not in exp_details]
            details += [x for x in clean if "시간 초과" in x and x not in details]
        elif "백업" in title or "wow" in title.lower():
            status = "warning" if any(x in text for x in ("확인 필요", "불일치", "확인 불가", "로그 없음")) else "success"
            summary = next((x for x in clean if "PC 백업" in x), "PC 백업 결과")
            details = values(lines, ("처리:", "검사:", "Drive 파일 대조:", "다음 조치:"))
        elif "cgv" in title.lower() or "CGV" in title:
            if "CGV 응답 확인 실패" in text or "오류 유형:" in text:
                # CGV is an external enrichment source. Its outage should be
                # visible as a warning without marking Inven/WoW/PoE tasks failed.
                status = "warning"
                summary = "CGV 조회 오류 · 예매 미오픈으로 간주하지 않음"
            elif "예매 등록" in text:
                status = "available"
                summary = next((x for x in clean if "예매 등록" in x), "CGV 예매 등록 확인")
            else:
                status = "warning"
                summary = next((x for x in clean if "상태:" in x), "상영 회차 미확인")
            details = clean[1:13]
        elif "해피대낙" in title:
            rows = []
            for line in lines:
                if not line.strip().startswith("|"):
                    continue
                cells = [plain(cell).strip() for cell in line.strip().strip("|").split("|")]
                if len(cells) >= 2 and cells[0] not in ("항목", "---") and cells[1] != "---":
                    rows.append((cells[0], cells[1]))
            result_value = next((value for key, value in rows if key == "결과"), "")
            if "❌" in result_value or "실패" in result_value:
                status = "failure"
            elif any(token in result_value for token in ("⚠️", "⏸", "확인 필요", "설정 대기", "결과 불명")):
                status = "warning"
            else:
                status = "success"
            summary = "후기 등록 및 포인트 적립 결과"
            details = [f"{key}: {value}" for key, value in rows
                       if key not in ("결과", "작성 문구", "확인 단계", "재시도")][:7]
        elif "poe" in title.lower() or "필터" in title:
            if any(x in text for x in ("시즌 오프", "자동 업데이트 일시 중지", "업데이트 일시 중지")):
                status = "paused"
            elif "PC 적용 및 파일 검증 완료" in text:
                status = "success"
            elif "PC 적용 확인 대기" in text or "적용 확인 대기" in text:
                status = "pending"
            elif any(x in text for x in ("확인 필요", "실패", "오류")):
                status = "warning"
            else:
                status = "pending"
            summary = next((x for x in clean if "상태:" in x or "클라우드 원본" in x), "필터 업데이트 상태")
            if status == "paused":
                details = values(lines, ("시즌 종료", "기존 PC 필터", "재개 방법:"))
            else:
                details = values(lines, ("원본 버전", "업데이트 확인 시각", "버전 비교", "실제 변경 파일", "규칙 변경", "변경 판정", "PC 적용", "PC 검증", "실제 교체 파일", "다음 확인"))
        else:
            status = "warning" if any(x in text for x in ("확인 필요", "실패", "오류")) else "success"
            summary = clean[0] if clean else "결과 확인"
            details = clean[1:7]
        detail_limit = 16 if ("인벤" in title or "출석" in title) else (12 if "CGV" in title else (10 if ("poe" in title.lower() or "필터" in title) else 7))
        sections.append(Section(title, status, summary, details[:detail_limit]))

    if not sections:
        sections = [Section("자동화 결과", "warning", "보고서 내용을 찾지 못했습니다.", ["원본 보고서를 확인하세요."])]
    # Pending and paused are informational PoE lifecycle states, not failures.
    # Only actionable warnings should change the overall report status.
    overall = "failure" if any(x.status == "failure" for x in sections) else (
        "warning" if any(x.status == "warning" for x in sections) else "success")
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


def save_optimized_png(image, output: Path):
    """Use an indexed PNG to reduce inline-mail transfer size."""
    from PIL import Image

    indexed = image.convert("RGB").quantize(
        colors=256,
        method=Image.Quantize.FASTOCTREE,
        dither=Image.Dither.FLOYDSTEINBERG,
    )
    indexed.save(output, format="PNG", optimize=True, compress_level=9)


def render_png(sections, overall, date_label, output: Path):
    from PIL import Image, ImageDraw

    width, pad = 760, 28
    inner = width - pad * 2
    title_font, section_font = font(27, True), font(19, True)
    body_font, small_font = font(15), font(14)
    tiny_font, badge_font = font(12, True), font(11, True)
    probe = ImageDraw.Draw(Image.new("RGB", (width, 100), BG))

    def lines_for(value, face, max_width):
        return wrap(probe, value, face, max_width)

    def line_height(value, face, max_width, leading):
        return max(1, len(lines_for(value, face, max_width))) * leading

    def short_title(section):
        title = section.title.lower()
        if "해피대낙" in section.title:
            return "해피대낙"
        if "CGV" in section.title:
            return "CGV 예매"
        if "인벤" in section.title or "출석" in section.title:
            return "인벤 출석·마블"
        if "백업" in section.title or "wow" in title:
            return "WoW 백업"
        if "poe" in title or "필터" in section.title:
            return "PoE 필터"
        return section.title

    # A three-column summary grid expands to additional rows when new automations are added.
    summary_cols = min(3, max(1, len(sections)))
    summary_rows = (len(sections) + summary_cols - 1) // summary_cols
    summary_gap = 10
    summary_cell_w = (inner - 40 - (summary_cols - 1) * summary_gap) // summary_cols
    summary_row_h = 62
    summary_h = 54 + summary_rows * summary_row_h + max(0, summary_rows - 1) * 8 + 18

    card_layouts = []
    for section in sections:
        badge_w = 94
        title_max = inner - 40 - badge_w - 18 - 18
        title_lines = lines_for(section.title, section_font, title_max)
        title_h = max(30, min(2, len(title_lines)) * 24)
        summary_lines = lines_for(section.summary, body_font, inner - 48)
        detail_limit = 16 if ("인벤" in section.title or "출석" in section.title) else (12 if "CGV" in section.title else 7)
        detail_lines = [
            lines_for(item, small_font, inner - 66)
            for item in section.details[:detail_limit]
        ]
        content_h = 16 + title_h + 13 + len(summary_lines) * 22 + 12
        content_h += sum(len(lines) * 21 + 8 for lines in detail_lines)
        card_layouts.append((max(142, content_h + 18), title_lines[:2], summary_lines, detail_lines))

    header_top, header_h = 22, 142
    summary_top = header_top + header_h + 14
    cards_top = summary_top + summary_h + 14
    cards_total = sum(layout[0] for layout in card_layouts) + max(0, len(card_layouts)-1) * 12
    footer_top = cards_top + cards_total + 14
    footer_h = 68
    total_h = footer_top + footer_h + 22

    image = Image.new("RGB", (width, total_h), BG)
    draw = ImageDraw.Draw(image)

    def rounded(box, radius, fill, outline=None):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline)

    def put(x, y, value, face, color, anchor=None):
        draw.text((x, y), value, font=face, fill=color, anchor=anchor)

    # Header: high-contrast title and a clearly separated overall status.
    rounded((pad, header_top, width-pad, header_top+header_h), 18, NAVY, BORDER)
    put(pad+22, header_top+18, "DAILY AUTOMATION REPORT", font(11, True), "#9FB8D8")
    put(pad+22, header_top+43, "자동화 작업 종합 보고", title_font, "#FFFFFF")
    put(pad+22, header_top+91, date_label, font(13), "#D1D9E6")
    overall_color, overall_bg, overall_label = {
        "success": (GREEN, GREEN_BG, "전체 정상"),
        "warning": (AMBER, AMBER_BG, "확인 필요"),
        "failure": (RED, RED_BG, "실패 발생"),
    }[overall]
    badge_w = 104
    rounded((width-pad-22-badge_w, header_top+18, width-pad-22, header_top+48), 9, overall_bg)
    put(width-pad-22-badge_w/2, header_top+33, overall_label, badge_font, overall_color, "mm")

    # Summary: every automation receives a tile; no section silently disappears after the third.
    rounded((pad, summary_top, width-pad, summary_top+summary_h), 16, CARD, BORDER)
    put(pad+20, summary_top+14, "오늘의 핵심 요약", font(17, True), "#F3F6FB")
    for index, section in enumerate(sections):
        row, col = divmod(index, summary_cols)
        x = pad+20 + col*(summary_cell_w+summary_gap)
        y = summary_top+44 + row*(summary_row_h+8)
        color, tint, status_label = section.palette
        rounded((x, y, x+summary_cell_w, y+summary_row_h), 10, tint)
        put(x+11, y+10, short_title(section), tiny_font, color)
        put(x+11, y+34, status_label, font(11, True), "#F3F6FB")

    # Detail cards: consistent title, status, summary and detail alignment.
    y = cards_top
    for index, (section, layout) in enumerate(zip(sections, card_layouts), 1):
        height, title_lines, summary_lines, detail_lines = layout
        color, tint, status_label = section.palette
        rounded((pad, y, width-pad, y+height), 16, CARD, BORDER)
        left, right = pad+20, width-pad-20
        # Use a fixed number column and vertical middle anchors so the number,
        # title (one or two lines), and status badge share the same visual center.
        put(left, y+28, f"{index:02d}", font(12, True), "#91A0B5", "lm")
        badge_w = 94
        title_x = left+20
        if len(title_lines) == 1:
            put(title_x, y+28, title_lines[0], section_font, "#F3F6FB", "lm")
        else:
            for line_no, line in enumerate(title_lines):
                put(title_x, y+16+line_no*24, line, section_font, "#F3F6FB", "lm")
        rounded((right-badge_w, y+14, right, y+42), 8, tint)
        put(right-badge_w/2, y+28, status_label, badge_font, color, "mm")

        yy = y + 16 + max(1, len(title_lines))*24 + 10
        for line in summary_lines:
            put(left, yy, line, body_font, "#E5EAF2")
            yy += 22
        draw.line((left, yy+1, right, yy+1), fill="#465367", width=1)
        yy += 13
        for lines in detail_lines:
            for line_no, line in enumerate(lines):
                prefix = "• " if line_no == 0 else "  "
                put(left+2, yy, prefix+line, small_font, "#C4CEDD")
                yy += 21
            yy += 8
        y += height + 12

    rounded((pad, footer_top, width-pad, footer_top+footer_h), 15, NAVY, BORDER)
    put(pad+20, footer_top+14, "상세 원인과 실행 로그는 메일 본문의 링크에서 확인할 수 있습니다.", font(12, True), "#E5EAF2")
    put(pad+20, footer_top+39, "작업 성공 여부와 Drive·PC 반영 검증은 별도로 판정합니다.", font(11), "#AFC0D6")
    save_optimized_png(image, output)
    print(f"Optimized report image: {output.stat().st_size:,} bytes")

def linkify(value: str) -> str:
    escaped = html.escape(value)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  lambda m: f'<a href="{html.escape(m.group(2), quote=True)}">{html.escape(m.group(1))}</a>',
                  escaped)


def render_html(sections, overall, issue_url, run_url, date_label):
    """Render the PNG once; keep HTML as a compact fallback, not a second report."""
    links = []
    if issue_url:
        links.append(
            f'<a href="{html.escape(issue_url, quote=True)}" style="color:#7DB4FF">장애 추적 Issue</a>'
        )
    if run_url:
        links.append(
            f'<a href="{html.escape(run_url, quote=True)}" style="color:#7DB4FF">오늘 실행 로그</a>'
        )
    link_html = " &nbsp;·&nbsp; ".join(links) if links else "상세 링크는 실행 기록에서 확인할 수 있습니다."
    fallback = (
        "자동화 보고서 이미지가 표시되지 않으면 아래 실행 로그에서 "
        "인벤 자동화·WoW 백업·PoE 필터의 상세 결과를 확인하세요."
    )
    return f'''<!doctype html><html lang="ko"><body style="margin:0;padding:16px 10px;background:#111827;font-family:'Noto Sans CJK KR','Noto Sans KR','Malgun Gothic',sans-serif;color:#E5E7EB">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#111827"><tr><td align="center">
<table role="presentation" width="760" cellpadding="0" cellspacing="0" style="max-width:760px;width:100%;background:#111827">
<tr><td style="padding:0">
<img src="cid:daily-report" alt="자동화 작업 종합 보고 이미지. 이미지가 보이지 않으면 아래 실행 로그를 확인하세요." width="760" style="display:block;width:100%;max-width:760px;height:auto;border:1px solid #374151;border-radius:14px">
</td></tr>
<tr><td style="padding:12px 4px 4px;color:#AAB6C5;font-size:13px;line-height:1.7">
{html.escape(fallback)}<br>{link_html}
</td></tr>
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

# Dashboard layout: prioritize level and EXP metrics in the Inven card.

# Trigger corrected level/EXP card render.

# Send only after the EXP panel has passed image inspection.
