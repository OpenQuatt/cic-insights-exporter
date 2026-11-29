"""CiC discovery, physical pairing and read-only access to Quatt Insights."""

import ipaddress
import json
import re
from dataclasses import dataclass
from datetime import date
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

import mobile_config as config


USER_AGENT = "OpenQuatt-CiC-Insights-Importer/0.1"


class ImporterError(Exception):
    """A message safe to display in the local interface."""


class HttpFailure(ImporterError):
    def __init__(self, operation: str, status: int, detail: str = "") -> None:
        self.status = status
        if status == 429:
            super().__init__("Quatt vraagt om minder aanvragen. Probeer het later opnieuw.")
        else:
            message = f"{operation} is mislukt (HTTP {status})."
            super().__init__(f"{message} {detail}" if detail else message)


def auth_failure_detail(error):
    """Classify an auth failure without retaining response bodies or credentials."""
    if error.code not in (401, 403):
        return ""
    if error.headers.get("cf-mitigated") == "challenge":
        return "De toegangspoort vraagt om een browsercontrole."
    content_type = error.headers.get_content_type()
    if content_type == "text/html":
        return "De server gaf een HTML-foutpagina in plaats van een API-antwoord."
    json_response = content_type == "application/json" or content_type.endswith("+json")
    plain_cloudflare = content_type == "text/plain" and error.headers.get("Server", "").casefold() == "cloudflare"
    if not json_response and not plain_cloudflare:
        return "De server gaf geen JSON-foutmelding."

    client_blocked = "Cloudflare blokkeert de HTTP-client (foutcode 1010)."
    try:
        body = error.read(4096)
        if plain_cloudflare:
            return client_blocked if body.strip() == b"error code: 1010" else "De server gaf geen JSON-foutmelding."
        payload = json.loads(body)
    except (ValueError, OSError):
        return "De server gaf geen leesbare JSON-foutmelding."
    if not isinstance(payload, dict):
        return "De server gaf geen herkenbare foutreden."
    if payload.get("cloudflare_error") is True and payload.get("error_code") in (1010, "1010"):
        return client_blocked

    values = [payload.get(key) for key in ("message", "error", "errorCode", "code", "error_description")]
    if isinstance(payload.get("error"), dict):
        values.extend(payload["error"].get(key) for key in ("message", "code", "status"))
    reason = " ".join(value.casefold().replace("_", " ").replace("-", " ")
                      for value in values if isinstance(value, str))
    if "app check" in reason or "appcheck" in reason or "attestation" in reason:
        return "De server meldt een probleem met de verificatie van de mobiele app."
    if any(marker in reason for marker in ("expired token", "token expired", "token has expired")):
        return "De server meldt dat het sessietoken is verlopen."
    if any(marker in reason for marker in ("invalid id token", "invalid token", "missing authentication token")):
        return "De server accepteert het sessietoken niet."
    if any(marker in reason for marker in ("access denied", "forbidden", "unauthorized", "permission denied")):
        return "De API weigert toegang zonder een specifiekere foutreden."
    return "De server gaf geen herkenbare foutreden."


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class JsonTransport:
    def __init__(self, *, ssl_context=None):
        self.opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=ssl_context))

    def request(self, method, url, *, operation, body=None, headers=None, timeout=15):
        request_headers = {"Accept": "application/json", "User-Agent": USER_AGENT, **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body, allow_nan=False).encode()
            request_headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=request_headers, method=method)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                data = response.read(8 * 1024 * 1024 + 1)
        except HTTPError as error:
            with error:
                detail = auth_failure_detail(error)
            raise HttpFailure(operation, error.code, detail) from None
        except (URLError, OSError):
            raise ImporterError(f"{operation} is mislukt. Controleer de netwerkverbinding.") from None
        if len(data) > 8 * 1024 * 1024:
            raise ImporterError(f"{operation} gaf een te groot antwoord.")
        try:
            return json.loads(data) if data else {}
        except (ValueError, UnicodeError):
            raise ImporterError(f"{operation} gaf geen geldig JSON-antwoord.") from None


@dataclass(frozen=True)
class Installation:
    id: str
    label: str
    insights_from: str | None = None


CIC_ID = re.compile(r"cic-[a-z0-9][a-z0-9-]{0,62}", re.IGNORECASE | re.ASCII)
INSTALLATION_ID = re.compile(r"INS-[a-z0-9][a-z0-9-]{0,79}", re.IGNORECASE | re.ASCII)


