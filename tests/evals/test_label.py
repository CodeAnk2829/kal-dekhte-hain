import random

import pytest

from evals.reader.grader import load_labels
from evals.reader.label import assign_splits, create_app
from tests.helpers import browser, picture


@pytest.fixture
def folder(tmp_path):
    for n in range(3):
        (tmp_path / f"post {n}.png").write_bytes(picture(f"Post number {n}"))
    return tmp_path


@pytest.fixture
def page(folder):
    client = browser(create_app(folder, "secret", random.Random(1)))
    client.get("/?token=secret")
    return client


def test_one_in_three_is_held_out():
    splits = assign_splits([str(n) for n in range(30)], random.Random(1))
    assert list(splits.values()).count("held") == 10


def test_needs_the_token_and_local_address(folder):
    client = browser(create_app(folder, "secret", random.Random(1)))
    assert client.get("/").status_code == 403
    assert client.get("/image/0").status_code == 403
    assert client.post("/mark/0", data={"genre": "Data"}).status_code == 403
    assert client.get("/?token=wrong").status_code == 403
    assert client.get("/?token=secret", headers={"Host": "evil.example"}).status_code == 403


def test_marking_saves_the_answer(page, folder):
    assert page.post("/mark/0", data={"genre": "AI/ML"}).status_code == 302
    labels = load_labels(folder / "labels.csv")
    assert len(labels) == 1 and labels[0].genre == "AI/ML" and labels[0].is_study


def test_changing_an_answer_keeps_its_group(page, folder):
    page.post("/mark/0", data={"genre": "AI/ML"})
    before = load_labels(folder / "labels.csv")[0]
    page.post("/mark/0", data={"genre": "Not study"})
    after, = load_labels(folder / "labels.csv")
    assert after.split == before.split and not after.is_study


def test_answers_survive_a_restart(page, folder):
    for n in range(3):
        page.post(f"/mark/{n}", data={"genre": "Data"})
    before = load_labels(folder / "labels.csv")
    again = browser(create_app(folder, "s2", random.Random(99)))
    assert "All 3 marked" in again.get("/?token=s2", follow_redirects=True).text
    assert load_labels(folder / "labels.csv") == before


def test_refuses_unknown_genre_and_image(page, folder):
    assert page.post("/mark/0", data={"genre": "Cooking"}).status_code == 400
    assert page.post("/mark/9", data={"genre": "Data"}).status_code == 404
    assert page.get("/image/9").status_code == 404
    assert not (folder / "labels.csv").exists()


def test_shows_the_picture_and_never_a_guess(page):
    html = page.get("/show/0").text
    assert "/image/0" in html and "Not study" in html
    assert page.get("/image/0").headers["content-type"] == "image/jpeg"


def test_empty_folder_has_a_message(tmp_path):
    client = browser(create_app(tmp_path, "secret", random.Random(1)))
    assert "No images yet" in client.get("/?token=secret", follow_redirects=True).text


def test_second_look_goes_through_every_screenshot_in_order(page):
    total = 0
    while page.get(f"/show/{total}").status_code == 200:
        page.post(f"/mark/{total}", data={"genre": "Data"})
        total += 1
    assert total > 1
    for n in range(total):
        after = page.post(f"/mark/{n}", data={"genre": "AI/ML"}).headers["location"]
        assert after == (f"/show/{n + 1}" if n + 1 < total else "/")
    assert f"All {total} marked" in page.get("/").text
