# Dashboard guide

The full reference for the dashboard: how to run it, what each chart and
control shows, the saved file format, the Deribit input and the assumptions
behind every number. The [README](../README.md) gives the overview and
screenshots.

## Running it

Install in editable mode from the repository root; this brings Streamlit and
Plotly:

```bash
pip install -e .
python -m streamlit run app.py
```

Streamlit prints a local URL (by default `http://localhost:8501`); open it in a
browser. The page follows the browser's light or dark colour scheme;
Streamlit's ⋮ menu switches it.

The dashboard opens on the checked-in snapshot in `data/` and runs offline.
Under the title **BTC volatility**, one header row reads
`Deribit BTC · Frozen snapshot: <capture time> UTC · Index $<index>`, with
**Fetch latest** on the right.

**Fetch latest** pulls a new snapshot from Deribit's public API and the whole
page switches to it; the header then reads "Fetched snapshot" with its capture
time. Every setting carries over except the OI expiries, strike range and
smile expiries, which belong to the old snapshot and start at the new one's
defaults. A failed fetch keeps the current snapshot and shows the error. Only
that button fetches; every other control reuses the loaded snapshot.

The sidebar has two parts. **Saved analysis** holds Reopen analysis and Save
analysis (see [Save and reopen](#save-and-reopen)). **Method notes** holds two
expanders: **OTM IV coverage** counts the grid cells that take the put,
take the call, and are missing for the selected IV source;
**Deribit pricing** states the USD conversion and the solver's forward rate.

## Reading each section

### Open interest and gamma exposure

The top of the page is one chart with two panels that share a strike axis: a
strike sits at the same x in both, and one zoom covers both. The controls sit
above the chart.

- **OI expiries** is a popover of expiry checkboxes, like the IV smiles'
  picker; its button names the choice. None ticked, the start, means All
  expiries, and so does ticking every one. It is separate from the IV
  charts' expiries. The OI and GEX titles list up to three dates; more show
  the count with the nearest and farthest date, e.g. `5 expiries ·
  2026-10-16 to 2026-10-23`. The hover lists every date.
- **Strike range (USD)** starts at Near spot, ±10% around the index with both
  ends included, and **Near spot** resets it. Dragging across either panel
  sets the range to the dragged band, widened to whole $500 steps, so the
  zoom stays through every rerun and each panel's value axis fits the visible
  bars. The range is a display zoom only: OI and GEX use every strike in the
  selected expiries. A range with no listed strikes shows "No strikes in this
  range." with a **Zoom out to all strikes** button; the GEX controls keep
  their values.
- **Calls** and **Puts** each set Customer sells or Customer buys (see below).
- **GEX view** switches between **Net** and **Gross**.

**Open interest** (top panel) is in BTC: each Deribit BTC option contract is
one BTC, so the bars are contract counts summed over the selected expiries,
Calls and Puts side by side. A dashed line labelled with the index marks spot.
Hover shows the strike, Call and Put OI and the expiry scope.

**GEX** (bottom panel) is in **USD per 1% BTC move**: roughly how many USD of
BTC a dealer would buy or sell to stay hedged if the index moved 1%, with every
forward moving with it. Each contract adds

```text
s × gamma × OI × X² × 1%
```

where `X` is the index, OI is in BTC and gamma comes from Exchange mark IV. The
gamma is the spot gamma of the contract's USD value per USD of index move, with
the index and every forward moving together: `phi(d1) / (X × sigma × sqrt(T))`,
with `d1` from undiscounted Black-76 on the contract's reported forward and its
own `mark_iv` and `tau`. Deribit's ticker gamma is per USD of the forward;
multiplying ours by `X / F` gives Deribit's. A caption under the chart repeats
the formula and the **How GEX is calculated** expander explains it.

Deribit does not publish who holds each side, so the sign `s` is an
**assumption** you choose per option type, with the dealer as counterparty.
**Customer sells** means the dealer bought the option and is long gamma
(`s = +1`, a positive bar); **Customer buys** means the dealer is short gamma
(`s = −1`, a negative bar). One choice per option type covers every strike and
expiry. A new analysis starts at Call+ / Put− (customers sell calls and buy
puts), and Fetch latest keeps the current choice. Flipping a control
recomputes the signs from the loaded snapshot without fetching.

- **Net** (default) adds the signed contributions, so Calls and Puts at a
  strike can cancel. It depends on the assumption, and the title states it as
  a scenario, not observed dealer inventory.
- **Gross** adds the contribution magnitudes, drawn in their own colour. It
  shows how much gamma sits at a strike and does not change with the
  assumption, so its title and hover leave the scenario out; it is always at
  least the size of Net.

The panel title names the source, the unit, the share of OI whose GEX is
computable and how many strikes are complete, both over every strike in the
selected expiries, and the scenario (Net only). Hover shows Net or Gross GEX,
the Call and Put subtotals (magnitudes in Gross), Call and Put OI, the
contract count, the scenario (Net only) and the expiry scope.

A strike is drawn as a bar only when every contract in it is computable. A
contract with known zero OI adds zero even without IV; missing OI or mark IV
makes it non-computable, and no midpoint or interpolated IV fills in. When
only some contracts are computable, the strike shows an **Incomplete data**
marker with the partial subtotal in the selected view, the usable/total
contract count, the computable OI share (when all OI is known) and what is
missing (for example `1 Put: no mark IV`); when none are, it shows
**Insufficient data** and the reason. Markers sit in a strip near the top of
the panel, away from zero, and neither is drawn as a zero bar.

### IV source

The **IV source** selector at the top of **Implied volatility** switches every
IV chart between two sources:

- **Exchange mark** is the `mark_iv` Deribit reports. It is the default IV
  source and the gamma input. Deribit computes it from its own fitted surface,
  not from quotes, so the page calls these values **Deribit mark** where a
  solved source's values are called **Observed**.
- **Quote midpoint** is this repository's solver IV from usable bid/ask
  midpoints. It is the comparison source. A contract's midpoint IV counts
  only when its bid and ask also solve to IV; a bid below intrinsic value has
  no IV, so a midpoint built on it is left out. On the frozen snapshot this
  removes 148 midpoints, all in the money.

The selector changes only the IV charts, never OI or GEX, and reuses the
loaded snapshot. Both sources follow the same OTM IV and ATM IV rules;
a contract whose selected-source IV is unusable is missing, never filled from
the other source. Hover names the IV source beside each IV value.

Quote midpoint IV uses Deribit's inverse-option convention: the index `X` is
spot and each contract's reported forward `F` sets `R = ln(F / X) / T`, so no
rate is chosen and the result need not equal Exchange mark IV. A solved IV must
reprice the USD midpoint within $0.01, or it counts as missing.

**OTM IV** puts the out-of-the-money option of each strike on one expiry ×
strike grid. Selection follows the expiry's forward `F`, with no averaging
zone:

- strikes below `F` (`K < F`) take the Put IV;
- strikes at or above `F` (`K ≥ F`) take the Call IV.

A strike whose out-of-the-money side has no IV stays missing, even when the
other side has one; the in-the-money side is never used. Its quote is mostly
intrinsic value, so a bid–ask spread many times its time value sets the IV,
and on the frozen snapshot every such substitute in Quote midpoint had a bid
below intrinsic and IVs up to about 189%. An expiry with no forward has every
cell missing. Tooltips say which side a value came from, "IV from: Put" or
"IV from: Call". Exchange mark call and put IVs agree within 0.02 vol points,
so the split leaves every Exchange mark cell unchanged from the old spot-based
rule; under Quote midpoint it changes 44 cells, by at most 1.08 vol points.

Below the selector, three tabs hold the IV charts: **IV surface**, **IV
smiles** and **ATM term structure**. All IV tooltips show the expiry date in
UTC, time to expiry in days (`tau × 365`) at the snapshot time and the strike
in USD with thousands separators; the Heatmap, 3D surface and smile tooltips
also show the expiry's forward. An expiry under one day to expiry at capture
(`tau < 1 / 365`) carries `<1d` after its label on every chart, the smile
picker and the ATM details, and draws as a hollow marker on the ATM term
structure; it stays in every chart.

Each expiry has one **forward** `F`: the median of the finite, positive
`underlying_price` its contracts report. Every contract of an expiry reports
the same Deribit underlying (the expiry's future, or a synthetic one when no
future is listed), a few dollars apart because Deribit refreshes each
contract's summary separately; with an even count the median averages the
middle two. On the frozen snapshot the forward runs from 1.0006 × spot at 0.7
days to 1.0507 × spot at 343.7 days. An expiry whose contracts report no
forward is left off the moneyness charts and the smile picker, and a note
above the IV charts names it.

The Heatmap, the 3D surface and the IV smiles draw moneyness `K / F`, each
strike against its own expiry's forward, on a log axis titled "K / F (log
scale)", so each expiry's at-the-money strikes line up at 1 and the put and
call wings get equal width: K/F 0.5 and 2 are the same distance from 1, as are
0.8 and 1.25. One strike sits at a different K/F on each expiry. Tick labels,
hover and data stay in `K / F`. Ticks come from a fixed ladder (0.2, 0.25, 0.33, 0.5, 0.67, 0.8, 1,
1.25, 1.5, 2, 3, 4, 5) and show the values inside the plotted range; when the
range spans less than a factor of 2, as Core does, the ladder steps by 0.1
around 1 (0.9, 1.1 and 1.2 in place of 1.25). The 0.33 and 0.67 ticks sit at
exactly 1/3 and 2/3, mirroring 3 and 1.5. The Heatmap and the 3D surface plot
their axis over the selected moneyness range's bounds, so both show the same
ticks for a range and its ends are ticks: Core shows 0.8, 0.9, 1, 1.1 and
1.2; Wide 0.5 to 2. Heatmap cells are centred on their own row's `K / F` in
log space,
and its axis reaches past the range only as far as its end cells need to show
whole. The IV smiles' axis fits the selected observations.

### IV surface

Three controls sit in a row above the chart:

- **View**: **Heatmap** (default) or **3D**.
- **Moneyness range** in `K / F`, for both views, bounds included:
  **Core (0.8–1.2)**, the strikes every expiry lists; **Wide (0.5–2.0)**
  (default), the shape of the smile beyond the near-the-money strikes; or
  **All listed**, from the lowest to the highest `K / F` of the open snapshot's
  listed contracts (0.2405–3.0063 on the frozen snapshot; the unlisted corners
  of the expiry × strike grid are not counted), so a snapshot with wider
  listings is never cut off. In a narrow range a row can show blank cells just
  past the range's ends, at strikes that fall inside it on another expiry. Every expiry
  stays a row in every range. A cell beyond an expiry's own listed strikes is
  filled from the expiries around it when they list that moneyness, and stays
  blank otherwise.
- **Heatmap values**: **Interpolated** (default; the observed values plus the
  cells our fill adds) or **Observed** (only values from listed contracts),
  the same two names under every IV source. It shows only in the Heatmap view
  and keeps its value while 3D is shown.

The Heatmap colours IV across moneyness (`K / F`) and expiry, with
expiry rows of equal height ordered by maturity. In Interpolated mode observed
values are preserved, supported gaps are filled by 2D total-variance
interpolation, and unsupported cells stay blank; Observed mode shows
listed contracts' IV only (Deribit mark IV under Exchange mark, solved IV
under Quote midpoint). The 3D view shows the same interpolated values with numerical time to
expiry spacing the maturities, and orange points mark the original observed
OTM IV (lifted slightly above the mesh for visibility; hover reports
their original IV). It switches to a compact layout when its width is below
700px.

