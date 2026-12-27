"""ISO 6346 container number check."""

import re
import string

# Letters count from 10, skipping multiples of 11.
_VALUES = dict(zip(string.ascii_uppercase, (n for n in range(10, 39) if n % 11), strict=True))


def normalize(number: str) -> str:
    return re.sub(r"[\s-]", "", number).upper()


def is_valid(number: str) -> bool:
    if not re.fullmatch(r"[A-Z]{4}[0-9]{7}", number):
        return False
    total = sum((_VALUES[c] if c.isalpha() else int(c)) << i for i, c in enumerate(number[:10]))
    return total % 11 % 10 == int(number[10])
