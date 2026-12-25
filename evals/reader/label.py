"""A page on this Mac for marking which screenshots are worth studying.

    uv run python -m evals.reader.label

Nothing leaves this Mac, and no model has seen the images when you mark them.
"""
import csv
import os
import random
import secrets
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import Environment

from agent.models import GENRES, NOT_STUDY
from agent.screenshots.folder_gate import AccessDenied, FolderGate
from agent.screenshots.reader import prepare_image
from local_app.web.local import new_app, protect, serve
from evals.reader.grader import FOLDER, Label, load_labels

PAGE = Environment(autoescape=True).from_string("""<!doctype html>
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
  <p><a href="/show/0">Look through them again</a>, from the first to the last</p>
{% else %}
  <header>
    <span>Screenshot {{ index + 1 }} of {{ total }} · {{ done }} marked</span>
    <nav>
      {% if index %}<a href="/show/{{ index - 1 }}">Back</a>{% endif %}
      {% if index + 1 < total %}<a href="/show/{{ index + 1 }}">Next</a>{% endif %}
    </nav>
  </header>
  {% if chosen %}<p>Your mark: <b>{{ chosen }}</b>. If it's right, click Next.</p>{% endif %}
  <h1>Would you want this in your study plan? Pick its subject, or {{ not_study }}.</h1>
  <form method="post" action="/mark/{{ index }}">
    {% for genre in genres %}
      <button name="genre" value="{{ genre }}" aria-pressed="{{ 'true' if genre == chosen else 'false' }}">{{ genre }}</button>
    {% endfor %}
  </form>
  <img src="/image/{{ index }}" alt="Screenshot {{ index + 1 }}">
{% endif %}
</html>""")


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


def create_app(folder: Path, token: str, rng: random.Random) -> FastAPI:
    app = new_app()
    protect(app, token, "marking")
    gate = FolderGate(folder)
    names = sorted(image.name for image in gate.list_images())
    path = folder / "labels.csv"
    labels = {label.file: label for label in load_labels(path)}
    splits = assign_splits(names, rng, {name: label.split for name, label in labels.items()})

    def show(index: int | None):
        chosen = labels.get(names[index]) if index is not None else None
        return HTMLResponse(PAGE.render(
            index=index, total=len(names), done=sum(name in labels for name in names), folder=folder,
            genres=GENRES, not_study=NOT_STUDY, chosen=chosen.genre if chosen else None))

    def check(index: int) -> None:
        if not 0 <= index < len(names):
            raise HTTPException(404)

    @app.get("/")
    def start():
        unmarked = next((n for n, name in enumerate(names) if name not in labels), None)
        return show(None) if unmarked is None else RedirectResponse(f"/show/{unmarked}", 302)

    @app.get("/show/{index}")
    def show_one(index: int):
        check(index)
        return show(index)

    @app.get("/image/{index}")
    def image(index: int):
        check(index)
        try:
            return Response(prepare_image(gate.read_bytes(names[index])), media_type="image/jpeg")
        except (AccessDenied, ValueError):
            raise HTTPException(404) from None

    @app.post("/mark/{index}")
    async def mark(index: int, request: Request):
        check(index)
        genre = parse_qs((await request.body()).decode()).get("genre", [""])[0]
        if genre not in GENRES:
            raise HTTPException(400)
        labels[names[index]] = Label(names[index], genre, splits[names[index]])
        save_labels(path, list(labels.values()))
        return RedirectResponse(f"/show/{index + 1}" if index + 1 < len(names) else "/", 302)

    return app


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(24)
    serve(create_app(FOLDER, token, random.Random()), token,
          f"Screenshots folder: {FOLDER}\nOpening the marking page.", "Stopped. Your answers are saved.")


if __name__ == "__main__":
    main()
