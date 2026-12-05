import contextlib
import copy
import io
import json
import os
import unittest
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from dscr_noi_check import cli
from dscr_noi_check.calc import debt_service, metrics, one_to_four, value_at_cap, waterfall
from dscr_noi_check.checks import audit
from dscr_noi_check.load import load_deal
from dscr_noi_check.model import Deal, Finding, fmt

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")
D = Decimal
Raw = Dict[str, Any]


def prop(ident: str = "a", stated: Optional[Raw] = None, **over: Any) -> Raw:
    out: Raw = {
        "id": ident,
        "units": 24,
        "gross_rental_income": "360000",
        "physical_vacancy": "30000",
        "concessions": "3000",
        "bad_debt": "2000",
        "t3_collections_annualized": "318000",
        "other_income": "7200",
        "mgmt_fee_actual": "8000",
        "opex_other": "98000",
        "reserve_per_unit": "250",
        "loan": "2500000",
        "note_rate": "0.0625",
        "amort_months": 360,
        "cap_rate": "0.06",
    }
    out.update(over)
    if stated is not None:
        out["stated"] = stated
    return out


def house(ident: str = "h", stated: Optional[Raw] = None, **over: Any) -> Raw:
    out: Raw = {"id": ident, "lease_rent": "2600", "market_rent": "2000", "loan": "300000", "note_rate": "0.075", "amort_months": 360, "taxes": "350", "insurance": "120"}
    out.update(over)
    if stated is not None:
        out["stated"] = stated
    return out


def raw_deal(props: Optional[List[Raw]] = None, ones: Optional[List[Raw]] = None, **extra: Any) -> Raw:
    out: Raw = {"properties": props or [], "one_to_four": ones or []}
    out.update(extra)
    return out


def deal(raw: Raw) -> Deal:
    return load_deal(json.dumps(raw))


def findings(raw: Raw) -> List[Finding]:
    return audit(deal(raw))


def calc(**over: Any) -> Tuple[Deal, Dict[str, Decimal], Dict[str, Decimal]]:
    d = deal(raw_deal([prop(**over)]))
    w = waterfall(d.program, d.properties[0])
    return d, w, debt_service(d.program, d.properties[0])


def run(text: str, args: Optional[List[str]] = None) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main((args or []) + ["f.json"], lambda p: text.encode("utf-8"))
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> str:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as fh:
        return fh.read()


def msgs(fs: List[Finding]) -> List[str]:
    return [f.check + " " + f.severity + ": " + f.message for f in fs]


