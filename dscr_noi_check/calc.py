from decimal import ROUND_CEILING, ROUND_DOWN, Decimal
from typing import Dict, Optional

from .model import OneToFour, Program, Property, q2

ONE = Decimal(1)
TWELVE = Decimal(12)


def level_payment(loan: Decimal, rate: Decimal, months: int) -> Decimal:
    r = rate / TWELVE
    return loan * r / (ONE - (ONE + r) ** (-months))


def waterfall(prog: Program, p: Property) -> Dict[str, Decimal]:
    gpr = p.gross_rental_income + p.non_revenue_rent
    lines = p.physical_vacancy + p.concessions + p.bad_debt
    need = q2(prog.vacancy_floor_pct * gpr)
    if p.t3 is not None:
        need = max(need, gpr - p.t3)
    extra = max(need - lines, Decimal(0))
    physical = p.physical_vacancy + extra
    nri = gpr - p.premiums - (physical + p.concessions + p.bad_debt)
    egi = nri + p.other_income
    mgmt = q2(max(prog.mgmt_fee_floor_pct * egi, p.mgmt_fee_actual))
    noi = egi - mgmt - p.opex_other
    per_unit = max(p.reserve_per_unit if p.reserve_per_unit is not None else Decimal(0), prog.reserve_min_per_unit)
    reserves = per_unit * p.units
    return {
        "gpr": gpr,
        "physical": physical,
        "nri": nri,
        "egi": egi,
        "mgmt_fee": mgmt,
        "noi": noi,
        "reserves": reserves,
        "ncf": noi - reserves,
    }


def debt_service(prog: Program, p: Property) -> Dict[str, Decimal]:
    rate = max(p.note_rate, p.floor_rate if p.floor_rate is not None else Decimal(0))
    amortizing = q2(TWELVE * level_payment(p.loan, rate, p.amort_months))
    interest_only = q2(p.loan * rate)
    used = interest_only if p.io and prog.io_dscr_payment == "interest_only" else amortizing
    return {"rate": rate, "amortizing": amortizing, "interest_only": interest_only, "used": used}


def metrics(p: Property, w: Dict[str, Decimal], ads: Decimal) -> Dict[str, Decimal]:
    numerator = w["ncf"] if p.basis == "ncf" else w["noi"]
    ratio = (w["mgmt_fee"] + p.opex_other + ads) / (w["gpr"] + p.other_income)
    units = ((w["mgmt_fee"] + p.opex_other + ads) * p.units / (w["gpr"] + p.other_income)).to_integral_value(rounding=ROUND_CEILING)
    return {
        "dscr": numerator / ads,
        "debt_yield": w["noi"] / p.loan,
        "breakeven_occupancy": ratio,
        "breakeven_units": units,
    }


def value_at_cap(p: Property, noi: Decimal) -> Optional[Decimal]:
    if p.cap_rate is None:
        return None
    return q2(noi / p.cap_rate)


def qualifying_rent(prog: Program, lease: Decimal, market: Decimal) -> Decimal:
    if lease > market:
        return q2(min(lease, prog.rent_cap_pct * market))
    if market > lease:
        return q2(min(market, prog.rent_cap_pct * lease))
    return q2(lease)


def one_to_four(prog: Program, d: OneToFour) -> Dict[str, Decimal]:
    rent = qualifying_rent(prog, d.lease_rent, d.market_rent)
    principal_interest = q2(level_payment(d.loan, d.note_rate, d.amort_months))
    interest_only = q2(d.loan * d.note_rate / TWELVE)
    extras = q2(d.taxes) + q2(d.insurance) + q2(d.assoc)
    payment = (interest_only if d.io else principal_interest) + extras
    step = Decimal(1).scaleb(-prog.dscr_truncate_places)
    ratio = rent / payment
    return {
        "rent": rent,
        "payment": payment,
        "ratio": ratio,
        "dscr": ratio.quantize(step, rounding=ROUND_DOWN),
        "dscr_up": ratio.quantize(step),
    }
