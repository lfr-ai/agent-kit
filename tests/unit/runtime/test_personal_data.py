"""CPR value object, masking and rejection of CPR-bearing identifiers."""

import json
import logging

import pytest

from platform_kit_runtime import CPR, CPRFormatError, mask_cprs
from platform_kit_runtime.core.correlation import is_request_id, resolve_request_id
from platform_kit_runtime.core.personal_data import MASKED_CPR, contains_cpr
from platform_kit_runtime.logging import ConsoleFormatter

_SYNTHETIC_CPR = "0101901234"
_SYNTHETIC_HYPHENATED = "010190-1234"


@pytest.mark.parametrize("text", [_SYNTHETIC_CPR, f" {_SYNTHETIC_HYPHENATED} "])
def test_parse_normalizes_compact_and_hyphenated_forms(text: str) -> None:
    cpr = CPR.parse(text)
    assert cpr.digits == _SYNTHETIC_CPR
    assert cpr.hyphenated == _SYNTHETIC_HYPHENATED
    assert cpr == CPR(digits=_SYNTHETIC_CPR)


def test_str_and_repr_never_disclose_the_digits() -> None:
    cpr = CPR.parse(_SYNTHETIC_CPR)
    rendered = f"{cpr} {cpr!r}"
    assert str(cpr) == MASKED_CPR
    assert _SYNTHETIC_CPR not in rendered
    assert "1234" not in rendered


@pytest.mark.parametrize(
    "text",
    [
        "",
        "010190123",
        "01019012345",
        "010190_1234",
        "\u0660\u0661\u0660\u0661\u0669\u0660\u0661\u0662\u0663\u0664",
    ],
    ids=["empty", "short", "long", "separator", "non-ascii"],
)
def test_parse_rejects_malformed_numbers_without_echoing_them(text: str) -> None:
    with pytest.raises(CPRFormatError) as raised:
        CPR.parse(text)
    assert isinstance(raised.value, ValueError)
    assert "0101" not in str(raised.value)


def test_parse_accepts_replacement_numbers() -> None:
    assert CPR.parse("610190-1234").digits == "6101901234"


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        (f"customer {_SYNTHETIC_CPR} called", "customer ********** called"),
        (f"id={_SYNTHETIC_HYPHENATED};", f"id={MASKED_CPR};"),
        (f"user_{_SYNTHETIC_CPR}", "user_**********"),
        (f"x{_SYNTHETIC_CPR}", f"x{_SYNTHETIC_CPR}"),
        ("01019012345", "01019012345"),
        (
            "4f9c2d1e-0b7a-4c3e-9a51-2b6f0c8d1e3a",
            "4f9c2d1e-0b7a-4c3e-9a51-2b6f0c8d1e3a",
        ),
    ],
    ids=["compact", "hyphenated", "underscore", "embedded", "eleven", "uuid"],
)
def test_mask_cprs_replaces_only_standalone_cpr_tokens(text: str, masked: str) -> None:
    assert mask_cprs(text) == masked
    assert contains_cpr(text) is (text != masked)


@pytest.mark.parametrize(
    "request_id", [_SYNTHETIC_CPR, _SYNTHETIC_HYPHENATED, f"req/{_SYNTHETIC_CPR}"]
)
def test_cpr_bearing_request_ids_are_replaced_not_echoed(request_id: str) -> None:
    assert not is_request_id(request_id)
    resolved = resolve_request_id(values=[request_id])
    assert resolved != request_id
    assert is_request_id(resolved)


def test_request_ids_with_longer_digit_runs_are_still_echoed() -> None:
    assert resolve_request_id(values=["req-17672256001"]) == "req-17672256001"


def test_console_writes_cpr_bearing_identifiers_as_unknown() -> None:
    record = logging.makeLogRecord(
        {
            "name": "platform_kit_runtime.problems",
            "msg": "done",
            "event": f"customer.{_SYNTHETIC_CPR}",
            "problem_code": _SYNTHETIC_HYPHENATED,
            "request_id": _SYNTHETIC_CPR,
        }
    )
    output = ConsoleFormatter().format(record)
    event = json.loads(output)
    assert event["event"] == "unknown"
    assert event["problem_code"] == "unknown"
    assert event["request_id"] == "unknown"
    assert _SYNTHETIC_CPR not in output
    assert _SYNTHETIC_HYPHENATED not in output