class WaterfallTests(unittest.TestCase):
    def test_property_a_waterfall(self) -> None:
        d, w, _ = calc()
        got = {k: fmt(v) for k, v in w.items()}
        self.assertEqual(got["gpr"], "360000.00")
        self.assertEqual(got["physical"], "37000.00")
        self.assertEqual(got["nri"], "318000.00")
        self.assertEqual(got["egi"], "325200.00")
        self.assertEqual(got["mgmt_fee"], "9756.00")
        self.assertEqual(got["noi"], "217444.00")
        self.assertEqual(got["reserves"], "6000.00")
        self.assertEqual(got["ncf"], "211444.00")

    def test_vacancy_lines_are_raised_to_the_floor_pct(self) -> None:
        _, w, _ = calc(t3_collections_annualized=None, physical_vacancy="5000", concessions="0", bad_debt="0")
        self.assertEqual(fmt(w["physical"]), "18000.00")
        self.assertEqual(fmt(w["nri"]), "342000.00")

    def test_vacancy_above_the_floor_is_unchanged(self) -> None:
        _, w, _ = calc(physical_vacancy="60000", t3_collections_annualized="330000")
        self.assertEqual(fmt(w["physical"]), "60000.00")
        self.assertEqual(fmt(w["nri"]), "295000.00")

    def test_management_fee_is_the_larger_of_floor_and_actual(self) -> None:
        _, w, _ = calc(mgmt_fee_actual="12000")
        self.assertEqual(fmt(w["mgmt_fee"]), "12000.00")
        self.assertEqual(fmt(w["noi"]), "215200.00")

    def test_non_revenue_rent_and_premiums(self) -> None:
        _, w, _ = calc(non_revenue_rent="10000", premiums="4000", t3_collections_annualized=None, physical_vacancy="40000")
        self.assertEqual(fmt(w["gpr"]), "370000.00")
        self.assertEqual(fmt(w["nri"]), "321000.00")

    def test_reserves_default_to_the_minimum(self) -> None:
        d = deal(raw_deal([prop(reserve_per_unit=None)]))
        w = waterfall(d.program, d.properties[0])
        self.assertEqual(fmt(w["reserves"]), "4800.00")
        self.assertEqual(findings(raw_deal([prop(reserve_per_unit=None)])), [])

    def test_reserve_below_the_minimum_is_an_error(self) -> None:
        fs = findings(raw_deal([prop(reserve_per_unit="150")]))
        self.assertEqual(msgs(fs), ["noi-waterfall error: reserve per unit 150.00 is below the minimum 200.00; reserves use the minimum"])

    def test_noi_equal_to_ncf_gets_error_and_warning(self) -> None:
        fs = findings(raw_deal([prop(stated={"noi": "211444"})]))
        self.assertEqual([(f.check, f.severity) for f in fs], [("noi-waterfall", "error"), ("noi-waterfall", "warning")])
        self.assertIn("NOI stated 211444.00, expected 217444.00", fs[0].message)
        self.assertIn("reserves belong below NOI", fs[1].message)

    def test_every_stated_line_is_checked(self) -> None:
        keys = ["gpr", "nri", "egi", "mgmt_fee", "noi", "reserves", "ncf"]
        fs = findings(raw_deal([prop(stated={k: "1" for k in keys})]))
        self.assertEqual(len(fs), 7)
        self.assertTrue(all(f.severity == "error" for f in fs))

    def test_money_is_compared_to_the_cent(self) -> None:
        ok = {"noi": "217444.004", "mgmt_fee": "9756.0"}
        self.assertEqual(findings(raw_deal([prop(stated=ok)])), [])
        self.assertEqual(len(findings(raw_deal([prop(stated={"noi": "217444.01"})]))), 1)


class DebtServiceTests(unittest.TestCase):
    def test_amortizing_payment_is_rounded_after_twelve_months(self) -> None:
        _, _, ds = calc()
        self.assertEqual(fmt(ds["amortizing"]), "184715.16")
        _, _, ds = calc(floor_rate="0.07")
        self.assertEqual((fmt(ds["rate"]), fmt(ds["used"])), ("0.07", "199590.75"))

    def test_rounding_order_matters(self) -> None:
        from dscr_noi_check.calc import level_payment

        monthly = level_payment(D("2500000"), D("0.07"), 360)
        self.assertEqual(fmt(12 * monthly.quantize(D("0.01"))), "199590.72")
        self.assertEqual(fmt(12 * monthly), "199590.75")

    def test_interest_only_amount(self) -> None:
        _, _, ds = calc()
        self.assertEqual(fmt(ds["interest_only"]), "156250.00")

    def test_a_lower_floor_rate_changes_nothing(self) -> None:
        _, _, ds = calc(floor_rate="0.05")
        self.assertEqual(ds["rate"], D("0.0625"))
        self.assertEqual(fmt(ds["used"]), "184715.16")

    def test_io_loan_uses_the_amortizing_payment_by_default(self) -> None:
        _, _, ds = calc(io=True)
        self.assertEqual(fmt(ds["used"]), "184715.16")

    def test_io_loan_uses_interest_only_when_the_program_says(self) -> None:
        d = deal(raw_deal([prop(io=True)], program={"io_dscr_payment": "interest_only"}))
        self.assertEqual(fmt(debt_service(d.program, d.properties[0])["used"]), "156250.00")
        d = deal(raw_deal([prop()], program={"io_dscr_payment": "interest_only"}))
        self.assertEqual(fmt(debt_service(d.program, d.properties[0])["used"]), "184715.16")

    def test_io_stated_payment_gets_error_and_warning(self) -> None:
        fs = findings(raw_deal([prop(io=True, stated={"annual_debt_service": "156250"})]))
        self.assertEqual([(f.check, f.severity) for f in fs], [("debt-service", "error"), ("debt-service", "warning")])
        self.assertIn("stated 156250.00, expected 184715.16 (amortizing payment at 0.0625)", fs[0].message)
        self.assertIn("equals the interest-only payment", fs[1].message)

    def test_amortizing_stated_under_an_interest_only_program(self) -> None:
        raw = raw_deal([prop(io=True, stated={"annual_debt_service": "184715.16"})], program={"io_dscr_payment": "interest_only"})
        fs = findings(raw)
        self.assertEqual([f.severity for f in fs], ["error", "warning"])
        self.assertIn("interest-only payment at", fs[0].message)
        self.assertIn("equals the amortizing payment", fs[1].message)


