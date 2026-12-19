"""Detect Portuguese personal data. Checksums cut false positives; confirmation stays with the user."""
import re

NIF_RE = re.compile(r"\b[1235689]\d{8}\b")
IBAN_RE = re.compile(r"\bPT\d{23}\b", re.I)
CC_RE = re.compile(r"\b\d{8}\s?\d\s?[A-Z]{2}\d\b", re.I)
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PHONE_RE = re.compile(r"(?:\+351\s?)?(?:9[1236]\d{7}|2\d{8})\b")
POSTAL_RE = re.compile(r"\b\d{4}-\d{3}\b")


def nif_ok(value):
    digits = [int(c) for c in value]
    total = sum(d * w for d, w in zip(digits[:8], range(9, 1, -1)))
    check = 11 - (total % 11)
    if check >= 10:
        check = 0
    return check == digits[8]


def iban_ok(value):
    text = re.sub(r"\s+", "", value.upper())
    if not re.fullmatch(r"PT\d{23}", text):
        return False
    rearranged = text[4:] + text[:4]
    numeric = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
    return int(numeric) % 97 == 1


def cc_ok(value):
    text = re.sub(r"\s+", "", value.upper())
    if not re.fullmatch(r"\d{9}[A-Z]{2}\d", text):
        return False
    weights = [9, 8, 7, 6, 5, 4, 3, 2]
    total = sum(int(text[i]) * weights[i] for i in range(8))
    check = 11 - (total % 11)
    if check >= 10:
        check = 0
    return check == int(text[8])


def find_pii(text):
    found = []
    for kind, pattern, check in (
        ("nif", NIF_RE, nif_ok),
        ("iban", IBAN_RE, iban_ok),
        ("cc", CC_RE, cc_ok),
        ("email", EMAIL_RE, lambda _: True),
        ("phone", PHONE_RE, lambda _: True),
        ("postal", POSTAL_RE, lambda _: True),
    ):
        for match in pattern.finditer(text or ""):
            value = match.group(0)
            if check(value):
                found.append({"kind": kind, "value": value, "start": match.start(), "end": match.end()})
    unique = []
    seen = set()
    for item in found:
        key = (item["kind"], item["value"].upper())
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique[:200]
