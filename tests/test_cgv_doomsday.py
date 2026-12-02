import unittest
import json
import base64
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory

from unittest.mock import MagicMock, patch

from cgv_doomsday import CgvCheckError, build_report, check_cgv, fetch_ilsan_showtimes, summarize_regions
from mail_report import Section
from gmail_send import build_message
from cgv_report_image import render_cgv_png


class CgvDoomsdayTests(unittest.TestCase):
    def test_empty_schedule_is_not_open(self):
        result = summarize_regions([
            {
                "regnGrpNm": "서울",
                "schdCnt": "0",
                "siteList": [],
            },
            {
                "regnGrpNm": "경기",
                "schdCnt": "0",
                "siteList": [],
            },
        ])
        self.assertFalse(result["is_open"])
        self.assertEqual(result["schedule_count"], 0)
        self.assertEqual(result["theater_count"], 0)

    def test_schedule_and_theaters_mean_open(self):
        result = summarize_regions([
            {
                "regnGrpNm": "서울",
                "schdCnt": "34",
                "siteList": [
                    {"siteNo": "0056", "siteNm": "강남"},
                    {"siteNo": "0013", "siteNm": "용산아이파크몰"},
                ],
            },
            {
                "regnGrpNm": "경기",
                "schdCnt": "12",
                "siteList": [
                    {"siteNo": "0270", "siteNm": "고양백석"},
                    {"siteNo": "0374", "siteNm": "고양행신"},
                ],
            },
        ])
        self.assertTrue(result["is_open"])
        self.assertEqual(result["schedule_count"], 46)
        self.assertEqual(result["theater_count"], 4)
        self.assertEqual(
            [region["name"] for region in result["regions"]],
            ["서울", "경기"],
        )

    def test_theater_list_without_schedule_is_not_open(self):
        result = summarize_regions([
            {
                "regnGrpNm": "서울",
                "schdCnt": "0",
                "siteList": [{"siteNo": "0013", "siteNm": "용산아이파크몰"}],
            }
        ])
        self.assertFalse(result["is_open"])
        self.assertEqual(result["theater_count"], 1)

    def test_live_positive_control_shape_from_cgv_api(self):
        # Live CGV API positive control captured on 2026-12-02:
        # 폭설 (30001643) returned 601 nationwide schedules and 171 theaters.
        result = summarize_regions([
            {
                "regnGrpNm": "서울",
                "schdCnt": "102",
                "siteList": [
                    {"siteNo": "0056", "siteNm": "강남"},
                    {"siteNo": "0001", "siteNm": "강변"},
                ],
            },
            {
                "regnGrpNm": "경기",
                "schdCnt": "80",
                "siteList": [
                    {"siteNo": "0257", "siteNm": "광교"},
                ],
            },
        ])
        self.assertTrue(result["is_open"])
        self.assertEqual(result["schedule_count"], 182)
        self.assertEqual(result["theater_count"], 3)

    def test_duplicate_theater_is_counted_once(self):
        result = summarize_regions([
            {
                "regnGrpNm": "서울",
                "schdCnt": "2",
                "siteList": [{"siteNo": "0013", "siteNm": "용산아이파크몰"}],
            },
            {
                "regnGrpNm": "경기",
                "schdCnt": "1",
                "siteList": [{"siteNo": "0013", "siteNm": "용산아이파크몰"}],
            },
        ])
        self.assertEqual(result["theater_count"], 1)

    def test_malformed_response_is_an_error_not_not_open(self):
        with self.assertRaises(CgvCheckError):
            summarize_regions([])

    def test_error_email_does_not_claim_not_open(self):
        subject, plain, html_body = build_report({
            "status": "error",
            "checked_at": "2026-12-02 20:00:00",
            "error_type": "CgvCheckError",
            "error_message": "HTTP 오류",
        })
        self.assertIn("조회 오류", subject)
        self.assertIn("예매 미오픈으로 판정하지 않았습니다", plain)
        self.assertIn("조회 오류", plain)
        self.assertIn("cid:daily-report", html_body)

    @patch("cgv_doomsday.urlopen")
    def test_ilsan_showtime_parsing_filters_exact_movie_and_keeps_times(self, open_url):
        payload = {
            "success": True,
            "data": {
                "timetable": [
                    {
                        "movieCode": "30001943",
                        "movieName": "어벤져스-둠스데이",
                        "startTime": "14:50",
                        "endTime": "16:47",
                        "remainingSeats": 61,
                        "totalSeats": 64,
                    },
                    {
                        "movieCode": "30001811",
                        "movieName": "다른 영화",
                        "startTime": "18:00",
                        "endTime": "20:00",
                        "remainingSeats": 20,
                        "totalSeats": 100,
                    },
                ]
            },
        }
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = json.dumps(payload).encode("utf-8")
        open_url.return_value = response

        result = fetch_ilsan_showtimes("30001943", "20261203")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["start"], "14:50")
        self.assertEqual(result[0]["end"], "16:47")
        self.assertEqual(result[0]["screen"], "상영관명 미제공")
        self.assertEqual(result[0]["remaining_seats"], 61)
        self.assertEqual(result[0]["total_seats"], 64)
        request = open_url.call_args.args[0]
        self.assertIn("playDate=20261203", request.full_url)
        self.assertIn("theaterCode=0054", request.full_url)
        self.assertNotIn("movieCode", request.full_url)

    @patch("cgv_doomsday.time.sleep")
    @patch("cgv_doomsday.urlopen")
    def test_branch_timetable_retries_transient_failure_then_succeeds(self, open_url, sleep):
        from cgv_doomsday import fetch_branch_showtimes

        payload = {"success": True, "data": {"timetable": [{
            "movieCode": "30001943", "startTime": "1900", "endTime": "2100",
            "remainingSeats": 20, "totalSeats": 100,
        }]}}
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = json.dumps(payload).encode("utf-8")
        open_url.side_effect = [TimeoutError("temporary timeout"), response]

        rows = fetch_branch_showtimes("30001943", "20261216", "0054")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start"], "19:00")
        self.assertEqual(open_url.call_count, 2)
        sleep.assert_called_once_with(2)

    @patch("cgv_doomsday.time.sleep")
    @patch("cgv_doomsday.urlopen")
    def test_branch_timetable_reports_failure_only_after_three_attempts(self, open_url, sleep):
        from cgv_doomsday import fetch_branch_showtimes

        open_url.side_effect = TimeoutError("relay unavailable")
        with self.assertRaisesRegex(CgvCheckError, "3회 모두 실패"):
            fetch_branch_showtimes("30001943", "20261216", "0054")
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 5])

    @patch("cgv_doomsday.urlopen")
    def test_valid_empty_ilsan_schedule_is_not_an_api_error(self, open_url):
        payload = {"success": True, "data": {"timetable": []}}
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = json.dumps(payload).encode("utf-8")
        open_url.return_value = response
        self.assertEqual(fetch_ilsan_showtimes("30001943", "20261216"), [])

    @patch("cgv_doomsday._fetch_with_node")
    def test_node_undici_transport_accepts_valid_cgv_json(self, request):
        from cgv_doomsday import fetch_cgv_json

        request.return_value = {
            "httpStatus": 200,
            "body": {"statusCode": 0, "data": [{"regnGrpNm": "서울", "schdCnt": "1"}]},
        }
        result = fetch_cgv_json("searchRegnList", {"coCd": "A420"})
        self.assertEqual(result, [{"regnGrpNm": "서울", "schdCnt": "1"}])
        request.assert_called_once()

    @patch("cgv_doomsday.fetch_cgv_json_via_browser")
    @patch("cgv_doomsday._fetch_with_node")
    def test_http_403_retries_inside_chromium_and_accepts_valid_json(self, request, browser):
        from cgv_doomsday import fetch_cgv_json

        request.return_value = {"httpStatus": 403, "body": None, "preview": "blocked"}
        browser.return_value = {
            "httpStatus": 200,
            "body": {"statusCode": 0, "data": [{"regnGrpNm": "서울", "schdCnt": "1"}]},
        }
        result = fetch_cgv_json("searchRegnList", {"coCd": "A420"})
        self.assertEqual(result, [{"regnGrpNm": "서울", "schdCnt": "1"}])
        browser.assert_called_once()
        self.assertIn("/searchRegnList?", browser.call_args.args[0])

    @patch("cgv_doomsday.fetch_cgv_json_via_browser")
    @patch("cgv_doomsday._fetch_with_node")
    def test_http_403_and_browser_block_remain_query_error(self, request, browser):
        from cgv_doomsday import fetch_cgv_json

        request.return_value = {"httpStatus": 403, "body": None, "preview": "blocked"}
        browser.return_value = {"httpStatus": 403, "body": None}
        with self.assertRaisesRegex(CgvCheckError, "브라우저 재조회가 모두 실패"):
            fetch_cgv_json("searchRegnList", {"coCd": "A420"})

    def test_invalid_show_date_is_rejected(self):
        with self.assertRaises(CgvCheckError):
            fetch_ilsan_showtimes("30001811", "2026-12-03")

    @patch("cgv_doomsday.fetch_branch_showtimes")
    @patch("cgv_doomsday.fetch_ilsan_showtimes")
    def test_check_cgv_queries_three_benchmarks_but_keeps_ilsan_primary(self, ilsan_fetch, branch_fetch):
        ilsan_fetch.return_value = [{"start": "19:00", "end": "21:00"}]
        branch_fetch.side_effect = [[{"start": "18:00"}], [], [{"start": "20:00"}]]
        result = check_cgv()
        self.assertEqual(result["status"], "open")
        self.assertEqual(len(result["ilsan_showtimes"]), 1)
        self.assertEqual([x["theater_code"] for x in result["benchmark_branches"]], ["0013", "0059", "0074"])
        self.assertEqual([x["status"] for x in result["benchmark_branches"]], ["open", "not_open", "open"])
        self.assertEqual(branch_fetch.call_count, 3)

    @patch("cgv_doomsday.fetch_branch_showtimes")
    @patch("cgv_doomsday.fetch_ilsan_showtimes")
    def test_benchmark_error_does_not_hide_ilsan_result(self, ilsan_fetch, branch_fetch):
        ilsan_fetch.return_value = []
        branch_fetch.side_effect = [CgvCheckError("timeout"), [], []]
        result = check_cgv()
        self.assertEqual(result["status"], "not_open")
        self.assertEqual(result["benchmark_branches"][0]["status"], "error")
        self.assertEqual(result["benchmark_branches"][1]["status"], "not_open")

    def test_report_includes_benchmark_results_while_prioritizing_ilsan(self):
        result = {
            "status": "not_open", "checked_at": "2026-12-02 22:00:00", "ilsan_showtimes": [],
            "benchmark_branches": [
                {"name": "용산아이파크몰", "annual_visitors": "1위 · 303만명", "status": "open", "showtimes": [{"start": "19:00"}]},
                {"name": "영등포타임스퀘어", "annual_visitors": "2위 · 139만명", "status": "not_open", "showtimes": []},
                {"name": "왕십리", "annual_visitors": "3위 · 93만명", "status": "error", "showtimes": []},
            ],
        }
        _, plain, _ = build_report(result)
        self.assertIn("CGV 일산점", plain)
        self.assertIn("용산아이파크몰 (1위 · 303만명): 1회", plain)
        self.assertIn("영등포타임스퀘어 (2위 · 139만명): 상영정보 없음", plain)
        self.assertIn("왕십리 (3위 · 93만명): 조회 오류", plain)

    def test_open_report_includes_ilsan_times_and_booking_available_wording(self):
        item = {
            "date_label": "12/03",
            "start": "14:50",
            "end": "16:47",
            "screen": "1관 (리클라이너,Laser)",
            "remaining_seats": 61,
            "total_seats": 64,
        }
        subject, plain, html_body = build_report({
            "status": "open",
            "checked_at": "2026-12-02 22:00:00",
            "schedule_count": 602,
            "theater_count": 171,
            "regions": [],
            "ilsan_showtimes": [item],
        })
        self.assertIn("예매 가능", subject)
        self.assertIn("14:50–16:47", plain)
        self.assertIn("1관 (리클라이너,Laser)", plain)
        self.assertIn("잔여 61/64", plain)

    def test_available_badge_is_supported_by_shared_mail_renderer(self):
        self.assertEqual(Section("CGV", "available", "예매 가능", []).palette[2], "예매 가능")


    def test_cgv_png_renderer_uses_fixed_grid_and_writes_valid_png(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "cgv.png"
            rows = [
                {"start": "11:00", "end": "12:39", "screen": "4DX관 · 4DX 2D",
                 "remaining_seats": 119, "total_seats": 120},
                {"start": "19:40", "end": "21:19", "screen": "씨네앤포레 · Laser",
                 "remaining_seats": 48, "total_seats": 48},
            ]
            render_cgv_png(
                output=output,
                movie_name="폭설",
                status="open",
                show_date_label="2026년 12월 3일",
                checked_at="2026-12-02 21:00 KST",
                showtimes=rows,
                nationwide_summary="전국 예매 가능 · 607회 / 171개 극장",
            )
            from PIL import Image
            with Image.open(output) as rendered:
                self.assertEqual(rendered.format, "PNG")
                self.assertEqual(rendered.width, 1000)
                self.assertGreater(rendered.height, 700)

    def test_png_only_email_contains_no_html_part(self):
        with TemporaryDirectory() as directory:
            image = Path(directory) / "report.png"
            image.write_bytes(b"fake-png-data")
            raw = build_message(
                "test@example.com",
                "CGV test",
                "CGV 일산점 예매 가능",
                "<html>must not be sent</html>",
                image,
                image_only=True,
            )
            message = BytesParser(policy=policy.default).parsebytes(
                base64.urlsafe_b64decode(raw)
            )
            parts = list(message.walk())
            self.assertFalse(any(part.get_content_type() == "text/html" for part in parts))
            self.assertTrue(any(part.get_content_type() == "image/png" for part in parts))
            self.assertTrue(any(part.get_filename() == "report.png" for part in parts))


if __name__ == "__main__":
    unittest.main()
