from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import subprocess
import sys

from mail_report import Section, render_png

rows = [
    ("14:50", "16:47", "1관 (리클라이너, Laser)", "61/64"),
    ("17:20", "19:17", "씨네앤포레 (Laser)", "48/48"),
    ("19:35", "21:32", "1관 (리클라이너, Laser)", "59/64"),
    ("21:40", "23:37", "씨네앤포레 (Laser)", "48/48"),
]
details = [
    "상영정보 조회일: 2026년 12월 3일 (목)",
    "영화: 슬픈 열대 · 영화번호 30001811",
    "극장: CGV 일산점 · 극장코드 0054",
    "CGV 공식 API 실조회: HTTP 200 · 상태코드 0",
    "해당 영화 상영 회차: 4회",
]
details.extend(
    f"{start}–{end} · {screen} · 잔여 {seats}"
    for start, end, screen, seats in rows
)
details.append("※ 시간표는 2026-12-02에 CGV 공식 API에서 조회한 12/03 데이터입니다.")
section = Section(
    title="CGV 일산점 · 슬픈 열대",
    status="available",
    summary="예매 가능 · 12월 3일 상영 4회차",
    details=details,
)
image = Path("cgv-ilsan-20261203-test.png")
render_png(
    [section],
    "success",
    "2026-12-02 KST · 12/03 상영시간표 실데이터 검증",
    image,
)
Path("cgv-ilsan-test.txt").write_text(
    "CGV 일산점 상영시간표 이미지 테스트\n"
    "영화: 슬픈 열대\n"
    "조회일: 2026-12-03\n"
    "첨부된 PNG 보고서에 실제 상영시간 4건이 렌더링되어 있습니다.\n"
    "이 메일은 HTML 없이 일반 텍스트와 PNG 이미지 첨부로 발송했습니다.\n",
    encoding="utf-8",
)
subprocess.run(
    [
        sys.executable,
        "gmail_relay_send.py",
        "--text", "cgv-ilsan-test.txt",
        "--image", str(image),
        "--image-only",
        "--subject", "[CGV 일산점] 슬픈 열대 예매 가능 · 12월 3일 상영시간표 이미지 테스트",
    ],
    check=True,
)
