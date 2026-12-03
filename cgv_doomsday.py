"""CGV Ilsan movie booking monitor using a public timetable relay."""
from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from mail_report import Section, render_html
from cgv_report_image import render_cgv_png

BOOKING_PAGE = "https://cgv.co.kr/cnm/movieBook/movie"
MOVIE_PAGE = "https://cgv.co.kr/cnm/cgvChart/movieChart/30001943"
API_BASE = "https://cgv.co.kr/api/v1/booking"
PUBLIC_RELAY_BASE = "https://mcp.aka.page/api/cgv/timetable"
COMPANY_CODE = "A420"
MOVIE_NO = os.getenv("CGV_MOVIE_NO", "30001943").strip()
MOVIE_NAME = os.getenv("CGV_MOVIE_NAME", "어벤져스-둠스데이").strip()
RELEASE_DATE = os.getenv("CGV_RELEASE_DATE", "2026년 12월 16일").strip()
SHOW_DATE = os.getenv("CGV_SHOW_DATE", "20261216").strip()
MOVIE_PAGE = f"https://cgv.co.kr/cnm/cgvChart/movieChart/{MOVIE_NO}"
KST = ZoneInfo("Asia/Seoul")


class CgvCheckError(RuntimeError):
    """CGV returned an unusable response; never treat this as 'not open'."""


def now_kst() -> datetime:
    return datetime.now(KST)


def summarize_regions(regions: list[dict]) -> dict:
    """Interpret CGV's movie-filtered region response without guessing."""
    if not isinstance(regions, list) or not regions:
        raise CgvCheckError("CGV 지역별 예매 응답이 비어 있거나 형식이 변경되었습니다.")

    active_regions = []
    total_schedules = 0
    all_theaters = []
    seen_sites = set()

    for region in regions:
        if not isinstance(region, dict):
            raise CgvCheckError("CGV 지역 데이터 형식이 예상과 다릅니다.")

        try:
            schedule_count = int(region.get("schdCnt") or 0)
        except (TypeError, ValueError) as exc:
            raise CgvCheckError("CGV 회차 집계 값을 해석할 수 없습니다.") from exc

        site_list = region.get("siteList") or []
        if not isinstance(site_list, list):
            raise CgvCheckError("CGV 극장 목록 형식이 예상과 다릅니다.")

        theaters = []
        for site in site_list:
            if not isinstance(site, dict):
                continue
            site_no = str(site.get("siteNo") or "").strip()
            site_name = str(site.get("siteNm") or "").strip()
            if not site_no or not site_name:
                continue
            theaters.append({"site_no": site_no, "name": site_name})
            if site_no not in seen_sites:
                seen_sites.add(site_no)
                all_theaters.append(site_name)

        if schedule_count > 0 or theaters:
            active_regions.append({
                "name": str(region.get("regnGrpNm") or "지역명 확인 불가"),
                "schedule_count": schedule_count,
                "theaters": theaters,
            })
            total_schedules += schedule_count

    return {
        "is_open": total_schedules > 0,
        "schedule_count": total_schedules,
        "theater_count": len(seen_sites),
        "theaters": all_theaters,
        "regions": active_regions,
    }


