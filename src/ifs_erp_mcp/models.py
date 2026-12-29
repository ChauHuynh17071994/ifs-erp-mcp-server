"""Pydantic input models: every tool argument is validated before any SQL runs."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    field_validator,
    model_validator,
)

from .paging import decode_cursor

MAX_LIMIT = 200

CustomerOrderStatus = Literal[
    "Planned", "Released", "Reserved", "PartiallyDelivered", "Delivered", "Invoiced", "Cancelled"
]

_TEXT = Field(default=None, min_length=1, max_length=80)
_LIMIT = Field(default=50, ge=1, le=MAX_LIMIT)


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _iso(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError(f"expected ISO date YYYY-MM-DD, got {value!r}") from exc


class _DateRange(_Input):
    date_from: str | None = None
    date_to: str | None = None

    _check_dates = field_validator("date_from", "date_to")(classmethod(lambda cls, v: _iso(v)))

    @model_validator(mode="after")
    def _ordered(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must be on or before date_to")
        return self


class _Paged(_Input):
    """Adds ``cursor``; ``offset`` is decoded from it and bound to the other filters."""

    cursor: str | None = Field(default=None, max_length=200)
    _offset: int = PrivateAttr(default=0)

    def filters(self) -> dict:
        return self.model_dump(exclude={"cursor", "limit"})

    @model_validator(mode="after")
    def _decode_cursor(self):
        self._offset = decode_cursor(self.cursor, self.filters())
        return self

    @property
    def offset(self) -> int:
        return self._offset


class SearchCustomerOrdersInput(_DateRange, _Paged):
    customer: str | None = _TEXT
    status: CustomerOrderStatus | None = None
    limit: int = _LIMIT


class InventoryLevelInput(_Input):
    part_no: str = Field(pattern=r"^[A-Z]{1,4}-\d{1,6}$", description="e.g. P-101")
    site: str | None = Field(default=None, pattern=r"^[A-Z0-9]{2,10}$")

    @field_validator("part_no", "site", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class OpenPurchaseOrdersInput(_Paged):
    supplier: str | None = _TEXT
    overdue_only: bool = False
    as_of: str | None = None
    limit: int = _LIMIT

    _check_as_of = field_validator("as_of")(classmethod(lambda cls, v: _iso(v)))


class SupplierPerformanceInput(_DateRange):
    supplier: str | None = _TEXT


OPEN_CUSTOMER_ORDER_STATES = ("Planned", "Released", "Reserved", "PartiallyDelivered")


class CustomerOrderInput(_Input):
    order_no: str = Field(pattern=r"^CO-\d{1,6}$", description="e.g. CO-00049")

    @field_validator("order_no", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class InventoryShortagesInput(_Input):
    site: str | None = Field(default=None, pattern=r"^[A-Z0-9]{2,10}$")
    as_of: str | None = None
    limit: int = _LIMIT

    _check_as_of = field_validator("as_of")(classmethod(lambda cls, v: _iso(v)))

    @field_validator("site", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class PurchaseOrderInput(_Input):
    order_no: str = Field(pattern=r"^PO-\d{1,6}$", description="e.g. PO-00025")
    as_of: str | None = None

    _check_as_of = field_validator("as_of")(classmethod(lambda cls, v: _iso(v)))

    @field_validator("order_no", mode="before")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v
