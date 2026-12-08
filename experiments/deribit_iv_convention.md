# Deribit inverse-option IV: convention check

Research run on 2026-10-29 against the frozen snapshot in `data/`. It checks
which inputs reproduce Deribit's documented inverse-option pricing, and how far
our solver's IV lands from Deribit's own mark IV. It does not test the gamma or
GEX convention.

## Reference and algebra

Deribit's [inverse-option specification](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options)
defines index `X`, expiry forward `F`, `R = ln(F / X) / T`, and time in years on
a 365-day basis. USD display premiums use the index. The
[summary API](https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency)
provides `underlying_price` for IV, `underlying_index`, and a separate
`interest_rate` field. These sources were checked on 2026-10-29.

For the documented call formula, substitute `exp(-R*T) = X/F` and divide by X:

```text
d1 = [ln(F/K) + 0.5*sigma^2*T] / (sigma*sqrt(T))
d2 = d1 - sigma*sqrt(T)
call_BTC = N(d1) - (K/F)*N(d2)
put_BTC  = (K/F)*N(-d2) - N(-d1)
```

The existing repository solver can therefore invert a BTC premium `p` with
`solve_iv(p*X, X, K, T, ln(F/X)/T, flag)`. An equivalent call uses
`solve_iv(p*F, F, K, T, 0, flag)`. The latter's `p*F` is an algebraic solver
input, **not the displayed USD premium**. Multiplying by X and then using F
at zero rate would mix conventions. No independent user-guessed discount rate
is required for this documented inverse convention.

## Reproduce and evidence

```sh
.venv/bin/python -B experiments/check_deribit_iv_convention.py
```

The script uses no network, reads the checked-in snapshot, reuses the existing
root finder, and writes `deribit_iv_convention_check.json`. Its normalized
pricing expression is independent of `solver.bs_price()`.

- 216 synthetic Call/Put cases cover positive, zero and negative inferred
  rates. Maximum formula difference is 2.64e-16 BTC; maximum recovered IV error
  is 5.07e-5 in decimal volatility, within the current solver's tolerance scale.
- The real fixture has 936 instruments/summaries across 12 expiries. Every
  expiry has two or more distinct reported forward values (one has five).
  Averaging them would change the original per-contract inputs.
- All 936 API `interest_rate` values are zero, while rates derived from the
  reported F and shared index range from 0.05256 to 0.33992 annually. Do not
  assume the raw API field equals the rate inferred in the support formula.
- 900 rows have usable two-sided midpoint prices; the proposed convention
  solves 882, leaving 18 failures. Independent re-pricing of solved midpoints
  has maximum USD residual 0.000166. On the 752 midpoints solved by both this
  convention and the old zero-rate convention, the median signed IV change is
  -0.8685 percentage points. This comparison is not against exchange mark IV.
- Mark-price inversions solve 899 of 933 positive marks. Comparing those
  inversions with their own reported mark IV yields median signed difference
  0.00124 percentage points, P95 absolute difference 1.6084 points, and maximum
  35.0702 points. Therefore exact exchange mark-IV agreement is **not**
  established. Causes of individual discrepancies remain unverified; do not
  attribute them automatically to rounding, timing, or low vega.
- Independent bid/ask diagnostics in the JSON are per-contract solves. They
  are not a blended Call/Put IV interval, a spread validation, or proof of
  execution.

## Outcome

The dashboard's Quote midpoint source uses this convention, as described in
[dashboard-guide.md](../docs/dashboard-guide.md). Points from the review that
shaped it:

- The pricing input is each contract's own reported forward, not an expiry
  average, with no `interest_rate == 0` shortcut and no spot or manual-rate
  fallback; a contract without a usable forward has no IV.
- Bid, midpoint and ask are inverted separately with the same inputs. Mid IV is
  not the mean of bid IV and ask IV.
- The summary API also carries `open_interest`, `volume` and `volume_usd`,
  non-null on 936/936 fixture summaries. It documents 24-hour `volume` in base
  currency and option OI in base-currency units, so OI and volume stay
  separate and `volume_usd` is not premium turnover.
