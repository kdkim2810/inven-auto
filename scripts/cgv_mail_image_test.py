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
    "CGV 메일 디자인 및 본문 이미지 표시 테스트\\n"
    "영화: 폭설\\n극장: CGV 일산점\\n조회 대상일: 2026-12-03\\n"
    "아래 보고서 이미지는 디자인 검증용 저장 데이터이며 실시간 좌석 현황이 아닙니다.\\n",
    encoding="utf-8",
)
html_path = Path("cgv-ilsan-20261203-layout-test.html")
html_path.write_text(
    "<!doctype html><html lang='ko'><body style='margin:0;padding:16px 10px;background:#101722;color:#F3F6FA;font-family:Arial,sans-serif'>"
    "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='background:#101722'><tr><td align='center'>"
    "<table role='presentation' width='760' cellpadding='0' cellspacing='0' style='width:100%;max-width:760px'>"
    "<tr><td><img src='cid:daily-report' alt='CGV 예매 현황 리포트' width='760' style='display:block;width:100%;max-width:760px;height:auto;border:0'></td></tr>"
    "<tr><td style='padding:12px 4px;color:#A9B9CC;font-size:13px'>이미지가 표시되지 않으면 메일 앱에서 이미지 표시를 허용해 주세요.</td></tr>"
    "</table></td></tr></table></body></html>",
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
        "--html", str(html_path),
        "--subject", "[CGV 본문 이미지 테스트] 폭설 · 일산점 컬러 리포트",
    ],
    check=True,
    timeout=120,
)
print("CGV_LAYOUT_TEST_EMAIL_SENT", flush=True)