class MetricsTests(unittest.TestCase):
    def test_dscr_values(self) -> None:
        d, w, ds = calc()
        self.assertEqual(format(metrics(d.properties[0], w, ds["used"])["dscr"], ".4f"), "1.1447")
        d, w, ds = calc(floor_rate="0.07")
        self.assertEqual(format(metrics(d.properties[0], w, ds["used"])["dscr"], ".4f"), "1.0594")

    def test_stated_io_dscr_is_an_error_with_a_note(self) -> None:
        fs = findings(raw_deal([prop(stated={"dscr": "1.3532"})]))
        self.assertEqual(len(fs), 1)
        self.assertIn("DSCR stated 1.3532, expected 1.144703", fs[0].message)
        self.assertIn("this uses the interest-only payment", fs[0].message)

    def test_dscr_basis_is_declared_per_property(self) -> None:
        fs = findings(raw_deal([prop(stated={"dscr": "1.1772"})]))
        self.assertEqual(len(fs), 1)
        self.assertIn("this uses NOI instead of net cash flow", fs[0].message)
        self.assertEqual(findings(raw_deal([prop(dscr_basis="noi", stated={"dscr": "1.1772"})])), [])
        fs = findings(raw_deal([prop(dscr_basis="noi", stated={"dscr": "1.1447"})]))
        self.assertIn("this uses net cash flow instead of NOI", fs[0].message)

    def test_debt_yield_and_value(self) -> None:
        d, w, ds = calc()
        m = metrics(d.properties[0], w, ds["used"])
        self.assertEqual(format(m["debt_yield"], ".6f"), "0.086978")
        self.assertEqual(fmt(value_at_cap(d.properties[0], w["noi"]) or D(0)), "3624066.67")
        bad = findings(raw_deal([prop(stated={"debt_yield": "0.0900", "value": "3600000"})]))
        self.assertEqual([f.check for f in bad], ["dscr-metrics", "dscr-metrics"])

    def test_break_even_occupancy_and_units(self) -> None:
        d, w, ds = calc()
        m = metrics(d.properties[0], w, ds["used"])
        self.assertEqual(format(m["breakeven_occupancy"], ".6f"), "0.796490")
        self.assertEqual(m["breakeven_units"], D(20))

    def test_units_rounded_down_is_an_error(self) -> None:
        fs = findings(raw_deal([prop(stated={"breakeven_units": 19})]))
        self.assertEqual(len(fs), 1)
        self.assertIn("stated 19, expected 20 (rounded down; units round up)", fs[0].message)
        self.assertEqual(findings(raw_deal([prop(stated={"breakeven_units": 20})])), [])
        self.assertIn("stated 21, expected 20", findings(raw_deal([prop(stated={"breakeven_units": 21})]))[0].message)

    def test_an_exact_whole_number_of_units_is_not_rounded_up(self) -> None:
        d = deal(raw_deal([prop(units=10)]))
        w = {"ncf": D(1), "noi": D(1), "mgmt_fee": D(100), "gpr": D(1000)}
        d.properties[0].opex_other = D(0)
        d.properties[0].other_income = D(0)
        self.assertEqual(metrics(d.properties[0], w, D(300))["breakeven_units"], D(4))

    def test_ratios_use_the_files_tolerance(self) -> None:
        self.assertEqual(len(findings(raw_deal([prop(stated={"dscr": "1.14"})]))), 1)
        self.assertEqual(findings(raw_deal([prop(stated={"dscr": "1.14"})], tolerance="0.01")), [])


