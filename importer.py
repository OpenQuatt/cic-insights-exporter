"""Run the standalone CiC Insights importer on loopback."""

import argparse
import hmac
import json
import secrets
import threading
import webbrowser
from dataclasses import asdict
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from discovery import find_local_cics
from history import TIMEZONE, export_history, period
from quatt import ImporterError, QuattClient, cic_address


ROOT = Path(__file__).resolve().parent
APP_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


class Session:
    def __init__(self, client_factory=QuattClient, *, discoverer=find_local_cics):
        self.client_factory = client_factory
        self.client = client_factory()
        self.discoverer = discoverer
        self.lock = threading.Lock()
        self.installations = {}
        self.discovered_cics = None
        self.result = None
        self.busy = False
        self.message = ""
        self.error = ""
        self.waiting_for_button = False

    @staticmethod
    def today():
        return datetime.now(ZoneInfo(TIMEZONE)).date()

    def snapshot(self):
        with self.lock:
            export = None
            if self.result is not None:
                result, installation = self.result
                export = {
                    "days": len(result["days"]),
                    "missing_days": result["missing_days"],
                    "start": result["query"]["from_date"],
                    "end": result["query"]["to_date"],
                    "installation": asdict(installation),
                }
            return {
                "busy": self.busy,
                "message": self.message,
                "error": self.error,
                "waiting_for_button": self.waiting_for_button,
                "discovered_cics": self.discovered_cics,
                "installations": [asdict(value) for value in self.installations.values()],
                "export": export,
                "today": self.today().isoformat(),
            }

    def report(self, message, *, waiting_for_button=False):
        with self.lock:
            self.message = message
            self.waiting_for_button = waiting_for_button

    def start(self, kind, data):
        with self.lock:
            if self.busy:
                raise ImporterError("Wacht tot de lopende actie klaar is.")
            if kind == "reset":
                self.client = self.client_factory()
                self.installations = {}
                self.discovered_cics = None
                self.result = None
                self.message = self.error = ""
                return
            if kind == "discover":
                self.discovered_cics = None
                arguments = ()
                message = "CiC zoeken op je lokale netwerk…"
            elif kind == "pair":
                address = data.get("address")
                if not isinstance(address, str) or len(address) > 80:
                    raise ImporterError("Vul het IP-adres of de ID van je CiC in.")
                cic_address(address)
                arguments = (address,)
                self.installations = {}
                message = "Verbinden…"
            else:
                identifier = data.get("installation")
                installation = self.installations.get(identifier) if isinstance(identifier, str) else None
                if installation is None:
                    raise ImporterError("Kies een gekoppelde installatie.")
                start, end = period(data.get("start"), data.get("end"), self.today())
                arguments = (installation, start, end)
                message = "Export voorbereiden…"
            if kind != "discover":
                self.result = None
            self.error = ""
            self.message = message
            self.busy = True
            threading.Thread(target=self.run, args=(kind, arguments), daemon=True).start()

    def run(self, kind, arguments):
        try:
            if kind == "discover":
                devices = self.discoverer()
                with self.lock:
                    self.discovered_cics = devices
                    if not devices:
                        self.message = "Geen CiC gevonden. Vul het IP-adres of de CiC-ID zelf in."
                    elif len(devices) == 1:
                        self.message = "CiC gevonden. Klik op Start koppeling."
                    else:
                        self.message = "Meerdere CiC's gevonden. Kies je CiC en start de koppeling."
            elif kind == "pair":
                installations = self.client.pair(*arguments, self.report)
                with self.lock:
                    self.installations = {entry.id: entry for entry in installations}
                    self.message = "CiC gekoppeld."
            else:
                result = export_history(self.client, *arguments, self.report)
                with self.lock:
                    self.result = (result, arguments[0])
                    self.message = "Je export staat klaar."
        except ImporterError as error:
            with self.lock:
                self.error = str(error)
                self.message = ""
        except Exception:
            with self.lock:
                self.error = "De actie is onverwacht afgebroken. Probeer het opnieuw."
                self.message = ""
        finally:
            with self.lock:
                self.waiting_for_button = False
                self.busy = False

    def download(self):
        with self.lock:
            if self.result is None or self.busy:
                return None
            result, _ = self.result
            query = result["query"]
            name = f"openquatt-insights-{query['from_date']}-{query['to_date']}.json"
            return name, json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2).encode() + b"\n"


class ImporterServer(ThreadingHTTPServer):
    def __init__(self, session=None, *, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.session = session if session is not None else Session()
        self.csrf = secrets.token_urlsafe(32)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *_args):
        pass

    def send_bytes(self, status, body, content_type, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                         "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def send_json(self, status, body):
        self.send_bytes(status, json.dumps(body, ensure_ascii=True).encode(), "application/json")

    def check_host(self):
        if self.headers.get("Host") == self.server.host:
            return True
        self.send_json(403, {"error": "Gebruik het lokale adres uit de terminal."})
        return False

    def do_GET(self):
        if not self.check_host():
            return
        if self.path == "/api/status":
            self.send_json(200, {"csrf": self.server.csrf, **self.server.session.snapshot()})
        elif self.path == "/download":
            download = self.server.session.download()
            if download is None:
                self.send_json(404, {"error": "Er staat nog geen export klaar."})
            else:
                filename, content = download
                self.send_bytes(200, content, "application/json", filename)
        elif self.path in ASSETS:
            name, content_type = ASSETS[self.path]
            content = (ROOT / name).read_bytes()
            if self.path == "/":
                content = content.replace(b"{{APP_VERSION}}", escape(APP_VERSION).encode("utf-8"), 1)
            self.send_bytes(200, content, content_type)
        else:
            self.send_json(404, {"error": "Pagina niet gevonden."})

    def do_POST(self):
        if not self.check_host():
            return
        if (self.headers.get("Origin") != self.server.origin
                or not hmac.compare_digest(self.headers.get("X-Importer-CSRF", "").encode(),
                                           self.server.csrf.encode())):
            self.send_json(403, {"error": "Open de importer in het lokale browservenster."})
            return
        if self.path not in ("/api/discover", "/api/pair", "/api/export", "/api/reset"):
            self.send_json(404, {"error": "Actie niet gevonden."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (not 0 < length <= 2048 or self.headers.get("Transfer-Encoding")
                    or self.headers.get_content_type() != "application/json"):
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError()
        except (ValueError, OSError, UnicodeError):
            self.send_json(400, {"error": "Ongeldige aanvraag."})
            return
        try:
            self.server.session.start(self.path.removeprefix("/api/"), data)
        except ImporterError as error:
            self.send_json(400, {"error": str(error)})
            return
        self.send_json(202, {"ok": True})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="Toon alleen het lokale adres.")
    parser.add_argument("--port", type=int, default=0, help="Gebruik deze lokale poort (standaard automatisch).")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Kies een poort tussen 0 en 65535.")
    try:
        Session.today()
    except ZoneInfoNotFoundError:
        parser.exit(1, "Tijdzonegegevens ontbreken. Installeer ze met: python -m pip install tzdata\n")
    with ImporterServer(port=args.port) as server:
        print(f"OpenQuatt CiC Insights: {server.origin}", flush=True)
        if not args.no_browser:
            webbrowser.open(server.origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