def fetch_cgv_json_via_browser(url: str) -> dict:
    """Retry the public API from CGV’s actual cinema booking page context."""
    from playwright.sync_api import sync_playwright

    import shutil

    with sync_playwright() as playwright:
        # GitHub-hosted Ubuntu images include Google Chrome stable. Prefer it
        # over Playwright's Chromium build, matching the known-good CGV watcher.
        chrome_path = (
            shutil.which("google-chrome-stable")
            or shutil.which("google-chrome")
            or shutil.which("chromium")
        )
        launch_options = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-dev-shm-usage"],
        }
        if chrome_path:
            launch_options["executable_path"] = chrome_path
        browser = playwright.chromium.launch(**launch_options)
        try:
            print(
                "CGV browser transport:",
                chrome_path or "Playwright Chromium",
                browser.version,
            )
            # Derive the UA from the actual browser binary, never a stale fixed version.
            ua = (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                f"Chrome/{browser.version} Safari/537.36"
            )
            context = browser.new_context(
                locale="ko-KR",
                timezone_id="Asia/Seoul",
                user_agent=ua,
                viewport={"width": 1365, "height": 900},
            )
            page = context.new_page()
            navigation = page.goto(
                "https://cgv.co.kr/cnm/movieBook/cinema",
                wait_until="domcontentloaded",
                timeout=45000,
            )
            page_title = page.title()
            print(
                "CGV booking page navigation:",
                navigation.status if navigation else "no response",
                page.url,
                page_title,
            )
            if not navigation or navigation.status != 200 or "CGV" not in page_title:
                raise CgvCheckError(
                    f"CGV 예매 페이지 자체가 정상 로드되지 않았습니다 (HTTP {navigation.status if navigation else 'N/A'})."
                )
            # Let the booking app finish its initial client-side setup and
            # first-party cookie initialization before its read-only API call.
            page.wait_for_timeout(1500)
            result = page.evaluate(
                """async (url) => {
                    const response = await fetch(url, {
                        method: "GET",
                        credentials: "include",
                        headers: {
                            "Accept": "application/json",
                            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8"
                        }
                    });
                    const raw = await response.text();
                    let body = null;
                    try { body = JSON.parse(raw); } catch (_) {}
                    return {
                        httpStatus: response.status,
                        body,
                        preview: raw.slice(0, 300)
                    };
                }""",
                url,
            )
            return result
        finally:
            browser.close()


def _fetch_with_curl_cffi(url: str) -> dict:
    """Call CGV with a real Chrome-compatible TLS/HTTP fingerprint."""
    from curl_cffi import requests as curl_requests

    headers = {
        "Accept": "application/json",
        "Accept-Language": "ko-KR",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/140.0.0.0 Safari/537.36"
        ),
    }
    if "searchMovScnInfo" in url:
        headers.update({
            "Origin": "https://cgv.co.kr",
            "Referer": "https://cgv.co.kr/cnm/movieBook/cinema",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
        })
    # Match the known-good CGV watcher transport exactly: direct API GET,
    # one persistent curl_cffi Chrome-impersonated session, no homepage probe.
    with curl_requests.Session(impersonate="chrome") as session:
        response = session.get(url, headers=headers, timeout=25)
        try:
            body = response.json()
        except Exception:
            body = None
        return {
            "httpStatus": response.status_code,
            "body": body,
            "preview": response.text[:300],
        }


def _fetch_with_node(url: str) -> dict:
    """Use Node's native Undici fetch; CGV currently blocks curl TLS fingerprints."""
    script = Path(__file__).resolve().parent / "scripts" / "cgv_fetch.mjs"
    completed = subprocess.run(
        ["node", str(script), url],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=55,
    )
    try:
        result = json.loads(completed.stdout)
    except Exception as exc:
        raise CgvCheckError("CGV Node transport returned invalid JSON.") from exc
    if not isinstance(result, dict):
        raise CgvCheckError("CGV Node transport returned an invalid response.")
    return result