class OneToFourTests(unittest.TestCase):
    def one(self, raw_house: Raw, program: Optional[Raw] = None) -> Dict[str, Decimal]:
        d = deal(raw_deal(None, [raw_house], program=program or {}))
        return one_to_four(d.program, d.one_to_four[0])

    def test_rent_is_capped_at_120_percent_of_the_lower_figure(self) -> None:
        self.assertEqual(fmt(self.one(house())["rent"]), "2400.00")
        self.assertEqual(fmt(self.one(house(lease_rent="1100", market_rent="1500"))["rent"]), "1320.00")
        self.assertEqual(fmt(self.one(house(lease_rent="2000", market_rent="2000"))["rent"]), "2000.00")
        self.assertEqual(fmt(self.one(house(lease_rent="2200", market_rent="2000"))["rent"]), "2200.00")

    def test_pitia_payment_and_truncated_dscr(self) -> None:
        r = self.one(house())
        self.assertEqual((fmt(r["payment"]), str(r["dscr"])), ("2567.64", "0.934"))

    def test_itia_payment(self) -> None:
        r = self.one(house(io=True))
        self.assertEqual((fmt(r["payment"]), str(r["dscr"])), ("2345.00", "1.023"))

    def test_stated_round_up_is_an_error(self) -> None:
        fs = findings(raw_deal(None, [house(stated={"dscr": "0.935"})]))
        self.assertEqual(len(fs), 1)
        self.assertIn("DSCR stated 0.935, expected 0.934", fs[0].message)
        self.assertIn("this rounds up", fs[0].message)

    def test_other_stated_values_are_checked(self) -> None:
        fs = findings(raw_deal(None, [house(stated={"qualifying_rent": "2600", "payment": "2500", "dscr": "1"})]))
        self.assertEqual(len(fs), 3)
        ok = house(stated={"qualifying_rent": "2400.00", "payment": "2567.64", "dscr": "0.934"})
        self.assertEqual(findings(raw_deal(None, [ok])), [])

    def test_program_settings_change_the_result(self) -> None:
        self.assertEqual(str(self.one(house(), {"dscr_truncate_places": 2})["dscr"]), "0.93")
        self.assertEqual(str(self.one(house(), {"dscr_truncate_places": 0})["dscr"]), "0")
        self.assertEqual(fmt(self.one(house(), {"rent_cap_pct": "1.0"})["rent"]), "2000.00")


class SampleTests(unittest.TestCase):
    def test_valid_sample_passes(self) -> None:
        code, out, err = run(sample("valid.json"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.strip(), "files: 1, properties: 4, one_to_four: 3, errors: 0, warnings: 0")

    def test_fail_sample_has_one_finding_per_mistake(self) -> None:
        code, out, err = run(sample("fail.json"))
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.endswith("files: 1, properties: 6, one_to_four: 1, errors: 7, warnings: 2" + chr(10)))
        fs = findings(json.loads(sample("fail.json")))
        errors = [f for f in fs if f.severity == "error"]
        self.assertEqual([f.where for f in errors], ["low-reserve", "noi-is-ncf", "io-ads", "dscr-io", "dscr-basis", "units-down", "h-round-up"])

    def test_samples_are_ascii_and_end_with_a_newline(self) -> None:
        for name in ("valid.json", "fail.json"):
            text = sample(name)
            self.assertTrue(text.endswith(chr(10)))
            self.assertTrue(text.isascii())


