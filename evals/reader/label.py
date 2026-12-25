"""A page on this Mac for marking which screenshots are worth studying.

    uv run python -m evals.reader.label

Nothing leaves this Mac, and no model has seen the images when you mark them.
"""
import csv
import logging
import os
import random
import secrets
import webbrowser
from pathlib import Path

from flask import Flask, abort, redirect, render_template_string, request
from werkzeug.serving import make_server

from evals.reader.grader import FOLDER, Label, load_labels
from kal_agent.models import GENRES, NOT_STUDY
from kal_agent.screenshots.folder_gate import AccessDenied, FolderGate
from kal_agent.screenshots.reader import prepare_image

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Mark screenshots</title>
<style>
  :root { color-scheme: light dark }
  body { font: 16px/1.5 system-ui; margin: 0 auto; max-width: 1100px; padding: 16px }
  header { display: flex; justify-content: space-between; gap: 16px }
  h1 { font-size: 20px; margin: 8px 0 12px }
  form { display: flex; flex-wrap: wrap; gap: 8px }
  button { font: inherit; padding: 8px 16px; border: 1px solid #8888; border-radius: 8px;
           background: Canvas; color: CanvasText; cursor: pointer }
  button:hover { border-color: #2563eb }
  button[aria-pressed=true] { background: #2563eb; border-color: #2563eb; color: white }
  img { display: block; max-width: 100%; max-height: calc(100vh - 210px); margin: 16px auto 0;
        border: 1px solid #8884 }
</style>
{% if not total %}
  <h1>No images yet</h1>
  <p>Put your screenshots in this folder, then stop and start the marking page again:</p>
  <p><code>{{ folder }}</code></p>
{% elif index is none %}
  <h1>All {{ total }} marked</h1>
  <p>Your answers are saved. You can close this page and press Control-C in Terminal.</p>
  <p><a href="/show/0">Look through them again</a></p>
{% else %}
  <header>
    <span>Screenshot {{ index + 1 }} of {{ total }} · {{ done }} marked</span>
    <nav>
      {% if index %}<a href="/show/{{ index - 1 }}">Back</a>{% endif %}
      {% if index + 1 < total %}<a href="/show/{{ index + 1 }}">Skip</a>{% endif %}
    </nav>
  </header>
  <h1>Would you want this in your study plan? Pick its subject, or {{ not_study }}.</h1>
  <form method="post" action="/mark/{{ index }}">
    {% for genre in genres %}
      <button name="genre" value="{{ genre }}" aria-pressed="{{ 'true' if genre == chosen else 'false' }}">{{ genre }}</button>
    {% endfor %}
  </form>
  <img src="/image/{{ index }}" alt="Screenshot {{ index + 1 }}">
{% endif %}
</html>"""


def assign_splits(names: list[str], rng: random.Random, existing: dict[str, str] | None = None) -> dict[str, str]:
    """Puts a random third aside as "held". Names that already have a group keep it."""
    splits = {name: split for name, split in (existing or {}).items() if name in names}
    new = [name for name in names if name not in splits]
    wanted = max(0, round(len(names) / 3) - list(splits.values()).count("held"))
    held = set(rng.sample(new, min(wanted, len(new))))
    return splits | {name: "held" if name in held else "dev" for name in new}


def save_labels(path: Path, labels: list[Label]) -> None:
    draft = path.with_suffix(".tmp")
    with draft.open("w", newline="", encoding="utf-8") as file:
        rows = csv.writer(file)
        rows.writerow(["file", "is_study", "genre", "split"])
        rows.writerows([label.file, label.is_study, label.genre, label.split] for label in labels)
    os.replace(draft, path)


def create_app(folder: Path, token: str, rng: random.Random) -> Flask:
    app = Flask(__name__)
    gate = FolderGate(folder)
    names = sorted(image.name for image in gate.list_images())
    path = folder / "labels.csv"
    labels = {label.file: label for label in load_labels(path)}
    splits = assign_splits(names, rng, {name: label.split for name, label in labels.items()})

    def show(index: int | None):
        chosen = labels.get(names[index]) if index is not None else None
        return render_template_string(
            PAGE, index=index, total=len(names), done=sum(name in labels for name in names), folder=folder,
            genres=GENRES, not_study=NOT_STUDY, chosen=chosen.genre if chosen else None)

    @app.before_request
    def only_this_browser():
        if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
            abort(403)
        given = request.args.get("token", "") if request.path == "/" else ""
        if not secrets.compare_digest((given or request.cookies.get("token", "")).encode(), token.encode()):
            abort(403)

    @app.after_request
    def lock_down(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def start():
        if "token" in request.args:
            response = redirect("/")
            response.set_cookie("token", token, httponly=True, samesite="Strict")
            return response
        unmarked = next((n for n, name in enumerate(names) if name not in labels), None)
        return show(None) if unmarked is None else redirect(f"/show/{unmarked}")

    @app.get("/show/<int:index>")
    def show_one(index):
        return show(index) if index < len(names) else abort(404)

    @app.get("/image/<int:index>")
    def image(index):
        if index >= len(names):
            abort(404)
        try:
            return prepare_image(gate.read_bytes(names[index])), {"Content-Type": "image/jpeg"}
        except (AccessDenied, ValueError):
            abort(404)

    @app.post("/mark/<int:index>")
    def mark(index):
        genre = request.form.get("genre")
        if index >= len(names):
            abort(404)
        if genre not in GENRES:
            abort(400)
        labels[names[index]] = Label(names[index], genre, splits[names[index]])
        save_labels(path, list(labels.values()))
        return redirect("/")

    return app


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # its log would show the token
    token = secrets.token_urlsafe(24)
    server = make_server("127.0.0.1", 0, create_app(FOLDER, token, random.Random()))
    url = f"http://127.0.0.1:{server.server_port}/?token={token}"
    print(f"Screenshots folder: {FOLDER}\nOpening the marking page. Press Control-C here when you are done.\n{url}",
          flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. Your answers are saved.")


if __name__ == "__main__":
    main()
