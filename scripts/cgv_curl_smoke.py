#!/usr/bin/env python3
"""Fast live smoke test using the same curl_cffi transport as cgv_doomsday.py."""
import json
from curl_cffi import requests

BASE = "https://cgv.co.kr/api/v1/booking"
HEADERS = {
    "Accept": "application/json",
    "Accept-Language": "ko-KR",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
}
checks = [
    ("Avengers nationwide regions", "searchRegnList",
     {"coCd":"A420","movNo":"30001943","srchKwrd":""}),
    ("Avengers Ilsan 2026-12-16", "searchMovScnInfo",
     {"coCd":"A420","siteNo":"0054","scnYmd":"20261216","rtctlScopCd":"08"}),
    ("Snowfall Ilsan 2026-12-03 control", "searchMovScnInfo",
     {"coCd":"A420","siteNo":"0054","scnYmd":"20261203","rtctlScopCd":"08"}),
]
with requests.Session(impersonate="chrome") as session:
    for name, endpoint, params in checks:
        headers = dict(HEADERS)
        if endpoint == "searchMovScnInfo":
            headers.update({
                "Origin": "https://cgv.co.kr",
                "Referer": "https://cgv.co.kr/cnm/movieBook/cinema",
                "Sec-Fetch-Site": "same-origin",
                "Sec-Fetch-Mode": "cors",
                "Sec-Fetch-Dest": "empty",
            })
        response = session.get(f"{BASE}/{endpoint}", params=params, headers=headers, timeout=25)
        try:
            body = response.json()
        except Exception:
            body = None
        if response.status_code != 200 or not isinstance(body, dict) or body.get("statusCode") != 0 or not isinstance(body.get("data"), list):
            print(json.dumps({"check":name,"httpStatus":response.status_code,"preview":response.text[:1200]},ensure_ascii=False))
            raise SystemExit(1)
        row = {"check":name,"httpStatus":response.status_code,"count":len(body["data"])}
        if endpoint == "searchMovScnInfo":
            target = "30001943" if "Avengers" in name else "30001643"
            row["target_movie_matches"] = sum(str(item.get("movNo") or "") == target for item in body["data"])
        print(json.dumps(row,ensure_ascii=False))
