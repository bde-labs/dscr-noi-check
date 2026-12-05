from decimal import Decimal
from typing import List

from .calc import debt_service, metrics, one_to_four, value_at_cap, waterfall
from .model import Deal, Finding, fmt, fmt_ratio, q2


def audit(deal: Deal) -> List[Finding]:
    found: List[Finding] = []
    prog = deal.program
    tol = deal.tolerance

    def add(where: str, check: str, severity: str, message: str) -> None:
        found.append(Finding(where, check, severity, message))

    for p in deal.properties:
        st = p.stated
        w = waterfall(prog, p)
        if p.reserve_per_unit is not None and p.reserve_per_unit < prog.reserve_min_per_unit:
            add(p.ident, "noi-waterfall", "error", "reserve per unit " + fmt(p.reserve_per_unit) + " is below the minimum " + fmt(prog.reserve_min_per_unit) + "; reserves use the minimum")
        names = (("gpr", "gross potential rent"), ("nri", "net rental income"), ("egi", "effective gross income"), ("mgmt_fee", "management fee"), ("noi", "NOI"), ("reserves", "reserves"), ("ncf", "net cash flow"))
        for key, label in names:
            if key in st and q2(st[key]) != q2(w[key]):
                add(p.ident, "noi-waterfall", "error", label + " stated " + fmt(st[key]) + ", expected " + fmt(w[key]))
        if "noi" in st and q2(st["noi"]) != q2(w["noi"]) and q2(st["noi"]) == q2(w["ncf"]):
            add(p.ident, "noi-waterfall", "warning", "stated NOI equals the net cash flow " + fmt(w["ncf"]) + "; reserves belong below NOI")
        ds = debt_service(prog, p)
        ads = ds["used"]
        if "annual_debt_service" in st and q2(st["annual_debt_service"]) != ads:
            basis = "interest-only" if ads == ds["interest_only"] and p.io else "amortizing"
            add(p.ident, "debt-service", "error", "annual debt service stated " + fmt(st["annual_debt_service"]) + ", expected " + fmt(ads) + " (" + basis + " payment at " + fmt_ratio(ds["rate"]) + ")")
            other = ds["interest_only"] if basis == "amortizing" else ds["amortizing"]
            if p.io and q2(st["annual_debt_service"]) == other:
                add(p.ident, "debt-service", "warning", "the stated value equals the " + ("interest-only" if basis == "amortizing" else "amortizing") + " payment; this program uses the " + basis + " payment")
        m = metrics(p, w, ads)
        got = m["dscr"]
        if "dscr" in st and abs(st["dscr"] - got) > tol:
            note = ""
            options = [("the interest-only payment", (w["ncf"] if p.basis == "ncf" else w["noi"]) / ds["interest_only"]), ("the amortizing payment", (w["ncf"] if p.basis == "ncf" else w["noi"]) / ds["amortizing"]), ("NOI instead of net cash flow" if p.basis == "ncf" else "net cash flow instead of NOI", (w["noi"] if p.basis == "ncf" else w["ncf"]) / ads)]
            for label, value in options:
                if abs(value - got) > tol and abs(st["dscr"] - value) <= tol:
                    note = " (this uses " + label + ")"
                    break
            add(p.ident, "dscr-metrics", "error", "DSCR stated " + fmt_ratio(st["dscr"]) + ", expected " + fmt_ratio(got) + " (" + p.basis + " over " + fmt(ads) + ")" + note)
        want = m["debt_yield"]
        if "debt_yield" in st and abs(st["debt_yield"] - want) > tol:
            add(p.ident, "dscr-metrics", "error", "debt yield stated " + fmt_ratio(st["debt_yield"]) + ", expected " + fmt_ratio(want))
        value = value_at_cap(p, w["noi"])
        if "value" in st and value is not None and q2(st["value"]) != value:
            add(p.ident, "dscr-metrics", "error", "value stated " + fmt(st["value"]) + ", expected " + fmt(value))
        occ = m["breakeven_occupancy"]
        units = m["breakeven_units"]
        if "breakeven_occupancy" in st and abs(st["breakeven_occupancy"] - occ) > tol:
            add(p.ident, "dscr-metrics", "error", "break-even occupancy stated " + fmt_ratio(st["breakeven_occupancy"]) + ", expected " + fmt_ratio(occ))
        if "breakeven_units" in st and st["breakeven_units"] != units:
            note = " (rounded down; units round up)" if st["breakeven_units"] < units else ""
            add(p.ident, "dscr-metrics", "error", "break-even units stated " + str(int(st["breakeven_units"])) + ", expected " + str(int(units)) + note)
    for d in deal.one_to_four:
        st = d.stated
        r = one_to_four(prog, d)
        if "qualifying_rent" in st and q2(st["qualifying_rent"]) != r["rent"]:
            add(d.ident, "one-to-four", "error", "qualifying rent stated " + fmt(st["qualifying_rent"]) + ", expected " + fmt(r["rent"]))
        if "payment" in st and q2(st["payment"]) != r["payment"]:
            add(d.ident, "one-to-four", "error", "payment stated " + fmt(st["payment"]) + ", expected " + fmt(r["payment"]) + (" (interest-only plus taxes, insurance and dues)" if d.io else " (principal and interest plus taxes, insurance and dues)"))
        if "dscr" in st and st["dscr"] != r["dscr"]:
            note = " (this rounds up; the ratio is truncated)" if st["dscr"] == r["dscr_up"] else ""
            add(d.ident, "one-to-four", "error", "DSCR stated " + fmt_ratio(st["dscr"]) + ", expected " + fmt_ratio(r["dscr"]) + " (rent " + fmt(r["rent"]) + " over payment " + fmt(r["payment"]) + ", truncated to " + str(prog.dscr_truncate_places) + " places)" + note)
    return found
