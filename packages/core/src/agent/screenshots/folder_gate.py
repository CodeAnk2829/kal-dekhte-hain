"""The only code that opens the user's files.

Access covers one folder, by plain file name, and lasts until revoke().
The folder is held open from the moment it is granted, so moving it or
swapping it for a link later cannot redirect the agent somewhere else.
"""
import hashlib
import os
import stat
import threading
from datetime import datetime
from pathlib import Path

from ..models import ImageRef

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".heic")
MAX_IMAGES = 50
MAX_BYTES = 25 * 1024 * 1024


class AccessDenied(Exception):
    pass


class FolderGate:
    def __init__(self, root: Path):
        self._lock = threading.Lock()  # so Stop cannot close the folder mid-read
        self._folder: int | None = None
        self._listed: dict[str, str] = {}
        try:
            self._folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        except OSError as error:
            raise AccessDenied("That folder could not be opened.") from error

    def list_images(self) -> list[ImageRef]:
        """The newest images in the folder, without repeats, up to MAX_IMAGES."""
        dated = []
        with self._lock:
            folder = self._require_access()
            for name in filter(_is_image_name, os.listdir(folder)):
                try:
                    about = os.stat(name, dir_fd=folder, follow_symlinks=False)
                    dated.append((about.st_mtime, name, _saved(about)))
                except OSError:
                    continue

        images: dict[str, ImageRef] = {}
        for _, name, saved in sorted(dated, key=lambda image: (-image[0], image[1])):
            try:
                image_id = _content_id(self._read(name))
            except AccessDenied:
                self._raise_if_revoked()
                continue
            if image_id not in images:
                images[image_id] = ImageRef(image_id, name, saved)
            if len(images) == MAX_IMAGES:
                break
        self._listed = {image.name: image.id for image in images.values()}
        return list(images.values())

    def read_bytes(self, name: str) -> bytes:
        """One image's contents. Refused if it changed since it was listed."""
        data = self._read(name)
        if self._listed.get(name, _content_id(data)) != _content_id(data):
            raise AccessDenied("That image changed after it was listed.")
        return data

    def revoke(self) -> None:
        with self._lock:
            if self._folder is not None:
                os.close(self._folder)
                self._folder = None

    def _raise_if_revoked(self) -> None:
        with self._lock:
            self._require_access()

    def _require_access(self) -> int:
        if self._folder is None:
            raise AccessDenied("Access to the folder has ended.")
        return self._folder

    def _read(self, name: str) -> bytes:
        with self._lock:
            folder = self._require_access()
            if not _is_image_name(name):
                raise AccessDenied("Only images directly inside the folder can be read.")
            try:
                # NOFOLLOW refuses links; NONBLOCK stops a named pipe from hanging us.
                file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
                if not stat.S_ISREG(os.fstat(file).st_mode):
                    os.close(file)
                    raise AccessDenied("That is not a regular file.")
                with os.fdopen(file, "rb") as opened:
                    data = opened.read(MAX_BYTES + 1)
            except OSError as error:
                raise AccessDenied("That image could not be read.") from error
        if len(data) > MAX_BYTES:
            raise AccessDenied("That image is too large.")
        return data


def _is_image_name(name: str) -> bool:
    return (not name.startswith(".") and "/" not in name and "\0" not in name
            and name.lower().endswith(IMAGE_TYPES))


def _saved(about: os.stat_result) -> datetime:
    """When the image was saved. Editing it makes one of the two dates later, and copying it can too."""
    return datetime.fromtimestamp(min(about.st_mtime, getattr(about, "st_birthtime", about.st_mtime)))


def _content_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]
