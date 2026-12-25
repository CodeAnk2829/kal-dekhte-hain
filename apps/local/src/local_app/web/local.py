"""Keeps a page private to the browser that this Mac opened."""
import logging
import secrets
import webbrowser

from flask import Flask, abort, redirect, request
from werkzeug.serving import make_server


def protect(app: Flask, token: str, cookie: str) -> None:
    """Every request needs the token, a local address, and to come from our own page.

    Cookies are shared between ports, so each app needs its own cookie name.
    """
    def same(given: str) -> bool:
        return secrets.compare_digest(given.encode(), token.encode())

    @app.before_request
    def check():
        if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
            abort(403)
        if request.method == "GET" and request.path == "/" and "token" in request.args:
            if not same(request.args["token"]):
                abort(403)
            response = redirect("/")  # takes the token out of the address bar
            response.set_cookie(cookie, token, httponly=True, samesite="Strict")
            return response
        if not same(request.cookies.get(cookie, "")):
            abort(403)
        ours = request.host_url.rstrip("/")
        if request.method != "GET" and request.headers.get("Origin", ours) != ours:
            abort(403)

    @app.after_request
    def lock_down(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response


def serve(app: Flask, token: str, intro: str, goodbye: str) -> None:
    """Opens the page and runs until Control-C."""
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # its log would show the token
    server = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}/?token={token}"
    print(f"{intro} Press Control-C here when you are done.\n{url}", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(f"\n{goodbye}")