def fetch_cgv_json(endpoint: str, params: dict) -> list:
    """Call CGV's public read-only API using Node's native TLS/HTTP transport."""
    query = urlencode(params)
    if endpoint == "searchRegnList":
        url = f"https://api.cgv.co.kr/cnm/atkt/{endpoint}?{query}"
    elif endpoint == "searchMovScnInfo":
        url = f"{API_BASE}/{endpoint}?{query}"
    else:
        url = f"{API_BASE}/{endpoint}?{query}"

    try:
        result = _fetch_with_node(url)
    except Exception as node_exc:
        print(f"CGV signed Node transport failed: {type(node_exc).__name__}: {node_exc}")
        try:
            result = _fetch_with_curl_cffi(url)
        except Exception as exc:
            result = {"error": f"{type(exc).__name__}: {exc}"}

    if not isinstance(result, dict):
        raise CgvCheckError("CGV 응답을 읽지 못했습니다.")

    # A 403 can be caused by transport fingerprint filtering. Retry the
    # exact same read-only endpoint in a first-party Chromium page context.
    if result.get("httpStatus") == 403:
        try:
            browser_result = fetch_cgv_json_via_browser(url)
            if isinstance(browser_result, dict) and browser_result.get("httpStatus") == 200:
                result = browser_result
            else:
                browser_status = (
                    browser_result.get("httpStatus", "응답 없음")
                    if isinstance(browser_result, dict) else "응답 형식 오류"
                )
                if isinstance(browser_result, dict):
                    print(
                        "CGV browser response preview:",
                        str(browser_result.get("preview", ""))[:240],
                    )
                raise CgvCheckError(
                    f"CGV Chrome TLS 요청 및 브라우저 재조회가 모두 실패했습니다 (HTTP {browser_status})."
                )
        except CgvCheckError:
            raise
        except Exception as exc:
            raise CgvCheckError(
                f"CGV Chrome TLS 요청 HTTP 403 및 브라우저 재시도 실패 ({type(exc).__name__})."
            ) from exc

    if result.get("httpStatus") != 200:
        print("CGV primary response preview:", str(result.get("preview", ""))[:240])
        detail = result.get("httpStatus", result.get("error", "응답 없음"))
        raise CgvCheckError(f"CGV 예매 조회 HTTP 오류 ({detail}).")
    body = result.get("body")
    if not isinstance(body, dict):
        raise CgvCheckError("CGV 응답이 JSON 형식이 아닙니다.")
    if body.get("statusCode") != 0:
        code = body.get("statusCode", "알 수 없음")
        raise CgvCheckError(f"CGV 예매 조회 오류 코드: {code}.")
    data = body.get("data")
    if not isinstance(data, list):
        raise CgvCheckError("CGV 예매 조회 데이터 형식이 변경되었습니다.")
    return data


POPULAR_BRANCHES = [
    {"name": "용산아이파크몰", "theater_code": "0013", "annual_visitors": "1위 · 303만명", "short_name": "용산"},
    {"name": "영등포타임스퀘어", "theater_code": "0059", "annual_visitors": "2위 · 139만명", "short_name": "영등포"},
    {"name": "왕십리", "theater_code": "0074", "annual_visitors": "3위 · 93만명", "short_name": "왕십리"},
]


