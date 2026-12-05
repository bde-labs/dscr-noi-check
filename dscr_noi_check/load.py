import json
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from .calc import debt_service, level_payment
from .model import (
    BASES,
    DEFAULT_TOLERANCE,
    IO_PAYMENTS,
    STATED_KEYS,
    STATED_KEYS_141,
    Deal,
    InputError,
    OneToFour,
    Program,
    Property,
    q2,
)


def read_text(raw: bytes, limit: int) -> str:
    if len(raw) > limit:
        raise InputError("larger than " + str(limit) + " bytes")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")


def obj(value: Any, what: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise InputError(what + " must be an object")
    return value


def dec(value: Any, what: str) -> Decimal:
    if isinstance(value, str):
        if value == "" or value.strip() != value or "_" in value or not value.isascii():
            raise InputError(what + " is not a number")
        try:
            value = Decimal(value)
        except InvalidOperation:
            raise InputError(what + " is not a number")
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise InputError(what + " must be a number")
    value = Decimal(value)
    if not value.is_finite():
        raise InputError(what + " must be finite")
    if value != 0 and (value.adjusted() > 12 or value.adjusted() < -12):
        raise InputError(what + " is out of range")
    return value


def money(data: Dict[str, Any], key: str, what: str, required: bool = False) -> Decimal:
    if data.get(key) is None:
        if required:
            raise InputError(what + " is missing " + key)
        return Decimal(0)
    d = dec(data[key], what + "." + key)
    if d < 0:
        raise InputError(what + "." + key + " must not be negative")
    return d


def positive(data: Dict[str, Any], key: str, what: str, least: int = 0) -> Decimal:
    if data.get(key) is None:
        raise InputError(what + " is missing " + key)
    d = dec(data[key], what + "." + key)
    if d <= 0:
        raise InputError(what + "." + key + " must be greater than zero")
    if d < least:
        raise InputError(what + "." + key + " must be at least " + str(least))
    return d


def rate(data: Dict[str, Any], key: str, what: str, required: bool) -> Optional[Decimal]:
    if data.get(key) is None:
        if required:
            raise InputError(what + " is missing " + key)
        return None
    d = dec(data[key], what + "." + key)
    if d <= 0 or d >= 1:
        raise InputError(what + "." + key + " must be between 0 and 1")
    return d


def need_rate(data: Dict[str, Any], key: str, what: str) -> Decimal:
    value = rate(data, key, what, True)
    if value is None:
        raise InputError(what + " is missing " + key)
    return value


def whole(data: Dict[str, Any], key: str, what: str, low: int, high: int, default: Optional[int] = None) -> int:
    if data.get(key) is None:
        if default is None:
            raise InputError(what + " is missing " + key)
        return default
    d = dec(data[key], what + "." + key)
    if d != d.to_integral_value() or d < low or d > high:
        raise InputError(what + "." + key + " must be a whole number from " + str(low) + " to " + str(high))
    return int(d)


def flag(data: Dict[str, Any], key: str, what: str) -> bool:
    value = data.get(key)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise InputError(what + "." + key + " must be true or false")
    return value


def ident(data: Dict[str, Any], what: str, seen: List[str]) -> str:
    value = data.get("id")
    if value is None:
        raise InputError(what + " is missing id")
    if not isinstance(value, str) or value == "" or not value.isascii() or ":" in value or "/" in value or " " in value:
        raise InputError(what + " id must be a plain ASCII string")
    if value in seen:
        raise InputError(what + " id " + value + " is used twice")
    seen.append(value)
    return value


def stated_values(data: Dict[str, Any], what: str, allowed: Any) -> Dict[str, Decimal]:
    raw = obj(data.get("stated") or {}, what + ".stated")
    out: Dict[str, Decimal] = {}
    for key in sorted(raw):
        if key not in allowed:
            raise InputError(what + ".stated has an unknown key " + key)
        if raw[key] is None:
            continue
        out[key] = dec(raw[key], what + ".stated." + key)
    if "breakeven_units" in out and (out["breakeven_units"] != out["breakeven_units"].to_integral_value()):
        raise InputError(what + ".stated.breakeven_units must be a whole number")
    return out


def load_program(raw: Any) -> Program:
    data = obj(raw if raw is not None else {}, "program")

    def pct(key: str, default: str) -> Decimal:
        if data.get(key) is None:
            return Decimal(default)
        d = dec(data[key], "program." + key)
        if d < 0 or d >= 1:
            raise InputError("program." + key + " must be from 0 up to 1")
        return d

    mode = data.get("io_dscr_payment", "amortizing")
    if mode not in IO_PAYMENTS:
        raise InputError("program.io_dscr_payment must be amortizing or interest_only")
    cap = dec(data["rent_cap_pct"], "program.rent_cap_pct") if data.get("rent_cap_pct") is not None else Decimal("1.20")
    if cap < 1 or cap > 10:
        raise InputError("program.rent_cap_pct must be from 1 to 10")
    reserve = money(data, "reserve_min_per_unit", "program") if data.get("reserve_min_per_unit") is not None else Decimal(200)
    return Program(
        pct("vacancy_floor_pct", "0.05"),
        pct("mgmt_fee_floor_pct", "0.03"),
        reserve,
        mode,
        cap,
        whole(data, "dscr_truncate_places", "program", 0, 8, 3),
    )


def load_property(item: Any, n: int, seen: List[str]) -> Property:
    what = "property " + str(n)
    data = obj(item, what)
    name = ident(data, what, seen)
    basis = data.get("dscr_basis", "ncf")
    if basis not in BASES:
        raise InputError(what + ".dscr_basis must be ncf or noi")
    cap = rate(data, "cap_rate", what, False)
    stated = stated_values(data, what, STATED_KEYS)
    if "value" in stated and cap is None:
        raise InputError(what + ".stated.value needs cap_rate")
    t3 = money(data, "t3_collections_annualized", what) if data.get("t3_collections_annualized") is not None else None
    reserve = money(data, "reserve_per_unit", what) if data.get("reserve_per_unit") is not None else None
    gross = money(data, "gross_rental_income", what, True)
    non_rev = money(data, "non_revenue_rent", what)
    if gross + non_rev <= 0:
        raise InputError(what + " needs gross rent above zero")
    return Property(
        name,
        whole(data, "units", what, 1, 100000),
        gross,
        non_rev,
        money(data, "premiums", what),
        money(data, "physical_vacancy", what),
        money(data, "concessions", what),
        money(data, "bad_debt", what),
        t3,
        money(data, "other_income", what),
        money(data, "opex_other", what),
        money(data, "mgmt_fee_actual", what),
        reserve,
        positive(data, "loan", what, 1),
        need_rate(data, "note_rate", what),
        rate(data, "floor_rate", what, False),
        whole(data, "amort_months", what, 1, 600),
        flag(data, "io", what),
        basis,
        cap,
        stated,
    )


def load_one_to_four(item: Any, n: int, seen: List[str]) -> OneToFour:
    what = "one_to_four " + str(n)
    data = obj(item, what)
    name = ident(data, what, seen)
    return OneToFour(
        name,
        positive(data, "lease_rent", what),
        positive(data, "market_rent", what),
        positive(data, "loan", what, 1),
        need_rate(data, "note_rate", what),
        whole(data, "amort_months", what, 1, 600),
        flag(data, "io", what),
        money(data, "taxes", what),
        money(data, "insurance", what),
        money(data, "assoc", what),
        stated_values(data, what, STATED_KEYS_141),
    )


def load_deal(text: str) -> Deal:
    try:
        raw = json.loads(text, parse_float=Decimal)
    except InvalidOperation:
        raise InputError("number is out of range")
    except (ValueError, RecursionError):
        raise InputError("not valid JSON")
    data = obj(raw, "file")
    tol = dec(data["tolerance"], "tolerance") if data.get("tolerance") is not None else DEFAULT_TOLERANCE
    if tol < 0:
        raise InputError("tolerance must not be negative")
    props = data.get("properties", [])
    ones = data.get("one_to_four", [])
    if not isinstance(props, list) or not isinstance(ones, list):
        raise InputError("properties and one_to_four must be lists")
    seen: List[str] = []
    deal = Deal(
        load_program(data.get("program")),
        tol,
        [load_property(p, n, seen) for n, p in enumerate(props, 1)],
        [load_one_to_four(p, n, seen) for n, p in enumerate(ones, 1)],
    )
    for p in deal.properties:
        ds = debt_service(deal.program, p)
        if ds["amortizing"] <= 0 or ds["interest_only"] <= 0:
            raise InputError("property " + p.ident + " loan is too small for a payment")
    for h in deal.one_to_four:
        if q2(level_payment(h.loan, h.note_rate, h.amort_months)) <= 0 or q2(h.loan * h.note_rate / 12) <= 0:
            raise InputError("one_to_four " + h.ident + " loan is too small for a payment")
    return deal
