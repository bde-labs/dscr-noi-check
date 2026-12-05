# dscr-noi-check

Recheck made-up rental pro formas and small loans for NOI, debt service, and DSCR.

[![Checks](https://github.com/bde-labs/dscr-noi-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/dscr-noi-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/dscr-noi-check dscr-noi-check path/to/deal.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/dscr-noi-check
dscr-noi-check path/to/deal.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/dscr-noi-check.git && cd dscr-noi-check
python3 -B -m dscr_noi_check samples/valid.json
```

The bundled sample exits 0:

```
files: 1, properties: 4, one_to_four: 3, errors: 0, warnings: 0
```

An engineering demo on made-up data. It is not lending, investment or legal advice. Program rules vary by lender and agency and are inputs; the tool checks arithmetic and the declared basis only. It only reads files: no real properties, rent rolls, borrowers or lender data.

`dscr-noi-check` reads made-up rental pro-formas and small investor loans and rechecks the underwriting numbers a spreadsheet or dashboard says it computed.

## Use

```
python3 -B -m dscr_noi_check [--json] FILE...
```

Each file is a JSON object with an optional `program`, an optional `tolerance` (default 0.0001, used for ratios), `properties` and `one_to_four`. Numbers may be JSON numbers or decimal strings and are read as exact decimals. Money is compared to the cent; ratios are compared within the tolerance.

Program fields and defaults: `vacancy_floor_pct` 0.05, `mgmt_fee_floor_pct` 0.03, `reserve_min_per_unit` 200, `io_dscr_payment` `amortizing` (or `interest_only`), `rent_cap_pct` 1.20, `dscr_truncate_places` 3. The defaults follow the cited Fannie Mae values and are all overridable.

Exit 1 if any finding is an `error`, else 0, and 2 for invalid input.

## Checks

- `noi-waterfall`: gross potential rent is gross rental income plus non-revenue rent; the vacancy lines (physical vacancy, concessions and bad debt) are raised to the larger of GPR minus trailing-three-month collections and the floor percent of GPR, by increasing physical vacancy; net rental income is GPR minus premiums minus those lines; effective gross income adds other income; the management fee is the larger of the floor percent of EGI and the actual fee, rounded to the cent; NOI is EGI minus the fee and other operating expenses; replacement reserves (units times the larger of the declared and the minimum per unit) come out below NOI to give net cash flow. A reserve per unit below the minimum is an error, and a stated NOI that equals net cash flow gets a warning.
- `debt-service`: the rate is the larger of the note rate and the floor rate. The amortizing payment is 12 times the unrounded level monthly payment (30/360, `amort_months`), rounded to the cent at the end; the interest-only payment is loan times rate. An interest-only loan is sized on the amortizing payment unless the program says `interest_only`. A stated payment that equals the other form gets a warning.
- `dscr-metrics`: DSCR is net cash flow or NOI (per the property's `dscr_basis`) over the payment; debt yield is NOI over the loan; value is NOI over `cap_rate`; break-even occupancy is (management fee plus other expenses plus payment) over (GPR plus other income), and break-even units round up.
- `one-to-four`: qualifying rent is the lower of the lease and the market rent, with the higher figure capped at the cap percent of the lower; the payment is principal and interest (or interest only) plus taxes, insurance and dues; the DSCR is rent over payment truncated, never rounded up, to the declared places.

## Limits

Not modeled: commercial or short-term-rental haircuts, small-loan reserve tiers, adjustable rates, loan sizing, LTV and market data. Payments use 30/360.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/dscr-noi-check/issues) or start a [discussion](https://github.com/bde-labs/dscr-noi-check/discussions). Run `bash check` from the repository root to verify all tests offline.