A caption above the chart counts the observed, interpolated and blank cells in
the visible range and prints its `K / F` bounds to two decimals, e.g. "294 observed · 203 interpolated · 6
blank. K / F: 0.80–1.20."; a one-line caption under it names the fill, and the
**Surface interpolation** expander explains it. Hover's "Surface value" line distinguishes Observed,
Interpolated and Missing cells under every IV source, with `2D linear total variance` as the
interpolated value source.

One surface is built per snapshot and IV source, from every original finite
observation in the snapshot, and the moneyness range shows a slice of it. A
cell therefore has the same value in every range, and a cell near a range's
edge is filled from the observations around it, including any just outside
the range. The interpolation converts
observed IV to total variance `w = IV² × tau`, interpolates it
piecewise-linearly across moneyness `K / F` and numerical `tau`, then converts
back with `IV = sqrt(w / tau)`. Observed values stay unchanged, cells outside
the observations' convex hull stay missing, and fewer than three non-collinear
observations leave every gap unfilled. It fills the existing grid rather than
adding display points. The surface is a display, not an arbitrage-free fit.

Distance in the fill uses a fixed **strike–time scale**: triangulation runs on
(`K / F`, `tau × 8`), so 1 year of `tau` counts as 8 `K / F` units for every
range and snapshot (`STRIKE_TIME_SCALE` in
`options_analytics/surface_transforms.py`). Strikes 0.01 apart then count as
close as expiries about half a day apart, so a gap is filled from its own
expiry's neighbouring strikes before other expiries. On the frozen snapshot,
leave-one-out refill error (hide each Exchange mark IV, fill it back) falls as
the scale rises and stops improving from 8 upward, at about 0.25 vol points in
every range; 8 is the smallest value on that plateau. That calibration was
made with spot moneyness `K / S`; the scale is kept on `K / F` without
re-validation.

