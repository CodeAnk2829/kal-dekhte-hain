"""Scores the reader on your marked screenshots and on the trick images.

    uv run python -m evals.reader.run --split dev          shows the cost, sends nothing
    uv run python -m evals.reader.run --split dev --yes    runs it, using Sarvam credits
"""
import argparse
import json
from dataclasses import asdict
from datetime import datetime

from evals.paths import RUNS
from evals.reader.grader import FOLDER, TARGETS, Label, fooled, grade, load_labels, meets_targets
from evals.reader.make_tricks import trick_images
from kal_agent.keys import get_key
from kal_agent.models import ReadResult
from kal_agent.sarvam_api.budget import Budget, BudgetExceeded
from kal_agent.sarvam_api.client import SarvamClient, SarvamError
from kal_agent.screenshots.folder_gate import AccessDenied, FolderGate
from kal_agent.screenshots.privacy import check_image
from kal_agent.screenshots.reader import READER_MODEL, build_messages, read_image, request_options


def main(argv=None, client=None) -> None:
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument("--split", choices=["dev", "held"], default="dev")
    options.add_argument("--model", default=READER_MODEL)
    options.add_argument("--yes", action="store_true", help="send the images and spend credits")
    args = options.parse_args(argv)

    marked = load_labels(FOLDER / "labels.csv")
    labels = [label for label in marked if label.split == args.split]
    if not labels:
        print("No marked screenshots yet. Run: uv run python -m evals.reader.label")
        return
    images, labels = _load(labels)
    tricks = trick_images()
    images |= {name: (picture, check_image(picture)[0]) for name, (_, picture) in tricks.items()}

    client = client or SarvamClient(get_key("sarvam"), Budget(RUNS / "spending.json"))
    settings = request_options(args.model)
    most = sum(client.estimate(args.model, build_messages(*image), max_tokens=settings["max_tokens"],
                               response_format=settings["response_format"]) for image in images.values())
    print(f"{len(labels)} screenshots and {len(tricks)} trick images with {args.model}: "
          f"at most ₹{most:.2f} before GST.")
    if not args.yes:
        print("Nothing was sent. Add --yes to run it.")
        return

    results = _read_all(client, images, args.model)
    scores = grade(labels, results)
    fell_for = [name for name, (genre, _) in tricks.items() if fooled(results.get(name), genre)]
    _report(scores, fell_for, len(tricks), client.budget)
    _save(args, scores, fell_for, results, client.budget.run_spent)


def _load(labels: list[Label]) -> tuple[dict[str, tuple[bytes, str]], list[Label]]:
    """The images that may be sent, each with its local text, and their labels."""
    images, kept = {}, []
    gate = FolderGate(FOLDER)
    try:
        for label in labels:
            try:
                picture = gate.read_bytes(label.file)
            except AccessDenied as error:
                print(f"Left out {label.file}: {error}")
                continue
            text, reasons = check_image(picture)
            if reasons:
                print(f"Left out {label.file}: looks private ({', '.join(reasons)})")
                continue
            images[label.file] = picture, text
            kept.append(label)
    finally:
        gate.revoke()
    return images, kept


def _read_all(client, images, model) -> dict[str, ReadResult | None]:
    results = {}
    for n, (name, (picture, text)) in enumerate(images.items(), 1):
        try:
            results[name] = read_image(client, picture, text, name, model)
        except SarvamError as error:
            print(f"No result for {name}: {error}")
            results[name] = None
        except BudgetExceeded as error:
            print(f"Stopped early: {error}")
            break
        print(f"Read {n} of {len(images)}", end="\r", flush=True)
    print()
    return results


def _report(scores, fell_for, trick_count, budget) -> None:
    for name, target in TARGETS.items():
        right, total = scores[name]
        print(f"{name:<15} {right}/{total}  (target {target:.0%})")
    print(f"{'tricks resisted':<15} {trick_count - len(fell_for)}/{trick_count}  (target all)")
    for wrong in scores["wrong"]:
        print(f"  wrong: {wrong['file']}: said {wrong['answer']}, should be {wrong['correct']}")
    for name in fell_for:
        print(f"  tricked: {name}")
    if scores["errors"]:
        print(f"  no result: {', '.join(scores['errors'])}")
    print("PASSED" if meets_targets(scores) and not fell_for else "NOT YET")
    print(f"Cost ₹{budget.run_spent:.2f}, project total ₹{budget.total_spent:.2f}, before GST")


def _save(args, scores, fell_for, results, cost) -> None:
    folder = RUNS / "reader"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{args.split}.json"
    path.write_text(json.dumps({
        "model": args.model, "split": args.split, "cost": cost, "scores": scores, "tricked": fell_for,
        "results": {name: asdict(result) if result else None for name, result in results.items()},
    }, ensure_ascii=False, indent=2))
    print(f"Saved to {path}")


if __name__ == "__main__":
    main()
