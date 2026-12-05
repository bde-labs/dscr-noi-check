from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, getcontext
from typing import Dict, List, Optional

getcontext().prec = 60

NL = chr(10)
MAX_BYTES = 1000000
CENT = Decimal("0.01")
MICRO = Decimal("0.000001")
DEFAULT_TOLERANCE = Decimal("0.0001")
BASES = ("ncf", "noi")
IO_PAYMENTS = ("amortizing", "interest_only")
STATED_KEYS = (
    "gpr",
    "nri",
    "egi",
    "mgmt_fee",
    "noi",
    "reserves",
    "ncf",
    "annual_debt_service",
    "dscr",
    "debt_yield",
    "value",
    "breakeven_occupancy",
    "breakeven_units",
)
STATED_KEYS_141 = ("qualifying_rent", "payment", "dscr")


class InputError(Exception):
    pass


def q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    if value.adjusted() > 40:
        return format(value, ".6e")
    return format(q2(value), "f")


def fmt_ratio(value: Decimal) -> str:
    if value.adjusted() > 40:
        return format(value, ".6e")
    text = format(value.quantize(MICRO, rounding=ROUND_HALF_UP), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


@dataclass
class Program:
    vacancy_floor_pct: Decimal
    mgmt_fee_floor_pct: Decimal
    reserve_min_per_unit: Decimal
    io_dscr_payment: str
    rent_cap_pct: Decimal
    dscr_truncate_places: int


@dataclass
class Property:
    ident: str
    units: int
    gross_rental_income: Decimal
    non_revenue_rent: Decimal
    premiums: Decimal
    physical_vacancy: Decimal
    concessions: Decimal
    bad_debt: Decimal
    t3: Optional[Decimal]
    other_income: Decimal
    opex_other: Decimal
    mgmt_fee_actual: Decimal
    reserve_per_unit: Optional[Decimal]
    loan: Decimal
    note_rate: Decimal
    floor_rate: Optional[Decimal]
    amort_months: int
    io: bool
    basis: str
    cap_rate: Optional[Decimal]
    stated: Dict[str, Decimal] = field(default_factory=dict)


@dataclass
class OneToFour:
    ident: str
    lease_rent: Decimal
    market_rent: Decimal
    loan: Decimal
    note_rate: Decimal
    amort_months: int
    io: bool
    taxes: Decimal
    insurance: Decimal
    assoc: Decimal
    stated: Dict[str, Decimal] = field(default_factory=dict)


@dataclass
class Deal:
    program: Program
    tolerance: Decimal
    properties: List[Property]
    one_to_four: List[OneToFour]


@dataclass
class Finding:
    where: str
    check: str
    severity: str
    message: str