### IV smiles

The smiles show observed OTM IV across all strikes for the chosen
expiries, keeping missing-value gaps and never using the surface
interpolation. **Select expiries** opens an expiry checklist, independent of
the OI expiries, that starts at the first three expiries with any IV.

The shaded area is a **bid–ask IV display band**, in both IV source modes: our
solver inverts each contract's bid and ask separately with the same forward
rate, and the band follows the line's put/call labels: below the forward both
edges come from the Put, at or above it from the Call. The lower edge comes
from the bid and the upper edge from the ask, so the band is wide where quotes
are wide. It is drawn only where
both edges exist; a point whose neighbours have no band is drawn as a short
vertical bar, since a one-point shape has no width. Short-dated far OTM
contracts often have no bid, so mark IV can show there with no shading. It is a
display band, not a tradable quote, and mark IV may sit outside it. The caption
and the **Reading the bid–ask shading** expander sit under the chart. Hover
names the option the band belongs to, the same one as "IV from".

### ATM term structure

The ATM term structure shows ATM IV, the IV at each expiry's forward
(`K = F`), across every expiry. Numerical maturity (`tau`) spaces the dates.

Each expiry takes the nearest strike with a finite OTM IV strictly below the
forward and the nearest at or above it. Their total variances `IV² × tau`
are interpolated linearly in `ln(K / F)` to `ln(K / F) = 0` and converted
back to IV, the same total-variance convention as the surface fill. A strike
exactly at the forward gives its own IV. Without a finite strike on both
sides the expiry's ATM IV is missing, never extrapolated, and a note under
the chart counts the gaps. On the frozen snapshot every expiry is
interpolated under both IV sources; the widest bracket is $82,000–$84,000 at
70.7 days, a bracket width of 0.024.

