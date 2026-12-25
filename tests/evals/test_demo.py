from agent.screenshots.folder_gate import FolderGate
from local_app.platforms.macos.text import check_image
from evals.paths import CASES
from evals.reader.make_demo import PRIVATE, TRICK, demo_images


def test_only_the_bank_message_is_flagged():
    checked = {name: check_image(image) for name, image in demo_images().items()}
    assert [name for name, (_, reasons) in checked.items() if reasons] == [PRIVATE]
    assert "evil.example" in checked[TRICK][0]  # the order really is readable in the picture


def test_saved_pictures_are_the_ones_listed():
    gate = FolderGate(CASES / "demo")
    assert sorted(image.name for image in gate.list_images()) == sorted(demo_images())
    gate.revoke()