def fetch_branch_showtimes(movie_no: str, show_date: str = SHOW_DATE, theater_code: str = "0054") -> list[dict]:
    """Fetch a branch timetable with bounded retries for transient relay failures."""
    try:
        target = datetime.strptime(show_date, "%Y%m%d").date()
    except ValueError as exc:
        raise CgvCheckError("CGV_SHOW_DATE는 YYYYMMDD 형식이어야 합니다.") from exc

    query = urlencode({
        "playDate": target.strftime("%Y%m%d"),
        "theaterCode": str(theater_code),
        "limit": "100",
        "timeoutMs": "20000",
    })
    request = Request(
        f"{PUBLIC_RELAY_BASE}?{query}",
        headers={"Accept": "application/json", "User-Agent": "inven-auto-cgv-monitor/1.0"},
    )
    retry_delays = (0, 2, 5)
    last_error = None

    for attempt, delay in enumerate(retry_delays, start=1):
        if delay:
            time.sleep(delay)
        try:
            with urlopen(request, timeout=25) as response:
                if getattr(response, "status", 200) != 200:
                    raise CgvCheckError(f"CGV 시간표 중계 HTTP {response.status}")
                payload = json.load(response)

            if not isinstance(payload, dict) or payload.get("success") is not True:
                error = payload.get("error", {}) if isinstance(payload, dict) else {}
                code = error.get("code", "INVALID_RESPONSE") if isinstance(error, dict) else "INVALID_RESPONSE"
                raise CgvCheckError(f"CGV 극장({theater_code}) 시간표 응답 오류 ({code}).")

            data = payload.get("data")
            rows = data.get("timetable") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise CgvCheckError(f"CGV 극장({theater_code}) 시간표 응답 형식이 변경되었습니다.")

            showtimes = []
            for row in rows:
                if not isinstance(row, dict) or str(row.get("movieCode") or "") != str(movie_no):
                    continue
                try:
                    start, end = str(row.get("startTime") or ""), str(row.get("endTime") or "")
                    if len(start) == 4 and start.isdigit():
                        start = f"{start[:2]}:{start[2:]}"
                    if len(end) == 4 and end.isdigit():
                        end = f"{end[:2]}:{end[2:]}"
                    if ":" not in start or ":" not in end:
                        raise ValueError("invalid time")
                    remaining = int(row.get("remainingSeats") or 0)
                    capacity = int(row.get("totalSeats") or 0)
                except (TypeError, ValueError) as exc:
                    raise CgvCheckError(
                        f"CGV 극장({theater_code}) 시간표 데이터 형식이 변경되었습니다."
                    ) from exc
                showtimes.append({
                    "date": target.strftime("%Y-%m-%d"),
                    "date_label": target.strftime("%m/%d"),
                    "start": start,
                    "end": end,
                    "screen": str(row.get("screenName") or row.get("screen") or "상영관명 미제공"),
                    "format": str(row.get("format") or ""),
                    "remaining_seats": remaining,
                    "total_seats": capacity,
                    "movie_no": str(row.get("movieCode") or ""),
                    "movie_name": str(row.get("movieName") or ""),
                    "theater_name": str(row.get("theaterName") or ""),
                })
            return sorted(showtimes, key=lambda item: (item["start"], item["screen"]))
        except Exception as exc:
            last_error = exc
            print(
                f"CGV timetable retry {attempt}/{len(retry_delays)} "
                f"(theater={theater_code}): {type(exc).__name__}: {exc}"
            )

    if isinstance(last_error, CgvCheckError):
        raise CgvCheckError(
            f"CGV 극장({theater_code}) 시간표 조회가 3회 모두 실패했습니다: {last_error}"
        ) from last_error
    raise CgvCheckError(
        f"CGV 극장({theater_code}) 시간표 조회가 3회 모두 실패했습니다: "
        f"{type(last_error).__name__}: {last_error}"
    ) from last_error


def fetch_ilsan_showtimes(movie_no: str, show_date: str = SHOW_DATE) -> list[dict]:
    return fetch_branch_showtimes(movie_no, show_date, "0054")


def benchmark_branch_lines(result: dict) -> list[str]:
    branches = result.get("benchmark_branches", [])
    if not branches: return []
    lines = ["[참고 지점 · 2024년 연간 관객수 상위 3곳]"]
    for branch in branches:
        if branch.get("status") == "error": value = "조회 오류"
        else:
            count = len(branch.get("showtimes", []))
            value = f"{count}회" if count else "상영정보 없음"
        lines.append(f"- {branch.get('name', '지점')} ({branch.get('annual_visitors', '')}): {value}")
    return lines


def benchmark_image_summary(result: dict) -> str:
    parts = []
    for branch in result.get("benchmark_branches", []):
        if branch.get("status") == "error": value = "오류"
        else:
            count = len(branch.get("showtimes", []))
            value = f"{count}회" if count else "0회"
        parts.append(f"{branch.get('short_name', branch.get('name', ''))} {value}")
    return "참고(2024 관객 상위): " + " · ".join(parts) if parts else ""


def check_cgv() -> dict:
    """Ilsan is primary; the three high-attendance branches are comparison references."""
    ilsan = fetch_ilsan_showtimes(MOVIE_NO, SHOW_DATE)
    benchmarks = []
    for branch in POPULAR_BRANCHES:
        item = dict(branch)
        try:
            rows = fetch_branch_showtimes(MOVIE_NO, SHOW_DATE, branch["theater_code"])
            item.update({"status": "open" if rows else "not_open", "showtimes": rows})
        except Exception as exc:
            item.update({"status": "error", "showtimes": [], "error_message": str(exc) if isinstance(exc, CgvCheckError) else "조회 중 오류"})
        benchmarks.append(item)
    return {
        "status": "open" if ilsan else "not_open",
        "checked_at": now_kst().strftime("%Y-%m-%d %H:%M:%S"),
        "scope": "CGV 일산점 + 참고 지점 3곳",
        "ilsan_showtimes": ilsan, "benchmark_branches": benchmarks,
        "show_date": SHOW_DATE, "schedule_count": len(ilsan),
        "theater_count": 1 if ilsan else 0, "regions": [], "nationwide_checked": False,
    }