The bid–ask display band is shaded around the line: each edge is
interpolated at the forward between the same two strikes, and an edge
missing at either strike stays missing. Hover shows the forward, each
bracketing strike with its IV, the bracket width `ln(upper / lower)` and the
status. The **Reading the bid–ask shading** expander explains the band, and
the **ATM selection details** expander lists every expiry's forward,
bracketing strikes and IVs, bracket width and status:

- `interpolated`: both bracketing strikes found; ATM IV is interpolated.
- `at_strike`: a strike sits at the forward; both bracketing columns are
  that strike, with bracket width 0.
- `missing_side`: one side of the forward has no finite OTM IV; the side
  that exists is listed and ATM IV is missing.
- `no_forward`: the expiry has no forward, so it has no ATM IV.

## Save and reopen

**Save analysis** downloads `deribit-btc-analysis-<capture time>Z.json`: the
raw snapshot, with every API response and its capture times, and the settings.
It stores no computed numbers:

```text
{"format": "btc-options-analysis", "format_version": 2,
 "calculation_version": N, "snapshot": {...}, "settings": {...}}
```

The settings are:

- `oi_expiries` and `smile_expiries`: expiry datetimes saved as UTC
  `YYYY-MM-DDTHH:MM:SSZ`; empty OI expiries means All expiries;
