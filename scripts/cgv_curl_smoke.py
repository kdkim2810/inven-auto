#!/usr/bin/env python3
"""Fast live smoke test using the same curl_cffi transport as cgv_doomsday.py."""
import json
from curl_cffi import requests

BASE = "https://cgv.co.kr/api/v1/booking"
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://cgv.co.kr/cnm/movieBook/movie",
    "Origin": "https://cgv.co.kr",
}
checks = [
    ("Avengers nationwide regions", "searchRegnList",
     {"coCd":"A420","movNo":"30001943","srchKwrd":""}),
    ("Avengers Ilsan 2026-12-16", "searchSchByMov",
     {"coCd":"A420","siteNo":"0054","scnYmd":"20261216","movNo":"30001943","rtctlScopCd":"08"}),
    ("Snowfall Ilsan 2026-12-03 control", "searchSchByMov",
     {"coCd":"A420","siteNo":"0054","scnYmd":"20261203","movNo":"30001643","rtctlScopCd":"08"}),
]
with requests.Session(impersonate="chrome") as session:
    for name, endpoint, params in checks:
        response = session.get(f"{BASE}/{endpoint}", params=params, headers=HEADERS, timeout=25)
        try:
            body = response.json()
        except Exception:
            body = None
        if response.status_code != 200 or not isinstance(body, dict) or body.get("statusCode") != 0 or not isinstance(body.get("data"), list):
            print(json.dumps({"check":name,"httpStatus":response.status_code,"preview":response.text[:1200]},ensure_ascii=False))
            raise SystemExit(1)
        print(json.dumps({"check":name,"httpStatus":response.status_code,"count":len(body["data"])},ensure_ascii=False))
