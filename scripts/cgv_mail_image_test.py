"""Send a real PNG-only email using a fixed CGV layout test fixture.

The schedule rows below are a captured layout fixture, not a live CGV lookup.
The test validates rendering + Gmail MIME composition + delivery path.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cgv_report_image import render_cgv_png

rows = [
    {"start": "11:00", "end": "12:39", "screen": "4DX관 · 4DX 2D", "remaining_seats": 119, "total_seats": 120},
    {"start": "13:00", "end": "14:39", "screen": "4DX관 · 4DX 2D", "remaining_seats": 120, "total_seats": 120},
    {"start": "16:50", "end": "18:29", "screen": "8관 · 리클라이너", "remaining_seats": 93, "total_seats": 97},
    {"start": "18:50", "end": "20:29", "screen": "8관 · 리클라이너", "remaining_seats": 85, "total_seats": 97},
    {"start": "19:40", "end": "21:19", "screen": "씨네앤포레 · Laser", "remaining_seats": 48, "total_seats": 48},
    {"start": "20:50", "end": "22:29", "screen": "8관 · 리클라이너", "remaining_seats": 91, "total_seats": 97},
    {"start": "22:20", "end": "23:59", "screen": "4관 · Laser", "remaining_seats": 271, "total_seats": 271},
]

image = Path("cgv-ilsan-20261203-layout-test.png")
render_cgv_png(
    output=image,
    movie_name="폭설",
    status="open",
    show_date_label="2026년 12월 3일 (목요일)",
    checked_at="디자인 테스트 스냅샷 · 2026년 12월 2일",
    showtimes=rows,
    nationwide_summary="디자인 검증용 저장 데이터 · 실시간 좌석 현황 아님",
)

text_path = Path("cgv-ilsan-20261203-layout-test.txt")
text_path.write_text(
    "CGV 메일 디자인 및 첨부 발송 테스트\n"
    "영화: 폭설\n극장: CGV 일산점\n조회 대상일: 2026-12-03\n"
    "첨부 PNG는 정렬·가독성 및 PNG 첨부 발송 경로를 확인하기 위한 저장 데이터입니다.\n"
    "실시간 CGV 예매/잔여석 데이터로 사용하지 마세요.\n"
    "이 메일은 HTML 없이 일반 텍스트 본문과 PNG 파일 첨부로 발송했습니다.\n",
    encoding="utf-8",
)

sender = "gmail_relay_send.py" if (
    __import__("os").getenv("GMAIL_RELAY_URL", "").strip()
    and __import__("os").getenv("GMAIL_RELAY_TOKEN", "").strip()
) else "gmail_send.py"

subprocess.run(
    [
        sys.executable,
        sender,
        "--text", str(text_path),
        "--image", str(image),
        "--image-only",
        "--subject", "[CGV 디자인 테스트] 폭설 · 일산점 PNG 정렬 및 첨부 검증",
    ],
    check=True,
    timeout=120,
)
print("CGV_LAYOUT_TEST_EMAIL_SENT", flush=True)
