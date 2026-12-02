import unittest

from cgv_doomsday import CgvCheckError, build_report, summarize_regions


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


if __name__ == "__main__":
    unittest.main()
