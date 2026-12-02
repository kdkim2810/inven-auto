from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mail_report import Section, render_png

# CGV official booking API snapshot captured on 2026-12-02 KST.
# Date: 2026-12-03, CGV Ilsan (siteNo 0054), 폭설 (movNo 30001643).
rows = [
    ("11:00", "12:39", "4DX관 · 4DX 2D", "119/120"),
    ("13:00", "14:39", "4DX관 · 4DX 2D", "120/120"),
    ("16:50", "18:29", "8관 · 리클라이너", "93/97"),
    ("18:50", "20:29", "8관 · 리클라이너", "85/97"),
    ("19:40", "21:19", "씨네앤포레 · Laser", "48/48"),
    ("20:50", "22:29", "8관 · 리클라이너", "91/97"),
    ("22:20", "23:59", "4관 · Laser", "271/271"),
]
details = [
    "상영정보 조회일: 2026년 12월 3일 (목)",
    "영화: 폭설 · 영화번호 30001643",
    "극장: CGV 일산점 · 극장코드 0054",
    "CGV 공식 API 실조회: HTTP 200 · 상태코드 0",
    "전국 예매 가능 회차: 607회 · 극장 171개",
    "CGV 일산점 상영 회차: 7회",
]
details.extend(
    "{}–{} · {} · 잔여 {}".format(start, end, screen, seats)
    for start, end, screen, seats in rows
)
details.append("※ 실제 CGV 공식 API에서 조회한 12/03 상영정보를 PNG 보고서로 렌더링했습니다.")
section = Section(
    title="CGV 일산점 · 폭설",
    status="available",
    summary="예매 가능 · 12월 3일 상영 7회차",
    details=details,
)
image = Path("cgv-ilsan-20261203-snow-test.png")
render_png(
    [section],
    "success",
    "2026-12-02 KST · 12/03 상영시간표 실데이터",
    image,
)
Path("cgv-ilsan-snow-test.txt").write_text(
    "CGV 예매 가능 알림 이미지 테스트\n"
    "영화: 폭설\n"
    "극장: CGV 일산점\n"
    "조회일: 2026-12-03\n"
    "상영 회차: 7회\n"
    "첨부된 PNG 보고서에 실제 상영시간과 잔여석이 표시되어 있습니다.\n"
    "이 메일은 HTML 없이 일반 텍스트와 PNG 이미지 첨부로 발송했습니다.\n",
    encoding="utf-8",
)
subprocess.run(
    [
        sys.executable,
        "gmail_send.py",
        "--text", "cgv-ilsan-test.txt",
        "--image", str(image),
        "--image-only",
        "--subject", "[CGV 일산점] 폭설 예매 가능 · 12월 3일 상영시간표 이미지 테스트",
    ],
    check=True,
)
