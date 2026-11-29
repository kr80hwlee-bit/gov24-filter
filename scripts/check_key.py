#!/usr/bin/env python3
"""인증키가 보조금24 공공서비스 API(data.go.kr 15113968)에 유효한지 검사한다.

- 키는 환경변수 또는 .env 에서 읽는다.
- 키 값은 어떤 경우에도 출력하지 않는다. 상태코드·오류코드·판정만 출력한다.
- 인코딩/디코딩 키 혼용, 헤더/쿼리 방식 차이를 한꺼번에 시험해 "어느 방식이 열리는지"를 알려준다.
"""
import http.client
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.odcloud.kr/api/gov24/v3/serviceList"

API_ERRORS = {"-401": "KEY_MISSING", "-4": "KEY_UNREGISTERED", "-3": "SERVICE_UNREGISTERED"}


def load_key():
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY", "")
    if not key and os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("DATA_GO_KR_SERVICE_KEY="):
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key


def attempt(label, url, headers=None):
    try:
        req = urllib.request.Request(url, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                status = response.status
                body = response.read()
        except urllib.error.HTTPError as error:
            status = error.code
            body = error.read()
    except (OSError, ValueError, http.client.HTTPException):
        print(f"{label} NETWORK_ERROR")
        return False

    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError):
        payload = None
    if not isinstance(payload, dict):
        print(f"{label} INVALID_RESPONSE")
        return False

    rows = payload.get("data")
    count = len(rows) if isinstance(rows, list) else 0
    code = payload.get("code")
    if status == 200 and count and code in (None, 0, "0"):
        print(f"{label} OK count={count}")
        return True
    result = "REQUEST_FAILED"
    if isinstance(code, (int, str)):
        result = API_ERRORS.get(str(code), result)
    print(f"{label} {result} count={count}")
    return False


def main():
    key = load_key()
    if not key.strip() or key.startswith("여기에"):
        print("KEY_MISSING")
        return 2
    q = "page=1&perPage=1&returnType=JSON"
    results = {}
    # 1) 디코딩 키를 그대로 쿼리에 (urlencode 가 알아서 인코딩)
    results["query-decoded"] = attempt(
        "query-decoded", f"{BASE}?{q}&serviceKey={urllib.parse.quote(key, safe='')}"
    )
    # 2) 인코딩 키를 그대로 쿼리에 (이미 인코딩된 값이라 그대로 붙임)
    results["query-as-is"] = attempt("query-as-is", f"{BASE}?{q}&serviceKey={key}")
    # 3) Authorization 헤더 방식
    results["header-infuser"] = attempt(
        "header-infuser", f"{BASE}?{q}", headers={"Authorization": f"Infuser {key}"}
    )
    passed = sum(results.values())
    print(f"{'PASS' if passed else 'FAIL'} methods_ok={passed}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