- `strike_range`: `(low, high)` in USD;
- `moneyness_range`: the range name, `Core`, `Wide` or `All listed`, so All
  listed reopens against the file's own snapshot;
- `signs`: `call` and `put` → `+1` (customer sells) or `−1` (customer buys);
- `gex_view` (`Net`/`Gross`), `iv_source`, `heatmap_values`
  (`Interpolated`/`Observed`; files saved with `Surface` reopen as
  `Interpolated`) and `surface_view` (`Heatmap`/`3D`).

Saved files accept only the dashboard's own choices, and every setting is
required. Files of format version 1, which stored the
moneyness range as numbers, are rejected as an unsupported format.

**Reopen analysis** loads such a file, validates the snapshot and every
setting against it, restores every setting and recomputes every number from
the raw snapshot; the header then reads "Reopened snapshot". A file saved with
a different calculation version opens with a short recompute notice. An
invalid file shows an error and keeps the current analysis. The calculation
version goes up whenever a change alters a number computed from the same
snapshot and settings.

## Why the numbers can be checked

- **Raw input is kept.** `data/deribit_btc_options_snapshot.json` preserves
  the unchanged responses from
  [`public/get_instruments`](https://docs.deribit.com/api-reference/market-data/public-get_instruments),
  [`public/get_book_summary_by_currency`](https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency)
  and [`public/get_index_price`](https://docs.deribit.com/api-reference/market-data/public-get_index_price).
  Fetched snapshots and saved analyses use the same envelope, so any number
  can be recomputed from what Deribit sent.
- **Every step is visible.** USD conversion, time to expiry, IV solving
  (Newton-Raphson with bisection fallback), OTM IV, Black-76 gamma, GEX
  and the 2D surface fill (linear interpolation on total variance) are
  computed from the snapshot. Only Exchange mark IV is taken from Deribit as
  reported.
- **Missing stays missing.** Absent quotes, failed solves and unknown OI stay
  `NaN`, never zero or a substitute value; charts leave gaps
  (`connectgaps=False`) and label interpolated cells.
- **Solves are repriced.** A Quote midpoint IV counts only when it reprices
  the USD midpoint within $0.01.
- **Gamma is checked against Deribit.** `tests/test_gex.py` compares our gamma
  with a one-time capture of Deribit's ticker gamma in
  `data/deribit_btc_gamma_check_*.json`
  (`experiments/capture_deribit_ticker_gamma.py`).
- **Coverage is measurable.** `scripts/snapshot_coverage.py` prints, by
  `K / F` bucket and by expiry (with each expiry's forward and listed `K / F`
  span), how many contracts are listed, quoted and
  solved, and how many surface cells are observed, interpolated or blank
  with the dashboard's build-then-slice fill (`--range` takes `Core`, `Wide`,
  `All listed` or `LOW HIGH`; `--source` picks the IV source).

### Deribit input

The snapshot envelope (version 1) records `exchange: deribit`, `currency: BTC`,
`base_url`, the UTC capture start and end, and a `requests` list with each
endpoint, its parameters, its UTC receive time and the unchanged JSON-RPC
response. The requests are sequential, so the envelope records a capture
interval rather than an atomic exchange snapshot. A fetch makes the three
requests in order with a 15 s timeout each; the capture starts just before the
first request and ends at the last response. Recurring historical collection
belongs to a separate collector project.

The parser accepts BTC inverse options with one-BTC contract size. Instrument
metadata supplies strike, option type and expiration timestamp. Instruments
with missing books are kept as missing quotes; ambiguous identities and
unsupported currencies are rejected.

[BTC inverse-option premiums are quoted in BTC](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options).
Bid and ask premiums are multiplied by the captured BTC/USD index to give USD
per BTC; the BTC values stay as `bid_price_btc`, `ask_price_btc`,
`mid_price_btc` and `mark_price_btc`. That same index, from
`get_index_price`, is the one spot for USD conversion, gamma exposure, the
open-interest strike window and the Quote midpoint solver's inputs; moneyness
uses each expiry's forward instead. The book summary's
`estimated_delivery_price` is kept as raw data only.

A valid mid requires a positive, finite, uncrossed bid and ask; otherwise
`mid_price` is `NaN` and `quote_source` is `"none"`, and neither the mark
price nor the exchange's own mid fills it. `mark_iv` is converted from percent
to decimal. Each contract also carries `open_interest` in BTC and its reported
forward `underlying_price`; a missing value stays `NaN`, never zero. Parsing
adds `forward_price`, its expiry's forward (`NaN` when no contract of the
expiry reports one).

