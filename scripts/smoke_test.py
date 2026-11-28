#!/usr/bin/env python3
"""Unauthenticated post-deploy smoke checks for AlatHub.

Usage:
  python scripts/smoke_test.py https://marketplace.example.com
  python scripts/smoke_test.py http://127.0.0.1:5000 --allow-http
"""
from __future__ import annotations

import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


def check(base_url: str, path: str, timeout: float) -> tuple[bool, str]:
    url = urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
    request = Request(url, headers={"User-Agent": "AlatHub-Deployment-SmokeTest/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            headers = response.headers
            body = response.read(1024 * 1024)
            final_url = response.geturl()
    except HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except (URLError, TimeoutError, OSError) as exc:
        return False, f"request failed ({type(exc).__name__})"

    if status != 200:
        return False, f"HTTP {status}"
    if headers.get("X-Content-Type-Options", "").lower() != "nosniff":
        return False, "missing X-Content-Type-Options: nosniff"
    if headers.get("X-Frame-Options", "").upper() != "DENY":
        return False, "missing X-Frame-Options: DENY"

    if path == "/health/live":
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False, "invalid JSON liveness response"
        if payload.get("status") != "ok" or payload.get("service") != "alathub":
            return False, "unexpected liveness response"
    elif path == "/health":
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False, "invalid JSON readiness response"
        if payload.get("status") != "ok" or payload.get("database") != "ready":
            return False, "database readiness not confirmed"

    if urlparse(final_url).scheme != urlparse(base_url).scheme:
        return False, "unexpected protocol redirect"
    return True, f"HTTP {status}"


def main() -> int:
    parser = argparse.ArgumentParser(description="AlatHub post-deploy smoke checks")
    parser.add_argument("base_url", help="Base URL, e.g. https://marketplace.example.com")
    parser.add_argument("--allow-http", action="store_true",
                        help="Allow plain HTTP for local development only")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()

    parsed = urlparse(args.base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        parser.error("base_url must be an absolute HTTP(S) URL")
    if parsed.scheme != "https" and not args.allow_http:
        parser.error("HTTPS is required; use --allow-http only for local development")
    if args.timeout <= 0 or args.timeout > 60:
        parser.error("--timeout must be greater than 0 and at most 60 seconds")

    failures = 0
    for path in ("/health/live", "/health", "/", "/login", "/marketplace"):
        passed, detail = check(args.base_url, path, args.timeout)
        print(f"{'PASS' if passed else 'FAIL'} {path}: {detail}")
        failures += not passed

    print(f"\nResult: {5 - failures}/5 checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
