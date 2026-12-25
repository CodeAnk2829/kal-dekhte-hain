"""Keeps a page private to the browser that this Mac opened."""
import secrets
import socket
import webbrowser

import uvicorn
from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse

RULES = {
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


class Private:
    """Every request needs the token, a local address, and to come from our own page.

    Cookies are shared between ports, so each app needs its own cookie name.
    """

    def __init__(self, app, token: str, cookie: str):
        self.app, self.token, self.cookie = app, token, cookie

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return None  # nothing here uses web sockets

        async def send_with_rules(message):
            if message["type"] == "http.response.start":
                names = {name.lower().encode() for name in RULES}
                kept = [(name, value) for name, value in message.get("headers", []) if name.lower() not in names]
                message = {**message, "headers": kept + [(n.lower().encode(), v.encode()) for n, v in RULES.items()]}
            await send(message)

        answer = self._stop(Request(scope)) or self.app
        await answer(scope, receive, send_with_rules)

    def _stop(self, request: Request):
        """The answer to send instead of the page, or None if the request may go on."""
        refused = PlainTextResponse("Forbidden", 403)
        host = request.headers.get("host", "")
        if host.split(":")[0] not in ("127.0.0.1", "localhost"):
            return refused
        if request.method == "GET" and request.url.path == "/" and "token" in request.query_params:
            if not self._same(request.query_params["token"]):
                return refused
            response = RedirectResponse("/", 302)  # takes the token out of the address bar
            response.set_cookie(self.cookie, self.token, httponly=True, samesite="strict")
            return response
        if not self._same(request.cookies.get(self.cookie, "")):
            return refused
        ours = f"{request.url.scheme}://{host}"
        if request.method != "GET" and request.headers.get("origin", ours) != ours:
            return refused
        return None

    def _same(self, given: str) -> bool:
        return secrets.compare_digest(given.encode(), self.token.encode())


def protect(app: FastAPI, token: str, cookie: str) -> None:
    app.add_middleware(Private, token=token, cookie=cookie)


def new_app() -> FastAPI:
    """Without the pages that describe the API, which load code from other websites."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.closing = lambda: False
    return app


def serve(app: FastAPI, token: str, intro: str, goodbye: str) -> None:
    """Opens the page and runs until Control-C."""
    listener = socket.create_server(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}/?token={token}"
    # its log would show the token
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False, timeout_graceful_shutdown=3))
    app.state.closing = lambda: server.should_exit  # so live updates end by themselves
    print(f"{intro} Press Control-C here when you are done.\n{url}", flush=True)
    webbrowser.open(url)
    try:
        server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass
    print(f"\n{goodbye}")
