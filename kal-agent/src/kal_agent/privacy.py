"""Flags images that look private, using only this Mac.

Nothing here uses the network. The check is a helper, not a guarantee: it will
miss some private images, so the user still approves every image that is sent.
"""
import re

import objc
import Vision
from Foundation import NSData

COULD_NOT_CHECK = "could not check"

_CODE_NAME = r"(?:otp|one[- ]time (?:password|passcode|code|pin)|(?:verification|security|login) code)"
_CODE = r"(?!(?:19|20)\d\d\b)\d{4,8}\b"  # four to eight digits, but not a year
_MONEY = r"(?:₹|rs\.?|inr)\s*[\d,]+"

# Values that follow "password" in code samples rather than being a password.
_NOT_A_PASSWORD = r"(?!(?:str|string|varchar|none|null|input|os\.|process\.|env|get|your|req|self|[<{$*(\[]))"

_CARD = re.compile(r"(?<![\d/])[2-6](?:[ -]?\d){12,15}(?![ -]?\d)")

_RULES = {
    "one-time code": [
        rf"\b{_CODE_NAME}\b\s*[:\-]?\s*{_CODE}",
        rf"\b{_CODE_NAME}\b[^\d\n]{{0,40}}\bis\s*:?\s*{_CODE}",
        rf"\b{_CODE}\s+is\s+(?:your|the)\b[^\n]{{0,40}}\b(?:otp|code|passcode)\b",
    ],
    "password": [
        rf"(?<![a-z])(?:password|passcode|passwd|pwd)\s*[:=]\s*[\"']?{_NOT_A_PASSWORD}\S{{4,}}",
        r"\b(?:password|passcode)\s+is\s+(?=\S*\d)\S{4,}",
    ],
    "API key": [
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bsk[-_][\w-]{20,}",
        r"\bgh[pousr]_[A-Za-z0-9]{16,}",
        r"\bxox[abprs]-[\w-]{10,}",
        r"\bAIza[\w-]{30,}",
        r"\btvly-[\w-]{10,}",
        r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}",
        r"-----BEGIN [A-Z ]*PRIVATE KEY",
        # A named secret set to a long value that contains a digit
        r"(?:secret|token|(?:api|access|secret|private)[_ -]?key)\s*[:=]\s*[\"']?(?=[\w-]*\d)[\w-]{16,}(?![\w(.])",
    ],
    "ID number": [
        r"(?-i:\b[A-Z]{5}\d{4}[A-Z]\b)",  # PAN
        # Aadhaar: three groups of four, not part of a longer number or a list of years
        r"(?<!\d)(?<!\d[ -])(?!(?:19|20)\d\d[ -](?:19|20)\d\d[ -])\d{4}[ -]\d{4}[ -]\d{4}(?![ -]?\d)",
        r"\b\d{3}-\d{2}-\d{4}\b",  # US social security number
    ],
    "bank details": [
        r"\bnet (?:pay|salary)\b\D{0,5}\d[\d,]{3,}",
        r"\b(?:available|account|current|closing|total) balance\b\D{0,15}\d",
        r"\ba/c\s*(?:no\.?)?\s*:?\s*[x*\d]{4,}",
        r"\baccount (?:number|no\.?)\s*:?\s*[x*\d]{6,}",
        r"\d,\d{3}[^\n]{0,30}\bdebited\b|\bdebited\b[^\n]{0,30}\d,\d{3}",
        rf"{_MONEY}[^\n]{{0,30}}\b(?:debited|credited)\b",
        rf"\b(?:debited|credited)\b[^\n]{{0,30}}{_MONEY}",
        r"(?-i:\b[A-Z]{4}0[A-Z0-9]{6}\b)",  # IFSC branch code
        r"\b[\w.-]+@(?:ok\w+|ybl|ibl|axl|paytm|upi)\b",
    ],
}
_RULES = {reason: [re.compile(rule, re.IGNORECASE) for rule in rules]
          for reason, rules in _RULES.items()}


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


def private_reasons(text: str) -> list[str]:
    """Why the text looks private, or an empty list."""
    reasons = ["card number"] if any(_is_card(m.group()) for m in _CARD.finditer(text)) else []
    return reasons + [reason for reason, rules in _RULES.items()
                      if any(rule.search(text) for rule in rules)]


def check_image(image: bytes) -> tuple[str, list[str]]:
    """The image's text and why it looks private. Flags anything it can't check."""
    try:
        text = recognise_text(image)
    except Exception:
        return "", [COULD_NOT_CHECK]
    return text, private_reasons(text)


def _is_card(number: str) -> bool:
    """The Luhn checksum that every real card number passes."""
    digits = [int(d) for d in number if d.isdigit()]
    doubled = [d * 2 - 9 if d > 4 else d * 2 for d in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0