def cic_address(value: str):
    """Accept an explicit CiC ID or an IP literal on the local network."""
    value = value.strip()
    if CIC_ID.fullmatch(value):
        return value, None
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise ImporterError("Vul het lokale IP-adres of de CiC-ID in, bijvoorbeeld CIC-123456.") from None
    address = getattr(address, "ipv4_mapped", None) or address
    if (not address.is_private or address.is_loopback or address.is_unspecified
            or address.is_multicast or address.is_reserved or getattr(address, "scope_id", None)):
        raise ImporterError("Gebruik een IP-adres op je lokale netwerk of vul de CiC-ID in.")
    host = f"[{address}]" if address.version == 6 else str(address)
    return None, f"http://{host}:8080/beta/feed/data.json"


def required_string(data, key, operation):
    value = data.get(key) if isinstance(data, dict) else None
    if isinstance(value, str) and value.strip():
        return value
    raise ImporterError(f"Quatt gaf een onvolledig antwoord bij {operation}.")


def cic_id_from_feed(data):
    system = data.get("system") if isinstance(data, dict) else None
    hostname = system.get("hostName") if isinstance(system, dict) else None
    if isinstance(hostname, str) and CIC_ID.fullmatch(hostname):
        return hostname
    return None


class QuattClient:
    def __init__(self, transport=None, *, clock=monotonic, pause=sleep):
        self.transport = transport if transport is not None else JsonTransport()
        self.clock = clock
        self.pause = pause
        self.tokens = None
        self.profile_ready = False
        self.paired_cic = None

    def discover_cic(self, value):
        cic, url = cic_address(value)
        if cic:
            return cic
        data = self.transport.request("GET", url, operation="CiC zoeken", timeout=8)
        hostname = cic_id_from_feed(data)
        if hostname is None:
            raise ImporterError("Geen CiC-ID gevonden op dit adres. Controleer het adres of vul de CiC-ID in.")
        return hostname

    def firebase_headers(self):
        return {
            "X-Android-Cert": config.GOOGLE_ANDROID_CERT,
            "X-Android-Package": config.GOOGLE_ANDROID_PACKAGE,
            "X-Client-Version": config.GOOGLE_CLIENT_VERSION,
            "X-Firebase-GMPID": config.GOOGLE_APP_ID,
            "X-Firebase-Client": config.GOOGLE_FIREBASE_CLIENT,
        }

    def firebase_post(self, url, body, operation):
        return self.transport.request(
            "POST", f"{url}?{urlencode({'key': config.GOOGLE_API_KEY})}",
            operation=operation, body=body, headers=self.firebase_headers(),
        )

    def authenticate(self):
        if self.profile_ready:
            return
        if not self.tokens:
            self.tokens = self.create_mobile_session()
        self.mobile("PUT", "/me", operation="Mobiel profiel instellen",
                    body={"firstName": "OpenQuatt", "lastName": "Importer"})
        self.profile_ready = True

    def create_mobile_session(self):
        # Mobile sign-up sequence adapted from home-assistant-quatt (MIT).
        installed = self.transport.request(
            "POST", config.FIREBASE_INSTALLATIONS_URL, operation="Mobiele sessie starten",
            headers={
                "X-Android-Cert": config.GOOGLE_ANDROID_CERT,
                "X-Android-Package": config.GOOGLE_ANDROID_PACKAGE,
                "X-Firebase-Client": config.GOOGLE_FIREBASE_CLIENT,
                "X-Goog-Api-Key": config.GOOGLE_API_KEY,
            },
            body={
                "fid": config.GOOGLE_APP_INSTANCE_ID,
                "appId": config.GOOGLE_APP_ID,
                "authVersion": "FIS_v2",
                "sdkVersion": "a:19.0.1",
            },
        )
        auth = installed.get("authToken") if isinstance(installed, dict) else None
        firebase_token = required_string(auth, "token", "het starten van de mobiele sessie")
        self.transport.request(
            "POST", config.FIREBASE_REMOTE_CONFIG_URL, operation="Mobiele configuratie laden",
            headers={
                "X-Android-Cert": config.GOOGLE_ANDROID_CERT,
                "X-Android-Package": config.GOOGLE_ANDROID_PACKAGE,
                "X-Goog-Api-Key": config.GOOGLE_API_KEY,
                "X-Google-GFE-Can-Retry": "yes",
                "X-Goog-Firebase-Installations-Auth": firebase_token,
                "X-Firebase-RC-Fetch-Type": "BASE/1",
            },
            body={
                "appVersion": "1.42.0",
                "firstOpenTime": "2025-10-14T15:00:00.000Z",
                "timeZone": "Europe/Amsterdam",
                "appInstanceIdToken": firebase_token,
                "languageCode": "en-US",
                "appBuild": "964",
                "appInstanceId": config.GOOGLE_APP_INSTANCE_ID,
                "countryCode": "US",
                "analyticsUserProperties": {},
                "appId": config.GOOGLE_APP_ID,
                "platformVersion": "33",
                "sdkVersion": "23.0.1",
                "packageName": config.GOOGLE_ANDROID_PACKAGE,
            },
        )
        session = self.firebase_post(
            config.FIREBASE_SIGNUP_URL, {"clientType": "CLIENT_TYPE_ANDROID"},
            "Mobiel profiel aanmaken",
        )
        token = required_string(session, "idToken", "het aanmelden")
        refresh = required_string(session, "refreshToken", "het aanmelden")
        self.firebase_post(config.FIREBASE_ACCOUNT_INFO_URL, {"idToken": token}, "Mobiele sessie controleren")
        return token, refresh

    def mobile(self, method, path, *, operation, body=None, timeout=15):
        if not self.tokens:
            raise ImporterError("Koppel eerst je CiC.")

        def send():
            return self.transport.request(
                method, config.QUATT_API_BASE_URL + path, operation=operation,
                body=body, timeout=timeout, headers={"Authorization": f"Bearer {self.tokens[0]}"},
            )

        try:
            return send()
        except HttpFailure as error:
            if method != "GET" or error.status not in (401, 403):
                raise
        refreshed = self.firebase_post(
            config.FIREBASE_TOKEN_URL,
            {"grantType": "refresh_token", "refreshToken": self.tokens[1]},
            "Mobiele sessie vernieuwen",
        )
        self.tokens = (
            required_string(refreshed, "id_token", "het vernieuwen van de sessie"),
            required_string(refreshed, "refresh_token", "het vernieuwen van de sessie"),
        )
        return send()

    def pair(self, address, report):
        report("CiC zoeken…")
        cic = self.discover_cic(address)
        report("Verbinding maken met Quatt…")
        self.authenticate()
        if self.paired_cic != cic:
            self.mobile("POST", f"/me/cic/{quote(cic, safe='')}/requestPair",
                        operation="CiC-koppeling aanvragen", body={})
            deadline = self.clock() + 60
            report("Druk nu binnen 60 seconden op de knop van je CiC.", waiting_for_button=True)
            while (remaining := deadline - self.clock()) > 0:
                profile = self.mobile("GET", "/me", operation="CiC-koppeling controleren",
                                      timeout=min(remaining, 8))
                result = profile.get("result") if isinstance(profile, dict) else None
                ids = result.get("cicIds") if isinstance(result, dict) else None
                if isinstance(ids, list) and cic in ids and self.clock() <= deadline:
                    self.paired_cic = cic
                    break
                self.pause(min(2, max(0, deadline - self.clock())))
            else:
                raise ImporterError("De koppeltijd is verstreken. Start opnieuw en druk op de knop zodra de melding verschijnt.")
        report("Installaties ophalen…")
        response = self.mobile("GET", "/me/installations", operation="Installaties ophalen")
        records = response.get("result") if isinstance(response, dict) else None
        installations = {}
        for record in records if isinstance(records, list) else []:
            identifier = record.get("externalId") if isinstance(record, dict) else None
            if not isinstance(identifier, str) or not INSTALLATION_ID.fullmatch(identifier):
                continue
            label = record.get("name") or record.get("installationName")
            label = label.strip()[:120] if isinstance(label, str) else ""
            raw_date = record.get("insightsStartDate")
            try:
                insights_from = date.fromisoformat(str(raw_date)[:10]).isoformat()
            except ValueError:
                insights_from = None
            installations[identifier] = Installation(identifier, label or identifier, insights_from)
        if not installations:
            raise ImporterError("Quatt gaf geen gekoppelde installaties terug voor deze sessie.")
        return list(installations.values())

    def month(self, installation, month):
        query = urlencode({"from": month.isoformat(), "timeframe": "month", "advancedInsights": "true"})
        response = self.mobile(
            "GET", f"/me/installation/{quote(installation.id, safe='')}/insights?{query}",
            operation=f"Historie voor {month:%Y-%m} ophalen",
        )
        result = response.get("result") if isinstance(response, dict) else None
        graph = result.get("graph") if isinstance(result, dict) else None
        if not isinstance(graph, list):
            raise ImporterError(f"Quatt gaf geen herkenbare daggegevens voor {month:%Y-%m}.")
        return graph
