import http.client
import io
import json
import threading
import time
import unittest
from datetime import date
from email.message import Message
from ipaddress import IPv4Address, IPv4Network
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import mobile_config as config
from discovery import RETRY_TIMEOUT, parse_cic_response, scan_lan
from history import export_history
from importer import APP_VERSION, ImporterServer, Session
from quatt import HttpFailure, ImporterError, Installation, JsonTransport, QuattClient, auth_failure_detail, cic_address


class FakeTransport:
    def __init__(self, *, button=True, fail_month=None, expire=False):
        self.button = button
        self.fail_month = fail_month
        self.expire = expire
        self.refuse_profile = False
        self.calls = []
        self.pair_requested = False
        self.months = []

    def request(self, method, url, *, operation, body=None, headers=None, timeout=15):
        parts = urlsplit(url)
        address = f"{parts.scheme}://{parts.netloc}{parts.path}"
        self.calls.append((method, address))
        if address == "http://192.168.1.42:8080/beta/feed/data.json":
            return {"system": {"hostName": "CIC-DEMO42"}}
        if address == config.FIREBASE_INSTALLATIONS_URL:
            return {"authToken": {"token": "fake-installation-token"}}
        if address in (config.FIREBASE_REMOTE_CONFIG_URL, config.FIREBASE_ACCOUNT_INFO_URL):
            return {}
        if address == config.FIREBASE_SIGNUP_URL:
            return {"idToken": "fake-id-token", "refreshToken": "fake-refresh-token"}
        if address == config.FIREBASE_TOKEN_URL:
            assert body == {"grantType": "refresh_token", "refreshToken": "fake-refresh-token"}
            return {"id_token": "new-id-token", "refresh_token": "new-refresh-token"}
        assert address.startswith(config.QUATT_API_BASE_URL + "/"), address
        path = address.removeprefix(config.QUATT_API_BASE_URL)
        assert headers["Authorization"] in ("Bearer fake-id-token", "Bearer new-id-token")
        if (method, path) == ("PUT", "/me"):
            assert body == {"firstName": "OpenQuatt", "lastName": "Importer"}
            if self.refuse_profile:
                raise HttpFailure(operation, 403)
            return {}
        if (method, path) == ("POST", "/me/cic/CIC-DEMO42/requestPair"):
            self.pair_requested = True
            return {}
        if (method, path) == ("GET", "/me"):
            assert self.pair_requested
            return {"result": {"cicIds": ["CIC-DEMO42"] if self.button else ["CIC-OTHER"]}}
        if (method, path) == ("GET", "/me/installations"):
            return {"result": [
                {"externalId": "INS-A", "name": "Andere installatie"},
                {"externalId": "INS-B", "name": "Thuis", "insightsStartDate": "2024-03-01T00:00:00Z"},
                {"externalId": "../wrong", "name": "Ongeldig"},
            ]}
        assert (method, path) == ("GET", "/me/installation/INS-B/insights")
        query = parse_qs(parts.query)
        assert query["timeframe"] == ["month"]
        assert query["advancedInsights"] == ["true"]
        month = query["from"][0]
        if self.expire and headers["Authorization"] == "Bearer fake-id-token":
            raise HttpFailure(operation, 403)
        self.months.append(month)
        if month == self.fail_month:
            raise HttpFailure(operation, 503)
        march = [
            {"timestamp": "2024-03-30", "hpElectric": 0, "hpHeat": 0, "boilerHeat": 3},
            {"timestamp": "2024-03-30T23:00:00Z", "hpElectric": 1200, "hpHeat": "2200", "boilerHeat": 100},
        ]
        april = [
            {"timestamp": "2024-03-31T22:00:00Z", "hpElectric": 100, "hpHeat": 300},
            {"timestamp": "2024-04-02", "hpElectric": False, "hpHeat": 0},
        ]
        return {"result": {"graph": march if month == "2024-03-01" else april}}


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.transport = FakeTransport()
        self.server = ImporterServer(Session(lambda: QuattClient(self.transport)))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, data=None, **override):
        headers = {
            "Origin": self.server.origin, "X-Importer-CSRF": self.server.csrf,
            "Content-Type": "application/json", **override,
        }
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            connection.request(method, path, json.dumps(data) if data is not None else None, headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def status(self):
        return json.loads(self.request("GET", "/api/status")[2])

    def wait_for_job(self):
        for _ in range(100):
            status = self.status()
            if not status["busy"]:
                return status
            time.sleep(0.03)
        self.fail("Job did not complete")

    def pair(self):
        status, _, _ = self.request("POST", "/api/pair", {"address": "192.168.1.42"})
        self.assertEqual(status, 202)
        paired = self.wait_for_job()
        self.assertEqual([item["id"] for item in paired["installations"]], ["INS-A", "INS-B"])
        self.assertNotIn("fake-id-token", json.dumps(paired))

    def test_full_export_via_http_and_token_refresh(self):
        self.transport.expire = True
        status, _, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertRegex(APP_VERSION, r"^\d+\.\d+$")
        self.assertIn(f"Versie {APP_VERSION}".encode("utf-8"), page)
        self.assertNotIn(b"{{APP_VERSION}}", page)
        self.assertIn(b'href="http://openquatt.local/?modal=history-import"', page)
        self.assertIn("Instellingen → Gegevens bewaren → Beheren → Energiehistorie → Geavanceerd".encode("utf-8"), page)
        self.pair()
        self.assertEqual(self.request("POST", "/api/export", {
            "installation": "INS-B", "start": "2024-03-30", "end": "2024-04-02",
        })[0], 202)
        exported = self.wait_for_job()
        self.assertEqual(exported["export"], {
            "days": 3, "missing_days": ["2024-04-02"], "start": "2024-03-30", "end": "2024-04-02",
            "installation": {"id": "INS-B", "label": "Thuis", "insights_from": "2024-03-01"},
        })
        status, headers, data = self.request("GET", "/download")
        self.assertEqual(status, 200)
        self.assertIn("openquatt-insights-2024-03-30-2024-04-02.json", headers["Content-Disposition"])
        self.assertNotIn(b"token", data)
        payload = json.loads(data)
        self.assertEqual(payload["schema"], "openquatt.quatt_insights_daily.v1")
        self.assertEqual(payload["days"], [
            {"date": "2024-03-30", "energy_hp_electric": 0, "energy_hp_heat": 0, "energy_boiler_heat": 3},
            {"date": "2024-03-31", "energy_hp_electric": 1200, "energy_hp_heat": 2200, "energy_boiler_heat": 100},
            {"date": "2024-04-01", "energy_hp_electric": 100, "energy_hp_heat": 300},
        ])
        self.assertEqual(self.transport.months, ["2024-03-01", "2024-04-01"])
        self.assertEqual(self.request("POST", "/api/reset", {})[0], 202)
        self.assertEqual(self.status()["installations"], [])
        self.assertEqual(self.request("GET", "/download")[0], 404)

    def test_failed_export_has_no_partial_download(self):
        self.pair()
        self.transport.fail_month = "2024-04-01"
        self.assertEqual(self.request("POST", "/api/export", {
            "installation": "INS-B", "start": "2024-03-30", "end": "2024-04-02",
        })[0], 202)
        state = self.wait_for_job()
        self.assertIn("HTTP 503", state["error"])
        self.assertEqual(self.request("GET", "/download")[0], 404)
        self.assertEqual(len(state["installations"]), 2)

    def test_local_request_guards(self):
        data = {"address": "192.168.1.42"}
        self.assertEqual(self.request("POST", "/api/pair", data, Origin="https://other.test")[0], 403)
        self.assertEqual(self.request("POST", "/api/pair", data, **{"X-Importer-CSRF": ""})[0], 403)
        self.assertEqual(self.request("POST", "/api/discover", {}, Origin="https://other.test")[0], 403)
        self.assertEqual(self.request("GET", "/api/status", Host="other.test")[0], 403)
        self.assertEqual(self.request("POST", "/api/export", {"installation": "INS-A"})[0], 400)
        self.assertEqual(self.transport.calls, [])

    def test_discovery_returns_matches_without_pairing(self):
        devices = [{"id": "CIC-DEMO42", "address": "192.168.1.42"}]
        self.server.session.discoverer = lambda: devices
        self.assertEqual(self.request("POST", "/api/discover", {})[0], 202)
        status = self.wait_for_job()
        self.assertEqual(status["discovered_cics"], devices)
        self.assertFalse(status["waiting_for_button"])
        self.assertEqual(status["installations"], [])
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(self.request("POST", "/api/reset", {})[0], 202)
        self.assertIsNone(self.status()["discovered_cics"])

    def test_discovery_requires_a_valid_cic_feed(self):
        body = b'{"system":{"hostName":"CIC-DEMO42"}}'
        valid = b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n" + body
        self.assertEqual(parse_cic_response(valid), "CIC-DEMO42")
        self.assertIsNone(parse_cic_response(valid.replace(b"200 OK", b"404 Not Found")))
        self.assertIsNone(parse_cic_response(valid.replace(b"CIC-DEMO42", b"other-host")))
        self.assertIsNone(parse_cic_response(b"not an HTTP response"))

    def test_pairing_requires_matching_button_confirmation(self):
        self.transport.button = False
        now = 0

        def advance(amount):
            nonlocal now
            now += amount

        client = QuattClient(self.transport, clock=lambda: now, pause=advance)
        with self.assertRaisesRegex(ImporterError, "koppeltijd"):
            client.pair("CIC-DEMO42", lambda *_args, **_kwargs: None)
        self.assertIsNone(client.paired_cic)
        self.assertTrue(self.transport.pair_requested)
        self.assertFalse(any(url.endswith("/me/installations") for _, url in self.transport.calls))

    def test_refused_profile_never_requests_pairing_and_retry_reuses_session(self):
        self.transport.refuse_profile = True
        client = QuattClient(self.transport)
        for _ in range(2):
            with self.assertRaisesRegex(HttpFailure, "Mobiel profiel instellen.*403"):
                client.pair("CIC-DEMO42", lambda *_args, **_kwargs: None)
        self.assertIsNone(client.paired_cic)
        self.assertFalse(self.transport.pair_requested)
        self.assertEqual(self.transport.calls.count(("POST", config.FIREBASE_SIGNUP_URL)), 1)

    def test_auth_error_reports_only_safe_classification(self):
        headers = Message()
        headers["Content-Type"] = "application/json"
        body = io.BytesIO(b'{"error":{"code":"INVALID_ID_TOKEN","message":"private-token"}}')
        error = HTTPError(config.QUATT_API_BASE_URL, 403, "Forbidden", headers, body)
        result = auth_failure_detail(error)
        self.assertEqual(result, "De server accepteert het sessietoken niet.")
        self.assertNotIn("private-token", result)

    def test_cloudflare_block_reports_1010(self):
        responses = (
            ("application/json", b'{"cloudflare_error":true,"error_code":1010}'),
            ("text/plain", b"error code: 1010\n"),
        )
        for content_type, body in responses:
            with self.subTest(content_type=content_type):
                headers = Message()
                headers["Content-Type"] = content_type
                headers["Server"] = "cloudflare"
                error = HTTPError(config.QUATT_API_BASE_URL, 403, "Forbidden", headers, io.BytesIO(body))
                self.assertIn("Cloudflare blokkeert de HTTP-client", auth_failure_detail(error))

    def test_quatt_http_request_identifies_importer(self):
        transport = JsonTransport()
        with patch.object(transport.opener, "open", return_value=io.BytesIO(b"{}")) as send:
            transport.request("PUT", config.QUATT_API_BASE_URL + "/me", operation="Mobiel profiel instellen",
                              headers={"Authorization": "Bearer test"}, body={"firstName": "OpenQuatt"})
        request = send.call_args.args[0]
        self.assertEqual(request.get_header("User-agent"), "OpenQuatt-CiC-Insights-Importer/0.1")
        self.assertEqual(request.get_header("Authorization"), "Bearer test")

    def test_discovery_rejects_urls_and_nonlocal_addresses(self):
        for value in ("https://example.com", "8.8.8.8", "127.0.0.1", "::ffff:127.0.0.1", "0.0.0.0", "cic-slash/1"):
            with self.subTest(value=value):
                with self.assertRaises(ImporterError):
                    cic_address(value)

    def test_conflicting_duplicate_day_stops_export(self):
        class DuplicateClient:
            def month(self, installation, month):
                return [
                    {"date": "2024-03-30", "hpElectric": 10, "hpHeat": 30},
                    {"date": "2024-03-30", "hpElectric": 11, "hpHeat": 30},
                ]

        with self.assertRaisesRegex(ImporterError, "verschillende dagtotalen"):
            export_history(
                DuplicateClient(), Installation("INS-A", "Thuis"),
                date(2024, 3, 30), date(2024, 3, 30), lambda _: None,
            )


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_scan_retries_once_only_when_no_cic_was_found(self):
        network = IPv4Network("192.168.1.0/30")
        source = IPv4Address("192.168.1.1")
        device = {"id": "CIC-DEMO42", "address": "192.168.1.2"}
        for responses, expected in (
            (["CIC-DEMO42"], [device]),
            ([None, "CIC-DEMO42"], [device]),
            ([None, None], []),
        ):
            with self.subTest(responses=responses), patch("discovery.probe_cic", side_effect=responses) as probe:
                self.assertEqual(await scan_lan(network, source), expected)
                self.assertEqual(probe.await_count, len(responses))
                if len(responses) == 2:
                    self.assertEqual(probe.await_args.args[2], RETRY_TIMEOUT)


if __name__ == "__main__":
    unittest.main()
