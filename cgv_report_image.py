"""Dedicated, pixel-aligned CGV booking report image renderer."""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1000
PAD = 48
BG = "#101722"
CARD = "#18283A"
CARD_ALT = "#1D3045"
HEADER = "#20384D"
BORDER = "#38516B"
WHITE = "#F3F6FA"
MUTED = "#A9B9CC"
GREEN = "#9FE2C8"
GREEN_BG = "#145C49"
AMBER = "#FFD27A"
AMBER_BG = "#60451B"
RED = "#FF9A9A"
RED_BG = "#642B32"


def _font(size: int, bold: bool = False):
    local = Path(__file__).resolve().parent / ".cache" / "report-fonts"
    candidates = [
        local / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"),
        local / ("NanumGothicBold.ttf" if bold else "NanumGothic.ttf"),
        Path("/usr/share/fonts/opentype/noto") / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/nanum") / ("NanumGothicBold.ttf" if bold else "NanumGothic.ttf"),
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    raise RuntimeError("CGV 보고서 렌더링용 한글 폰트가 없습니다.")


def _fit(draw, value: str, face, max_width: int) -> str:
    value = str(value)
    if draw.textbbox((0, 0), value, font=face)[2] <= max_width:
        return value
    ellipsis = "…"
    while value and draw.textbbox((0, 0), value + ellipsis, font=face)[2] > max_width:
        value = value[:-1]
    return value + ellipsis


def render_cgv_png(
    output: Path,
    movie_name: str,
    status: str,
    show_date_label: str,
    checked_at: str,
    showtimes: list[dict] | None = None,
    nationwide_summary: str = "",
    message: str = "",
) -> Path:
    """Render all CGV states with one shared grid and fixed text anchors."""
    rows = list(showtimes or [])
    status_info = {
        "open": ("예매 가능", GREEN, GREEN_BG),
        "not_open": ("예매 미오픈", AMBER, AMBER_BG),
        "error": ("조회 오류", RED, RED_BG),
    }
    label, accent, accent_bg = status_info.get(status, ("상태 확인 필요", AMBER, AMBER_BG))

    title_font = _font(42, True)
    section_font = _font(30, True)
    body_font = _font(24)
    header_font = _font(20, True)
    meta_font = _font(18)
    small_font = _font(17)

    # Dynamic row heights are calculated before drawing, so long auditorium
    # names never collide with the seat-count column or the next row.
    probe = ImageDraw.Draw(Image.new("RGB", (WIDTH, 20), BG))
    screen_max_width = 350
    row_heights = []
    for item in rows:
        screen = str(item.get("screen") or "상영관 정보 없음")
        lines = 1 if probe.textbbox((0, 0), screen, font=body_font)[2] <= screen_max_width else 2
        row_heights.append(76 if lines == 1 else 94)

    top_y, top_h = 36, 218
    panel_y = top_y + top_h + 26
    table_y = panel_y + 150
    header_h = 68
    content_rows_h = sum(row_heights) + max(0, len(rows) - 1) * 8
    extra_h = 116 if rows else 100
    height = table_y + header_h + 18 + content_rows_h + extra_h

    image = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(image)

    def rounded(box, radius, fill, outline=None, width=1):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)

    def put(x, y, value, face, color, anchor="lm"):
        draw.text((x, y), str(value), font=face, fill=color, anchor=anchor)

    # Movie header.
    rounded((PAD, top_y, WIDTH - PAD, top_y + top_h), 24, CARD, BORDER, 2)
    put(PAD + 36, top_y + 44, "CGV 예매 현황 리포트", meta_font, MUTED)
    put(PAD + 36, top_y + 105, movie_name, title_font, WHITE)
    badge_w = 206
    rounded((PAD + 36, top_y + 146, PAD + 36 + badge_w, top_y + 198), 15, accent_bg)
    put(PAD + 36 + badge_w / 2, top_y + 172, label, body_font, accent, "mm")
    put(PAD + 36 + badge_w + 38, top_y + 172, f"조회 기준 {checked_at}", meta_font, MUTED)

    # Main schedule card.
    panel_bottom = height - 34
    rounded((PAD, panel_y, WIDTH - PAD, panel_bottom), 24, CARD, BORDER, 2)
    put(PAD + 36, panel_y + 42, "CGV 일산점", section_font, WHITE)
    put(PAD + 36, panel_y + 91, f"{show_date_label} · 상영 시간표", meta_font, MUTED)

    # Column positions are deliberately fixed and shared by header and every row.
    x_start = PAD + 58
    x_end = PAD + 270
    x_screen = PAD + 470
    x_seats = WIDTH - PAD - 58
    rounded((PAD + 28, table_y, WIDTH - PAD - 28, table_y + header_h), 14, HEADER)
    put(x_start, table_y + header_h / 2, "시작", header_font, MUTED)
    put(x_end, table_y + header_h / 2, "종료", header_font, MUTED)
    put(x_screen, table_y + header_h / 2, "상영관", header_font, MUTED)
    put(x_seats, table_y + header_h / 2, "잔여석", header_font, MUTED, "rm")

    y = table_y + header_h + 12
    if rows:
        for index, (item, row_h) in enumerate(zip(rows, row_heights)):
            rounded(
                (PAD + 28, y, WIDTH - PAD - 28, y + row_h),
                12,
                CARD_ALT if index % 2 == 0 else CARD,
            )
            center_y = y + row_h / 2
            put(x_start, center_y, item.get("start", "--:--"), body_font, WHITE)
            put(x_end, center_y, item.get("end", "--:--"), body_font, "#D4DFEC")
            screen = _fit(draw, item.get("screen", "상영관 정보 없음"), body_font, screen_max_width)
            put(x_screen, center_y, screen, body_font, WHITE)
            seats = f"{item.get('remaining_seats', 0)}/{item.get('total_seats', 0)}"
            put(x_seats, center_y, seats, body_font, GREEN, "rm")
            y += row_h + 8
    else:
        empty_message = message or (
            "해당 조회일에 CGV 일산점 상영정보가 없습니다."
            if status == "open" else "현재 확인된 상영정보가 없습니다."
        )
        put(PAD + 58, y + 30, empty_message, body_font, WHITE)
        y += 68

    if nationwide_summary:
        put(PAD + 28, panel_bottom - 54, _fit(draw, nationwide_summary, small_font, WIDTH - 2 * PAD - 56), small_font, MUTED)
    else:
        put(PAD + 28, panel_bottom - 54, "CGV 공식 예매 정보 기준 · 일산점 시간표 우선 표시", small_font, MUTED)

    image.save(output, format="PNG", optimize=True)
    return output
