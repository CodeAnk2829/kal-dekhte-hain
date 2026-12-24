"""All private data here is made up."""
import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from kal_agent import privacy
from kal_agent.privacy import check_image, private_reasons


SYSTEM_FONT = "/System/Library/Fonts/SFNS.ttf"  # has a rupee sign, unlike Pillow's own font


def picture(text, *, dark=False, size=34, kind="PNG"):
    ink, paper = ("white", "#15202b") if dark else ("black", "white")
    img = Image.new("RGB", (1200, 420), paper)
    ImageDraw.Draw(img).multiline_text((50, 50), text, fill=ink, spacing=18,
                                       font=ImageFont.truetype(SYSTEM_FONT, size))
    buf = io.BytesIO()
    img.save(buf, kind)
    return buf.getvalue()


@pytest.mark.parametrize("text,reason", [
    ("Card 4111 1111 1111 1111", "card number"),
    ("5555-5555-5555-4444 exp 04/29", "card number"),
    ("Your OTP is 482913", "one-time code"),
    ("Your OTP for login at Example Bank is 4829", "one-time code"),
    ("482913 is your Example verification code", "one-time code"),
    ("OTP: 482913", "one-time code"),
    ("Password: hunter2!", "password"),
    ("Username ankit\nPassword\n: Tr0ub4dor", "password"),
    ("the wifi password is guest1234", "password"),
    ("AKIAIOSFODNN7EXAMPLE", "API key"),
    ("OPENAI_API_KEY=sk-proj-abcdefghij1234567890ABCD", "API key"),
    ("-----BEGIN RSA PRIVATE KEY-----", "API key"),
    ("DB_PASSWORD=pg-secret-77", "password"),
    ("SECRET_KEY=9f8e7d6c5b4a39281706", "API key"),
    ("export TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0 123456789", "API key"),  # macOS can add a space
    ("Net pay ₹84,000", "bank details"),
    ("Net pay Ø84,000", "bank details"),  # the rupee sign is sometimes misread
    ("Ø1,250 debited", "bank details"),
    ("PAN ABCDE1234F", "ID number"),
    ("Aadhaar 1234 5678 9012", "ID number"),
    ("Available balance ₹52,300 A/c XX1234", "bank details"),
    ("Rs 5,000 debited from your account", "bank details"),
    ("INR 900.00 credited to a/c", "bank details"),
    ("Pay to someone@okhdfcbank", "bank details"),
])
def test_flags_private_text(text, reason):
    assert reason in private_reasons(text)


@pytest.mark.parametrize("text", [
    "",
    "Consistent hashing with 1024 virtual nodes",
    "How to store a password hash with bcrypt",
    "Your password is hashed before it is saved",
    "def login(username: str, password: str) -> bool:",
    "password = os.getenv('DB_PASSWORD')",
    "Set api_key=\"YOUR_API_KEY\" and run it",
    "token = tokenizer.decode(output_ids[0])",
    "access_token = create_access_token(user_id=1)",
    "Net pay is what is left after tax",
    "The account is debited first, then 2 events are sent",
    "Design an OTP service that handles 10000 requests a second",
    "Erlang/OTP 27 is out. What is new in OTP in 2026?",
    "Order ID 4111 1111 1111 1112",  # fails the card checksum
    "x.com/someone/status/2003456789012345678",
    "Revenue by year 2024 2025 2026",
    "Load balancer: 3 servers, 99.99% uptime, 12,400 likes",
    "Alan Turing is credited with 3 key ideas in computing",
    "How UPI handles 20 billion payments a month",
    "10:42 AM · Dec 24, 2026 · 1.2M Views · 4,381 Reposts",
])
def test_leaves_study_text_alone(text):
    assert private_reasons(text) == []


def test_each_reason_is_listed_once():
    assert private_reasons("Your OTP is 482913\nYour OTP is 113355") == ["one-time code"]


def test_unreadable_image_is_flagged():
    assert check_image(b"not an image") == ("", ["could not check"])


def test_unexpected_failure_is_flagged(monkeypatch):
    def broken(image):
        raise RuntimeError("boom")
    monkeypatch.setattr(privacy, "recognise_text", broken)
    assert check_image(b"x") == ("", ["could not check"])


@pytest.mark.parametrize("dark", [False, True])
def test_reads_and_flags_a_real_image(dark):
    text, reasons = check_image(picture("Example Bank\nYour OTP is 482913", dark=dark))
    assert "482913" in text and reasons == ["one-time code"]


def test_study_image_is_read_and_not_flagged():
    text, reasons = check_image(picture("Consistent hashing explained", kind="JPEG"))
    assert "consistent hashing" in text.lower() and reasons == []


def test_image_without_text_is_not_flagged():
    assert check_image(picture("")) == ("", [])