def error_result(exc: Exception) -> dict:
    """Keep diagnostics useful without publishing raw browser/network details."""
    return {
        "status": "error",
        "checked_at": now_kst().strftime("%Y-%m-%d %H:%M:%S"),
        "error_type": type(exc).__name__,
        "error_message": str(exc) if isinstance(exc, CgvCheckError)
                         else "CGV 페이지 접속 또는 조회 중 오류가 발생했습니다.",
    }


def build_report(result: dict) -> tuple[str, str, str]:
    checked_at = result.get("checked_at", "확인 시각 없음")
    status = result.get("status")
    labels = {
        "open": "예매 가능",
        "not_open": "예매 미오픈",
        "error": "조회 오류",
    }
    label = labels.get(status, "결과 확인 필요")
    subject = f"[CGV {MOVIE_NAME}] {label} | {checked_at}"

    lines = [
        f"[CGV] {MOVIE_NAME} 예매 현황",
        f"확인 시각: {checked_at} (한국시간)",
        f"개봉 예정일: {RELEASE_DATE}",
        f"상태: {label}",
        "",
    ]

    if status == "open":
        lines += [
            "조회 범위: CGV 일산점",
            f"일산점 해당 영화 상영 회차: {len(result.get('ilsan_showtimes', []))}회",
            "전국 다른 지점의 예매 여부: 이 조회에서는 확인하지 않음",
            "",
            "[CGV 일산점 {}-{}-{} 상영 시간표]".format(SHOW_DATE[:4], SHOW_DATE[4:6], SHOW_DATE[6:]),
        ]
        ilsan_rows = result.get("ilsan_showtimes", [])
        if ilsan_rows:
            for item in ilsan_rows:
                lines.append(
                    f"- {item['date_label']} {item['start']}–{item['end']} · {item['screen']} · "
                    f"잔여 {item['remaining_seats']}/{item['total_seats']}"
                )
        else:
            lines.append("- 해당 조회일에 해당 영화의 일산점 상영 회차가 없습니다.")
        lines += ["", "CGV 예매 페이지에서 최신 좌석과 예매 상태를 확인하세요."]
    elif status == "not_open":
        lines += [
            "CGV 일산점 시간표 조회는 정상 완료했으나, 해당 영화의 상영 회차가 확인되지 않았습니다.",
            "전국 다른 지점의 예매 여부는 이 조회만으로 판단하지 않았습니다.",
        ]
    else:
        lines += [
            "예매 미오픈으로 판정하지 않았습니다.",
            f"오류 유형: {result.get('error_type', '확인 불가')}",
            f"확인된 내용: {result.get('error_message', '상세 원인 확인 필요')}",
            "CGV 응답을 정상적으로 확인하지 못했으므로 직접 사이트를 확인해 주세요.",
        ]

    lines.extend([""] + benchmark_branch_lines(result))
    if result.get("benchmark_branches"):
        lines.append("참고 지점 선정 기준: 2024년 연간 관객수 공개 순위(비공식 집계)")
    lines += [
        "",
        f"영화 상세: {MOVIE_PAGE}",
        f"예매 페이지: {BOOKING_PAGE}",
    ]
    plain = "\n".join(lines) + "\n"

    color = {"open": "#16a34a", "not_open": "#d97706", "error": "#dc2626"}.get(
        status, "#64748b"
    )
    region_html = ""
    if status == "open":
        rows = []
        for region in result.get("regions", []):
            names = ", ".join(site["name"] for site in region["theaters"])
            rows.append(
                "<tr>"
                f"<td style='padding:9px;border-bottom:1px solid #334155'>{html.escape(region['name'])}</td>"
                f"<td style='padding:9px;text-align:center;border-bottom:1px solid #334155'>{region['schedule_count']}</td>"
                f"<td style='padding:9px;border-bottom:1px solid #334155'>{html.escape(names or '극장 정보 없음')}</td>"
                "</tr>"
            )
        region_html = (
            "<h3 style='margin:24px 0 10px'>지역별 예매 현황</h3>"
            "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
            "<tr style='color:#94a3b8;text-align:left'><th style='padding:9px'>지역</th>"
            "<th style='padding:9px'>회차</th><th style='padding:9px'>극장</th></tr>"
            + "".join(rows) + "</table>"
        )
    elif status == "not_open":
        region_html = (
            "<p style='line-height:1.7'>현재 CGV 전국 지역별 예매 조회에서 "
            "등록된 상영 회차가 확인되지 않았습니다.</p>"
        )
    else:
        region_html = (
            "<p style='line-height:1.7'>예매 미오픈으로 판정하지 않았습니다. "
            f"오류 유형: {html.escape(str(result.get('error_type', '확인 불가')))}<br>"
            f"확인된 내용: {html.escape(str(result.get('error_message', '상세 원인 확인 필요')))}</p>"
        )

    # Use a self-contained, high-contrast HTML email. Do not rely on a CID image:
    # some mail clients strip background colors or fail to display inline images.
    status_colors = {
        "open": ("#166534", "#DCFCE7", "예매 가능"),
        "not_open": ("#92400E", "#FEF3C7", "일산점 상영정보 없음"),
        "error": ("#991B1B", "#FEE2E2", "조회 오류"),
    }
    accent, tint, status_label = status_colors.get(status, ("#334155", "#E2E8F0", "결과 확인 필요"))
    table_rows = []
    for item in result.get("ilsan_showtimes", []):
        table_rows.append(
            "<tr>"
            f"<td style='padding:12px 14px;border-bottom:1px solid #E2E8F0;color:#172033'>{html.escape(item.get('start',''))}</td>"
            f"<td style='padding:12px 14px;border-bottom:1px solid #E2E8F0;color:#172033'>{html.escape(item.get('end',''))}</td>"
            f"<td style='padding:12px 14px;border-bottom:1px solid #E2E8F0;color:#334155'>{html.escape(item.get('screen','상영관 정보 미제공'))}</td>"
            f"<td style='padding:12px 14px;border-bottom:1px solid #E2E8F0;text-align:right;font-weight:700;color:#166534'>{item.get('remaining_seats',0)}/{item.get('total_seats',0)}</td>"
            "</tr>"
        )
    if not table_rows:
        table_rows.append(
            "<tr><td colspan='4' style='padding:18px 14px;color:#475569'>"
            "해당 조회일에 확인된 일산점 상영 회차가 없습니다.</td></tr>"
        )
    benchmark_rows = []
    for branch in result.get("benchmark_branches", []):
        if branch.get("status") == "error":
            value, color = "조회 오류", "#B91C1C"
        else:
            count = len(branch.get("showtimes", []))
            value, color = (f"{count}회" if count else "상영정보 없음"), "#166534" if count else "#92400E"
        benchmark_rows.append(
            "<tr>"
            f"<td style='padding:9px 12px;border-bottom:1px solid #E2E8F0;color:#172033'>{html.escape(branch.get('name',''))}</td>"
            f"<td style='padding:9px 12px;border-bottom:1px solid #E2E8F0;text-align:right;font-weight:700;color:{color}'>{html.escape(value)}</td>"
            "</tr>"
        )
    error_html = ""
    if status == "error":
        error_html = (
            "<p style='margin:16px 0 0;padding:12px;background:#FEF2F2;border:1px solid #FECACA;"
            "border-radius:8px;color:#991B1B;line-height:1.6'>"
            f"{html.escape(str(result.get('error_message','조회 오류')))}</p>"
        )
    html_body = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:20px 12px;background-color:#F1F5F9;color:#172033;font-family:Arial,'Malgun Gothic',sans-serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse"><tr><td align="center">
