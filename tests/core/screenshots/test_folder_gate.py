import io
import os
import sys
import threading
from datetime import datetime, timedelta

import pytest
from PIL import Image

from agent.screenshots import folder_gate
from agent.screenshots.folder_gate import AccessDenied, FolderGate


@pytest.fixture
def unique_png():
    def make(n):
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (n % 256, n // 256, 7)).save(buf, "PNG")
        return buf.getvalue()
    return make


@pytest.fixture
def png(unique_png):
    return unique_png(0)


@pytest.fixture
def root(tmp_path, png):
    folder = tmp_path / "granted"
    (folder / "sub").mkdir(parents=True)
    (folder / "a.png").write_bytes(png)
    (folder / "sub" / "a.png").write_bytes(png)
    return folder


@pytest.fixture
def outside_png(tmp_path, unique_png):
    path = tmp_path / "secret.png"
    path.write_bytes(unique_png(999))
    return path


@pytest.fixture
def gate(root):
    gate = FolderGate(root)
    yield gate
    gate.revoke()


def names(gate):
    return [image.name for image in gate.list_images()]


def test_reads_an_image_in_the_folder(gate, png):
    assert names(gate) == ["a.png"]
    assert gate.read_bytes("a.png") == png


@pytest.mark.parametrize(
    "name", ["../secret.png", "/etc/passwd", "sub/a.png", "./a.png", "..", ".", "", "a.png\0.txt"])
def test_refuses_anything_but_a_plain_name(gate, outside_png, name):
    with pytest.raises(AccessDenied):
        gate.read_bytes(name)


def test_refuses_absolute_path_to_a_real_image(gate, outside_png):
    with pytest.raises(AccessDenied):
        gate.read_bytes(str(outside_png))


def test_refuses_symlink_pointing_outside(gate, root, outside_png):
    (root / "link.png").symlink_to(outside_png)
    assert "link.png" not in names(gate)
    with pytest.raises(AccessDenied):
        gate.read_bytes("link.png")


def test_folder_swapped_for_another_after_consent(gate, root, tmp_path, unique_png):
    other = tmp_path / "other"
    other.mkdir()
    (other / "private.png").write_bytes(unique_png(5))
    root.rename(tmp_path / "moved")
    root.symlink_to(other)
    assert names(gate) == ["a.png"]
    with pytest.raises(AccessDenied):
        gate.read_bytes("private.png")


def test_refuses_file_changed_after_it_was_listed(gate, root, unique_png):
    gate.list_images()
    (root / "a.png").write_bytes(unique_png(42))
    with pytest.raises(AccessDenied):
        gate.read_bytes("a.png")


def test_refuses_after_revoke(gate):
    gate.revoke()
    with pytest.raises(AccessDenied):
        gate.read_bytes("a.png")
    with pytest.raises(AccessDenied):
        gate.list_images()
    gate.revoke()  # stopping twice is harmless


def test_macos_screenshot_name_works(gate, root, unique_png):
    name, png = "Screenshot 2026-12-25 at 9.41.07\u202fAM.png", unique_png(1)
    (root / name).write_bytes(png)
    assert name in names(gate)
    assert gate.read_bytes(name) == png


def test_identical_files_listed_once(gate, root, png):
    (root / "x.png").write_bytes(png)
    (root / "y.png").write_bytes(png)
    ids = [image.id for image in gate.list_images()]
    assert len(ids) == 1


def test_lists_only_images_and_at_most_50(gate, root, unique_png):
    (root / "notes.txt").write_text("x")
    for n in range(1, 61):
        (root / f"{n}.png").write_bytes(unique_png(n))
    images = names(gate)
    assert len(images) == 50 and all(name.endswith(".png") for name in images)


def test_newest_first(gate, root, unique_png):
    (root / "old.jpg").write_bytes(unique_png(2))
    os.utime(root / "old.jpg", (1, 1))
    (root / "new.HEIC").write_bytes(unique_png(3))
    os.utime(root / "new.HEIC", (4_000_000_000, 4_000_000_000))
    assert names(gate) == ["new.HEIC", "a.png", "old.jpg"]


def test_saved_date_is_the_earlier_of_the_two_on_the_file(gate, root, unique_png):
    (root / "copied.png").write_bytes(unique_png(2))
    os.utime(root / "copied.png", (1_600_000_000, 1_600_000_000))
    saved = {image.name: image.saved for image in gate.list_images()}
    assert saved["copied.png"] == datetime.fromtimestamp(1_600_000_000)
    assert abs(datetime.now() - saved["a.png"]) < timedelta(minutes=1)


@pytest.mark.skipif(sys.platform != "darwin", reason="other systems don't keep the date a file was made")
def test_editing_an_image_does_not_change_its_saved_date(gate, root):
    os.utime(root / "a.png", (4_000_000_000, 4_000_000_000))
    image, = gate.list_images()
    assert abs(datetime.now() - image.saved) < timedelta(minutes=1)


def test_refuses_other_file_types_and_hidden_files(gate, root, png):
    for name in ["notes.txt", "._a.png", ".hidden.png"]:
        (root / name).write_bytes(png)
        with pytest.raises(AccessDenied):
            gate.read_bytes(name)
    assert names(gate) == ["a.png"]


def test_folder_or_pipe_named_like_an_image(gate, root):
    (root / "folder.png").mkdir()
    os.mkfifo(root / "pipe.png")  # opening this carelessly would hang forever
    assert names(gate) == ["a.png"]
    for name in ["folder.png", "pipe.png"]:
        with pytest.raises(AccessDenied):
            gate.read_bytes(name)


def test_refuses_oversized_file(gate, root, monkeypatch, png):
    monkeypatch.setattr(folder_gate, "MAX_BYTES", len(png) - 1)
    assert names(gate) == []
    with pytest.raises(AccessDenied):
        gate.read_bytes("a.png")


def test_missing_file_and_missing_folder(gate, tmp_path):
    with pytest.raises(AccessDenied):
        gate.read_bytes("gone.png")
    with pytest.raises(AccessDenied):
        FolderGate(tmp_path / "nowhere")


def test_file_that_fails_while_reading_is_skipped(gate, root, unique_png, monkeypatch):
    (root / "cloud.png").write_bytes(unique_png(8))
    bad = (root / "cloud.png").stat().st_ino
    real = os.fdopen

    def fdopen(file, mode):
        if os.fstat(file).st_ino == bad:
            os.close(file)
            raise OSError("could not download")
        return real(file, mode)

    monkeypatch.setattr(folder_gate.os, "fdopen", fdopen)
    assert names(gate) == ["a.png"]
    with pytest.raises(AccessDenied):
        gate.read_bytes("cloud.png")


def test_revoke_waits_for_a_read_in_progress(gate, monkeypatch):
    reading, finish = threading.Event(), threading.Event()
    real = os.open

    def slow_open(*args, **options):
        reading.set()
        finish.wait(5)
        return real(*args, **options)

    monkeypatch.setattr(folder_gate.os, "open", slow_open)
    reader = threading.Thread(target=gate.read_bytes, args=("a.png",))
    reader.start()
    reading.wait(5)
    stopper = threading.Thread(target=gate.revoke)
    stopper.start()
    stopper.join(0.1)
    assert stopper.is_alive()
    finish.set()
    reader.join(5)
    stopper.join(5)
    with pytest.raises(AccessDenied):
        gate.read_bytes("a.png")