class InputTests(unittest.TestCase):
    def bad(self, text: str, needle: str = "") -> None:
        code, out, err = run(text)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: f.json: "), err)
        self.assertIn(needle, err)
        self.assertEqual(len(err.splitlines()), 1)

    def change(self, fn: Any) -> str:
        raw = raw_deal([prop()], [house()])
        fn(raw)
        return json.dumps(raw)

    def test_invalid_json_and_shape(self) -> None:
        self.bad("{nope", "not valid JSON")
        self.bad('{"tolerance":1e9999999999999999999999999}', "out of range")
        self.bad('{"tolerance":1e-9999999999999999999999999}', "out of range")
        self.bad("[]", "file must be an object")
        self.bad(json.dumps({"properties": 5}), "must be lists")

    def test_negative_loan_and_units_zero(self) -> None:
        self.bad(self.change(lambda r: r["properties"][0].update({"loan": "-1"})), "greater than zero")
        self.bad(self.change(lambda r: r["properties"][0].update({"units": 0})), "from 1 to")
        self.bad(self.change(lambda r: r["one_to_four"][0].update({"loan": "0"})), "greater than zero")

    def test_a_loan_too_small_for_a_payment(self) -> None:
        self.bad(self.change(lambda r: r["properties"][0].update({"loan": "0.5"})), "at least 1")
        self.bad(self.change(lambda r: r["properties"][0].update({"loan": "1", "note_rate": "0.000001"})), "too small")
        self.bad(self.change(lambda r: r["one_to_four"][0].update({"loan": "1", "note_rate": "0.000001"})), "too small")

    def test_rates_must_be_between_zero_and_one(self) -> None:
        for key, value in (("note_rate", "0"), ("note_rate", "1"), ("note_rate", "7"), ("floor_rate", "1.5"), ("cap_rate", "0")):
            self.bad(self.change(lambda r, k=key, v=value: r["properties"][0].update({k: v})), "between 0 and 1")
        self.bad(self.change(lambda r: r["one_to_four"][0].update({"note_rate": "0.0000000000001"})), "out of range")

    def test_negative_amounts(self) -> None:
        for key in ("gross_rental_income", "physical_vacancy", "other_income", "opex_other", "reserve_per_unit"):
            self.bad(self.change(lambda r, k=key: r["properties"][0].update({k: "-5"})), "negative")
        self.bad(self.change(lambda r: r["one_to_four"][0].update({"taxes": "-1"})), "negative")

    def test_missing_keys(self) -> None:
        for key in ("id", "units", "gross_rental_income", "loan", "note_rate", "amort_months"):
            self.bad(self.change(lambda r, k=key: r["properties"][0].pop(k)), "missing " + key)
        self.bad(self.change(lambda r: r["one_to_four"][0].pop("market_rent")), "missing market_rent")

    def test_other_bad_fields(self) -> None:
        self.bad(self.change(lambda r: r["properties"][0].update({"dscr_basis": "egi"})), "ncf or noi")
        self.bad(self.change(lambda r: r["properties"][0].update({"io": "yes"})), "true or false")
        self.bad(self.change(lambda r: r["properties"][0].update({"units": 2.5})), "whole number")
        self.bad(self.change(lambda r: r["properties"][0].update({"amort_months": 0})), "from 1 to 600")
        self.bad(self.change(lambda r: r["properties"][0].update({"gross_rental_income": "0"})), "above zero")
        self.bad(self.change(lambda r: r["properties"][0].update({"stated": {"nope": 1}})), "unknown key")
        self.bad(self.change(lambda r: r["properties"][0].update({"stated": {"breakeven_units": 1.5}})), "whole number")
        self.bad(self.change(lambda r: r["properties"][0].update({"units": True})), "must be a number")
        self.bad(self.change(lambda r: r["properties"][0].update({"loan": "abc"})), "not a number")
        self.bad(self.change(lambda r: r.update({"tolerance": "-1"})), "tolerance")

    def test_program_values_are_checked(self) -> None:
        self.bad(self.change(lambda r: r.update({"program": {"io_dscr_payment": "io"}})), "amortizing or interest_only")
        self.bad(self.change(lambda r: r.update({"program": {"vacancy_floor_pct": "1"}})), "from 0 up to 1")
        self.bad(self.change(lambda r: r.update({"program": {"rent_cap_pct": "0.5"}})), "from 1 to 10")
        self.bad(self.change(lambda r: r.update({"program": {"dscr_truncate_places": 9}})), "from 0 to 8")
        self.bad(self.change(lambda r: r.update({"program": []})), "must be an object")

    def test_ids_and_value_need_a_cap_rate(self) -> None:
        self.bad(self.change(lambda r: r["one_to_four"][0].update({"id": "a"})), "used twice")
        self.bad(self.change(lambda r: r["properties"][0].update({"id": "a b"})), "plain ASCII")
        self.bad(self.change(lambda r: r["properties"][0].update({"cap_rate": None, "stated": {"value": "1"}})), "needs cap_rate")

    def test_json_numbers_and_strings_agree(self) -> None:
        text = sample("valid.json").replace('"note_rate":"0.0625"', '"note_rate":0.0625').replace('"loan":"2500000"', '"loan":2500000')
        code, out, err = run(text)
        self.assertEqual((code, err), (0, ""))

    def test_files_that_cannot_be_read(self) -> None:
        def boom(path: str) -> bytes:
            raise OSError("no")

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["x.json"], boom), 2)
        self.assertEqual(err.getvalue().strip(), "error: x.json: cannot read file")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["x.json"], lambda p: bytes([255, 254])), 2)
        self.assertIn("not valid UTF-8", err.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["x.json"], lambda p: b"x" * (cli.MAX_BYTES + 1)), 2)
        self.assertIn("larger than", err.getvalue())

    def test_usage_errors(self) -> None:
        for argv in ([], ["--bogus"], ["--json"], [""], ["--json", "--json", "--x"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(argv, lambda p: b"{}"), 2)
            self.assertEqual(err.getvalue().strip(), "error: expected [--json] FILE...")

    def test_exit_two_stops_before_any_output(self) -> None:
        files = {"a.json": sample("fail.json").encode("utf-8"), "b.json": b"nope"}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["a.json", "b.json"], lambda p: files[p])
        self.assertEqual((code, out.getvalue()), (2, ""))


class OutputTests(unittest.TestCase):
    def test_json_output(self) -> None:
        code, out, err = run(sample("fail.json"), ["--json"])
        data = json.loads(out)
        self.assertEqual((code, data["errors"], data["warnings"], data["files"], data["properties"], data["one_to_four"]), (1, 7, 2, 1, 6, 1))
        self.assertEqual(sorted(data["findings"][0]), ["check", "file", "message", "severity", "where"])

    def test_output_is_ascii_even_for_odd_file_names(self) -> None:
        name = "caf" + chr(233) + ".json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main([name], lambda p: sample("fail.json").encode("utf-8"))
        self.assertEqual(code, 1)
        self.assertTrue(out.getvalue().isascii())
        self.assertIn("caf?.json:", out.getvalue())

    def test_extreme_values_do_not_crash(self) -> None:
        big = "999999999999"
        raw = raw_deal([prop(gross_rental_income=big, loan=big, opex_other=big, amort_months=600, stated={"noi": "1"})], [house(lease_rent=big, market_rent=big, loan=big)])
        code, out, err = run(json.dumps(raw))
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.isascii())


if __name__ == "__main__":
    unittest.main()