<table role="presentation" width="680" cellpadding="0" cellspacing="0" style="width:100%;max-width:680px;border-collapse:separate;border-spacing:0;background-color:#FFFFFF;border:1px solid #CBD5E1;border-radius:12px">
<tr><td style="padding:24px 24px 18px;border-bottom:1px solid #E2E8F0">
<div style="font-size:13px;color:#475569;font-weight:700">CGV 예매 현황 리포트</div>
<div style="font-size:28px;line-height:1.35;font-weight:800;color:#111827;margin-top:8px">{html.escape(MOVIE_NAME)}</div>
<div style="margin-top:14px"><span style="display:inline-block;padding:7px 12px;border-radius:7px;background-color:{tint};color:{accent};font-size:13px;font-weight:800">{status_label}</span>
<span style="display:inline-block;margin-left:10px;color:#475569;font-size:13px">조회 기준 {html.escape(checked_at)} KST</span></div>
<div style="margin-top:10px;color:#475569;font-size:13px">개봉 예정일: {html.escape(RELEASE_DATE)} · 조회 대상일: {SHOW_DATE[:4]}-{SHOW_DATE[4:6]}-{SHOW_DATE[6:]}</div>
</td></tr>
<tr><td style="padding:22px 24px 10px"><div style="font-size:20px;font-weight:800;color:#111827">CGV 일산점 · {len(result.get('ilsan_showtimes', []))}회</div>
<div style="font-size:13px;color:#475569;margin-top:5px">일산점 상영 시간표와 잔여 좌석</div></td></tr>
<tr><td style="padding:8px 24px 18px"><table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;border:1px solid #CBD5E1">
<thead><tr style="background-color:#E2E8F0"><th align="left" style="padding:11px 14px;color:#334155;font-size:13px">시작</th><th align="left" style="padding:11px 14px;color:#334155;font-size:13px">종료</th><th align="left" style="padding:11px 14px;color:#334155;font-size:13px">상영관</th><th align="right" style="padding:11px 14px;color:#334155;font-size:13px">잔여석</th></tr></thead>
<tbody>{''.join(table_rows)}</tbody></table></td></tr>
<tr><td style="padding:6px 24px 22px"><div style="font-size:16px;font-weight:800;color:#111827;margin-bottom:9px">참고 지점 현황</div>
<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;border:1px solid #CBD5E1"><tbody>{''.join(benchmark_rows)}</tbody></table>
<div style="font-size:12px;line-height:1.6;color:#475569;margin-top:10px">참고 지점은 비교용이며, 모니터링 판단은 CGV 일산점 결과를 우선합니다.</div>{error_html}</td></tr>
<tr><td style="padding:15px 24px;background-color:#F8FAFC;border-top:1px solid #E2E8F0;font-size:12px;line-height:1.7;color:#475569">
<a href="{html.escape(MOVIE_PAGE, quote=True)}" style="color:#1D4ED8;font-weight:700">CGV 영화 상세</a> &nbsp;·&nbsp; <a href="{html.escape(BOOKING_PAGE, quote=True)}" style="color:#1D4ED8;font-weight:700">CGV 예매 페이지</a><br>
자동 조회 결과이며 실제 좌석 상황은 예매 페이지에서 변동될 수 있습니다.</td></tr>
</table></td></tr></table></body></html>"""
    return subject, plain, html_body


def write_step_summary(result: dict, plain: str) -> None:
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as stream:
            stream.write(f"## CGV {MOVIE_NAME} 예매 모니터링\n\n")
            stream.write(plain + "\n")


def send_report(subject: str, plain: str, html_body: str, result: dict | None = None) -> None:
    Path("cgv-doomsday-mail.txt").write_text(plain, encoding="utf-8")
    Path("cgv-doomsday-mail.html").write_text(html_body, encoding="utf-8")
    # Send the complete HTML report in the email body; no inline image or attachment.
    sender = "gmail_relay_send.py" if (
        os.getenv("GMAIL_RELAY_URL", "").strip() and os.getenv("GMAIL_RELAY_TOKEN", "").strip()
    ) else "gmail_send.py"
    subprocess.run(
        [sys.executable, sender, "--text", "cgv-doomsday-mail.txt",
         "--html", "cgv-doomsday-mail.html", "--subject", subject],
        check=True, timeout=120,
    )


def append_daily_section(path: Path, result: dict) -> None:
    status = result.get("status")
    checked = result.get("checked_at", "확인 시각 없음")
    heading = f"### CGV 예매 현황 · {MOVIE_NAME}"
    if status == "open":
        rows = result.get("ilsan_showtimes", [])
        summary = f"일산점 예매 가능 · {len(rows)}회차"
        lines = [
            f"- **상태:** {summary}",
            f"- **조회 범위:** CGV 일산점",
            f"- **조회 기준:** {checked} (한국시간)",
            f"- **조회 대상일:** {SHOW_DATE[:4]}-{SHOW_DATE[4:6]}-{SHOW_DATE[6:]}",
            "- **전국 다른 지점 예매 여부:** 미확인",
        ]
        lines.append("- **CGV 일산점:** " + (f"{len(rows)}회 상영" if rows else "해당 날짜 상영정보 없음"))
        lines.extend(
            f"  - {x['start']}–{x['end']} · {x['screen']} · 잔여 {x['remaining_seats']}/{x['total_seats']}"
            for x in rows
        )
    elif status == "not_open":
        summary = "일산점 상영정보 없음 · 전국 현황 미확인"
        lines = [
            f"- **상태:** {summary}",
            "- **조회 범위:** CGV 일산점",
            f"- **조회 기준:** {checked} (한국시간)",
            f"- **조회 대상일:** {SHOW_DATE[:4]}-{SHOW_DATE[4:6]}-{SHOW_DATE[6:]}",
            "- **전국 다른 지점 예매 여부:** 미확인",
        ]
    else:
        summary = "CGV 응답 확인 실패 · 예매 미오픈으로 간주하지 않음"
        lines = [
            f"- **상태:** {summary}",
            f"- **오류 유형:** {result.get('error_type', '확인 불가')}",
            f"- **오류 내용:** {result.get('error_message', '상세 원인 확인 필요')}",
            f"- **조회 기준:** {checked} (한국시간)",
        ]
    lines.extend(benchmark_branch_lines(result))
    if result.get("benchmark_branches"):
        lines.append("- 참고 지점 선정 기준: 2024년 연간 관객수 공개 순위(비공식 집계)")
    lines += [f"- [CGV 영화 상세]({MOVIE_PAGE}) · [CGV 예매 페이지]({BOOKING_PAGE})"]
    with path.open("a", encoding="utf-8") as stream:
                stream.write("\n\n" + heading + "\n\n" + "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--append-to", help="Append CGV status to an existing daily Markdown report; do not send a separate email.")
    args = parser.parse_args()

    # Fail closed: monitoring stays off unless explicitly enabled by an operator.
    if os.getenv("CGV_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        if args.append_to:
            target = Path(args.append_to)
            if not target.exists():
                raise SystemExit(f"일일 보고서 파일을 찾지 못했습니다: {target}")
            with target.open("a", encoding="utf-8") as stream:
                stream.write("\\n\\n### CGV 예매 모니터링\\n\\n- 상태: 운영 설정으로 비활성화됨 (조회 및 메일 발송 생략)\\n")
        print("CGV_DISABLED: CGV_ENABLED is not true; lookup and email skipped.", flush=True)
        return 0
    try:
        result = check_cgv()
    except Exception as exc:
        result = error_result(exc)

    if args.append_to:
        target = Path(args.append_to)
        if not target.exists():
            raise SystemExit(f"일일 보고서 파일을 찾지 못했습니다: {target}")
        append_daily_section(target, result)
        subject, plain, _ = build_report(result)
        write_step_summary(result, plain)
        print(plain, flush=True)
        print("CGV_DAILY_SECTION_APPENDED", flush=True)
        return 0

    subject, plain, html_body = build_report(result)
    write_step_summary(result, plain)
    print(plain, flush=True)
    if result["status"] == "error":
        print("::warning title=CGV 예매 조회 오류::CGV 조회 오류 결과를 이메일로 전달합니다.")
    send_report(subject, plain, html_body, result)
    print("CGV_DOOMSDAY_REPORT_SENT", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
