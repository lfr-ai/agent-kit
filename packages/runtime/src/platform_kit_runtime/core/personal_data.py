"""Danish CPR numbers: one validated value object and text masking; stdlib only.

A CPR number identifies a person, so it is personal data: never log, echo or
``repr`` it. ``CPR`` keeps its digits out of ``str`` and ``repr``;
``mask_cprs`` replaces every CPR-shaped token in free text before a sink sees
it, and ``contains_cpr`` lets identifier checks reject such values.

Extend:
    Add another personal-data shape as its own pattern and predicate here, then
    reject it where identifiers are accepted (``core.correlation`` and the
    console formatter); keep value objects frozen with ``repr=False`` fields.
"""

from dataclasses import dataclass, field
import re
from typing import Final, Self

MASKED_CPR: Final[str] = "******-****"

# Six digits, an optional hyphen, then four. Dates are not checked: replacement
# numbers add 60 to the day, and masking must not miss them.
_COMPACT = re.compile(r"[0-9]{10}")
_HYPHENATED = re.compile(r"([0-9]{6})-([0-9]{4})")
_EMBEDDED = re.compile(r"(?<![0-9A-Za-z])[0-9]{6}-?[0-9]{4}(?![0-9A-Za-z])")
_MASK_DIGITS = str.maketrans("0123456789", "*" * 10)
_DATE_LENGTH = 6


class CPRFormatError(ValueError):
    """Text is not a CPR number; the message never repeats the input."""

    def __init__(self) -> None:
        """Create the error with a fixed, value-free message."""
        super().__init__("expected a CPR number as DDMMYYXXXX or DDMMYY-XXXX")


@dataclass(frozen=True, slots=True, kw_only=True)
class CPR:
    """Validated CPR number in compact ``DDMMYYXXXX`` form.

    ``str`` and ``repr`` are masked; read ``digits`` or ``hyphenated`` only
    where the number itself is required, never for logs or error messages.

    Attributes:
        digits (str): Ten ASCII digits, ``DDMMYY`` then a four-digit serial.
    """

    digits: str = field(repr=False)

    def __post_init__(self) -> None:
        """Raise ``CPRFormatError`` unless ``digits`` is a compact CPR number."""
        if _COMPACT.fullmatch(self.digits) is None:
            raise CPRFormatError

    def __str__(self) -> str:
        """Return the fixed mask, so formatting never discloses the number."""
        return MASKED_CPR

    @classmethod
    def parse(cls, text: str, /) -> Self:
        """Return the CPR in compact or hyphenated ``text``; raise ``CPRFormatError``."""
        candidate = text.strip()
        hyphenated = _HYPHENATED.fullmatch(candidate)
        return cls(digits="".join(hyphenated.groups()) if hyphenated else candidate)

    @property
    def hyphenated(self) -> str:
        """The number as ``DDMMYY-XXXX``."""
        return f"{self.digits[:_DATE_LENGTH]}-{self.digits[_DATE_LENGTH:]}"


def contains_cpr(text: str) -> bool:
    """Return whether ``text`` holds a standalone CPR-shaped token."""
    return _EMBEDDED.search(text) is not None


def mask_cprs(text: str) -> str:
    """Return ``text`` with the digits of every standalone CPR-shaped token as ``*``.

    Separators are kept, so ``010190-1234`` becomes ``******-****``, matching
    the Django starter's ``mask_personal_data``.
    """
    return _EMBEDDED.sub(lambda match: match.group().translate(_MASK_DIGITS), text)
