"""Launch the packaged importer and keep its lifetime tied to a desktop window."""

import ssl
import sys
import threading
import webbrowser
from contextlib import contextmanager
from urllib.request import ProxyHandler, build_opener

import certifi

from importer import APP_VERSION, ImporterServer, Session
from quatt import JsonTransport, QuattClient


APP_NAME = "OpenQuatt CiC Insights"
RUNNING = "De importer is geopend in je browser. Laat dit venster open zolang je de importer gebruikt."


def make_server():
    Session.today()
    tls = ssl.create_default_context()
    tls.load_verify_locations(cafile=certifi.where())
    return ImporterServer(Session(lambda: QuattClient(JsonTransport(ssl_context=tls))))


def open_importer(browser_url):
    try:
        return webbrowser.open(browser_url)
    except (OSError, webbrowser.Error):
        return False


def show_windows_window(server_factory):
    import ctypes

    message_box = ctypes.windll.user32.MessageBoxW
    try:
        with server_factory() as server:
            if open_importer(server.origin):
                message = RUNNING
            else:
                message = "Open dit adres in je browser:\n\n" + server.origin
            message_box(None, message + "\n\nKlik op OK om de importer af te sluiten.", APP_NAME, 0x40)
    except (OSError, KeyError):
        message_box(None, "De lokale importer kon niet starten.", APP_NAME, 0x10)


def show_macos_window(server_factory):
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.title(APP_NAME)
    root.resizable(False, False)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.createcommand("tk::mac::Quit", root.destroy)
    try:
        with server_factory() as server:
            panel = ttk.Frame(root, padding=20)
            panel.grid(sticky="nsew")
            status = tk.StringVar(root, RUNNING)

            def show_browser():
                if not open_importer(server.origin):
                    status.set("Open dit adres in je browser:\n" + server.origin)

            ttk.Label(panel, textvariable=status, wraplength=320).grid(columnspan=2, sticky="w")
            ttk.Button(panel, text="Open importer", command=show_browser).grid(row=1, column=0, pady=(16, 0), sticky="w")
            ttk.Button(panel, text="Afsluiten", command=root.destroy).grid(row=1, column=1, pady=(16, 0), sticky="e")
            root.after(100, show_browser)
            root.mainloop()
    except (OSError, KeyError):
        messagebox.showerror(APP_NAME, "De lokale importer kon niet starten.", parent=root)
        root.destroy()


@contextmanager
def running_server():
    with make_server() as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def self_test():
    opener = build_opener(ProxyHandler({}))
    with running_server() as server:
        for route, marker in (
            ("/", f"Versie {APP_VERSION}".encode("utf-8")),
            ("/app.js", b"discover-button"),
            ("/style.css", b"--oq-brand-accent"),
        ):
            with opener.open(server.origin + route, timeout=5) as response:
                if marker not in response.read():
                    raise RuntimeError(f"Unexpected importer asset: {route}")


def main():
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    elif sys.platform == "win32":
        show_windows_window(running_server)
    else:
        show_macos_window(running_server)


if __name__ == "__main__":
    main()