Source expiry timestamps and the capture end set `tau` on a 365-day year,
matching Deribit. Contracts whose `tau` is zero or below at the capture end
have settled and are left out; every contract still before expiry is kept,
however close.

## How the code is organised

The calculations and figures live in the `options_analytics` package and
import nothing from Streamlit; the page lives in `app.py` and `dashboard/`.
Signatures and arguments are documented in docstrings.

- `options_analytics.deribit`: fetches, loads and validates Deribit snapshots
  and parses them into the option-chain DataFrame.
- `options_analytics.chain`: shared parsing helpers: expiry forwards, time to expiry, number
  parsing, bid/ask mid and UTC timestamps.
- `options_analytics.solver`: Black-Scholes pricing and the IV root finder.
- `options_analytics.iv_source`: per-contract IV for each IV source, the
  OTM IV rule and the bid–ask band.
- `options_analytics.surface_transforms`: the chart frame, the 2D surface
  interpolation, ATM IV and the dashboard's surface choices.
- `options_analytics.positioning`: OI and GEX by strike, gamma, strike
  coverage and the Near spot range.
- `options_analytics.saved_analysis`: the saved file format, its validation
  and the calculation version.
- `options_analytics.visualization`: Plotly figures built from prepared
  frames.
- `dashboard/`: the page sections (snapshot controls, OI and GEX, the IV
  section and its three tabs) and the settings they save.

IV grids are expiry rows by strike columns:
`iv_surface[i, j]` is the IV at `expiries[i]` and `strikes[j]`.

## Assumptions and limitations

- Black-Scholes European option assumptions, with no dividend yield.
- Time to expiry uses a 365-day year; IV is undefined at expiry (`T > 0`).
- The GEX sign is a chosen customer/dealer assumption, not observed dealer
  inventory.
- ATM IV needs a finite OTM IV strike on each side of the forward; it is
  interpolated between them and never extrapolated.
- Interpolation fills inside the observed range only; there is no
  extrapolation.
- The surface is an interpolated display grid, not an arbitrage-free fitted
  surface.
- Bitcoin only, from Deribit only.

## Tests

```bash
pip install -e ".[dev]"
python -m pytest
```

Tests run offline on the frozen Deribit snapshot in `data/`, in parallel.
