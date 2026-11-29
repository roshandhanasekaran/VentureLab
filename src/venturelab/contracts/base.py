"""Shared wire types for VentureLab v1 records."""

import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
)

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32768)]
Verbatim = Annotated[str, StringConstraints(pattern=r"\S", min_length=1, max_length=32768)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Version = Annotated[int, Field(ge=1)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


def _integer_version(value: object) -> int:
    if type(value) is not int or value != 1:
        raise ValueError("schema_version must be the integer 1")
    return value


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("a timestamp must include its UTC offset")
    return value.astimezone(UTC)


Timestamp = Annotated[datetime, AfterValidator(_utc)]


def _decimal(value: object) -> Decimal:
    if not isinstance(value, (str, Decimal)):
        # Pydantic collects ValueError into a field error for callers.
        raise ValueError("encode a decimal as a string")  # noqa: TRY004
    if isinstance(value, str) and (len(value) > 96 or not re.fullmatch(_DECIMAL_PATTERN, value, re.ASCII)):
        raise ValueError("invalid decimal string")
    try:
        decimal = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    if not decimal.is_finite():
        raise ValueError("decimal must be finite")
    # Bound the serialized representation as well as the number of significant digits.
    if len(decimal.as_tuple().digits) > 38 or abs(decimal.as_tuple().exponent) > 38:
        raise ValueError("decimal exceeds supported precision or scale")
    return decimal


_DECIMAL_PATTERN = r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"
DecimalString = Annotated[
    Decimal,
    BeforeValidator(_decimal),
    PlainSerializer(lambda value: format(value, "f"), return_type=str),
    WithJsonSchema(
        {
            "type": "string",
            "format": "decimal",
            "maxLength": 96,
            "pattern": f"^{_DECIMAL_PATTERN}$",
        }
    ),
]


def _nonnegative(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("amount must be nonnegative")
    return value


Amount = Annotated[DecimalString, AfterValidator(_nonnegative)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, revalidate_instances="always")


class Record(StrictModel):
    schema_version: Annotated[Literal[1], BeforeValidator(_integer_version)]


class ProjectRecord(Record):
    project_id: Id


class EntityRef(StrictModel):
    """Reference to an immutable version inside the containing project."""

    record_type: Literal[
        "source",
        "chunk",
        "claim",
        "assumption",
        "decision",
        "finding",
        "artifact",
        "organisation",
        "signal",
        "relationship",
        "requirement",
    ]
    record_id: Id
    version: Version


class SourceRef(StrictModel):
    source_id: Id
    version: Version
    locator: Text
