from __future__ import annotations

from proxy_checker.anonymity import (
    _extract_ip_from_response,
    classify_anonymity,
    has_proxy_headers,
)
from proxy_checker.models import AnonymityLevel


class TestExtractIpFromResponse:
    def test_httpbin_origin_format(self) -> None:
        body = '{"origin": "1.2.3.4"}'
        assert _extract_ip_from_response(body, 200) == "1.2.3.4"

    def test_ipify_format(self) -> None:
        body = "1.2.3.4"
        assert _extract_ip_from_response(body, 200) == "1.2.3.4"

    def test_ip_key_format(self) -> None:
        body = '{"ip": "5.6.7.8"}'
        assert _extract_ip_from_response(body, 200) == "5.6.7.8"

    def test_query_key_format(self) -> None:
        body = '{"query": "9.10.11.12"}'
        assert _extract_ip_from_response(body, 200) == "9.10.11.12"

    def test_bare_ip_string(self) -> None:
        body = "  203.0.113.1  "
        assert _extract_ip_from_response(body, 200) == "203.0.113.1"

    def test_non_200_status_returns_none(self) -> None:
        body = '{"origin": "1.2.3.4"}'
        assert _extract_ip_from_response(body, 500) is None

    def test_empty_body_returns_none(self) -> None:
        assert _extract_ip_from_response("", 200) is None

    def test_no_ip_in_body_returns_none(self) -> None:
        assert _extract_ip_from_response("no ip here", 200) is None

    def test_first_ip_from_origin_list(self) -> None:
        body = '{"origin": "1.2.3.4, 5.6.7.8"}'
        assert _extract_ip_from_response(body, 200) == "1.2.3.4"

    def test_invalid_json_falls_back_to_regex(self) -> None:
        body = '{"broken json}'
        assert _extract_ip_from_response(body, 200) is None


class TestClassifyAnonymity:
    def test_transparent_same_ip(self) -> None:
        result = classify_anonymity("1.2.3.4", "1.2.3.4", False)
        assert result == AnonymityLevel.TRANSPARENT

    def test_elite_different_ip_no_headers(self) -> None:
        result = classify_anonymity("5.6.7.8", "1.2.3.4", False)
        assert result == AnonymityLevel.ELITE

    def test_anonymous_different_ip_with_headers(self) -> None:
        result = classify_anonymity("5.6.7.8", "1.2.3.4", True)
        assert result == AnonymityLevel.ANONYMOUS

    def test_none_real_ip_returns_none(self) -> None:
        result = classify_anonymity("1.2.3.4", None, False)
        assert result is None

    def test_none_proxied_ip_returns_none(self) -> None:
        result = classify_anonymity(None, "1.2.3.4", False)
        assert result is None


class TestHasProxyHeaders:
    def test_no_proxy_headers(self) -> None:
        headers = {"content-type": "application/json", "server": "nginx"}
        assert has_proxy_headers(headers) is False

    def test_x_forwarded_for(self) -> None:
        headers = {"X-Forwarded-For": "1.2.3.4"}
        assert has_proxy_headers(headers) is True

    def test_via_header(self) -> None:
        headers = {"Via": "1.1 proxy"}
        assert has_proxy_headers(headers) is True

    def test_forwarded_header(self) -> None:
        headers = {"Forwarded": "for=1.2.3.4"}
        assert has_proxy_headers(headers) is True

    def test_case_insensitive(self) -> None:
        headers = {"x-forwarded-for": "1.2.3.4"}
        assert has_proxy_headers(headers) is True

    def test_empty_headers(self) -> None:
        assert has_proxy_headers({}) is False
