"""Reads the text in an image with macOS. Nothing leaves this Mac."""
import objc
import Vision
from Foundation import NSData

from agent.screenshots import privacy


def recognise_text(image: bytes) -> str:
    """The text in an image, read by macOS. Raises ValueError if it can't be read."""
    with objc.autorelease_pool():
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(
            NSData.dataWithBytes_length_(image, len(image)), None)
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setAutomaticallyDetectsLanguage_(True)
        ok, _ = handler.performRequests_error_([request], None)
        if not ok:
            raise ValueError("The image could not be read.")
        lines = (found.topCandidates_(1) for found in request.results() or [])
        return "\n".join(str(line[0].string()) for line in lines if line)


def check_image(image: bytes) -> tuple[str, list[str]]:
    """The image's text and why it looks private."""
    return privacy.check_image(image, recognise_text)
