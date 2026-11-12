# Forward basis: moneyness K/F, ATM IV at the forward, OTM IV split at F

**Status:** ready-for-agent

Accepted 2026-11-10 after a grilling session. The decision and its rejected
alternatives are in `docs/adr/0001-forward-basis.md`; the terms (Spot,
Forward, Moneyness, OTM IV, ATM IV, Sub-day expiry) are in `GLOSSARY.md`.
Tickets go in `issues/` beside this file.

## Problem Statement

Keng is turning the dashboard into a desk-grade volatility tool, and the IV
section still measures every strike against spot. Vol desks measure strikes,
ATM and the put/call split against each expiry's forward, because that is the
price each expiry's options are struck against. On the frozen snapshot
(2026-10-15 15:18 UTC, spot $82,227.73) the forward runs from 1.0006 × spot
at 0.7 days to 1.0507 × spot at 343.7 days, and the spot basis shows up as
three errors:

- **Moneyness is shifted for long expiries.** At 343.7 days a strike of
  $86,000 reads K/S = 1.046, looking 4.6% out of the money, when it sits 0.5%
  below the forward. Every smile and the surface are drawn off-centre by up to
  5%.
- **The ATM proxy is not at the money.** It takes the nearest strike within 2%
  of spot, which is $82,000 for every expiry. Under Exchange mark it sits 0.07
  to 0.59 vol points above the IV at the forward, worst at the 0.7-day expiry;
  under Quote midpoint it is off by −0.12 to +0.61 vol points. The strike
  drifts further from ATM as maturity grows.
- **Combined IV mixes in-the-money quotes.** Puts are used below K/S 0.98,
  calls above 1.02, and the two are averaged in between. Five cells use a call
  that is in the money against the forward. Exchange mark call and put IVs
  agree within 0.02 vol points, but quote-midpoint call and put IVs differ by
  up to 2.15 vol points inside the old averaging band (3.01 across the grid,
  at 1.7 days and $80,000), so the band blends quotes the desk would not
  use. Under Exchange mark the new split leaves every finite cell unchanged;
  under Quote midpoint 44 cells change, by at most 1.08 vol points.

The coming SVI fit (Spec 1) is fitted on out-of-the-money IV against the
forward, so this basis has to be right first.

## Solution

- Each expiry has one **Forward**: the median `underlying_price` of its
  contracts. Every contract of an expiry reports the same Deribit underlying
  (the expiry's future, or a synthetic `SYN.BTC-…` underlying when no future
  is listed); values differ by up to about $18 because Deribit refreshes each
  contract's summary separately.
- **Moneyness** is `K / F` on every chart with a moneyness axis: Heatmap, 3D
  surface and IV smiles. The axis title is "K / F (log scale)". Tick ladder,
  log spacing and hover precision stay as today.
- **OTM IV** replaces Combined IV: the put for strikes below the forward, the
  call for strikes at or above it, with no averaging zone. A strike whose OTM
  side has no IV stays missing.
- **ATM IV** replaces the ATM proxy: the IV at `K = F`, interpolated linearly
  in total variance over `ln(K / F)` between the two finite OTM IV strikes
  that bracket the forward. Without a finite strike on both sides the expiry's
  ATM IV is missing; nothing is extrapolated. The bid–ask band's edges at the
  forward are interpolated the same way.
- **Core (0.8–1.2)** and **Wide (0.5–2.0)** keep their numbers, now in K/F.
  All listed spans every listed strike in K/F.
- **Sub-day expiries** (under one day to expiry at capture) stay on every
  chart and are marked `<1d`.
- **Spot** keeps its other roles: USD conversion, gamma exposure, the
  open-interest strike window and the Quote midpoint solver's inputs.
- The calculation version rises from 4 to 5.

## User Stories

1. As Keng, I want each expiry's forward taken from the price Deribit marks that expiry's options against, so that my moneyness matches the exchange's own pricing.
2. As Keng, I want one forward per expiry even though contracts report it a few dollars apart, so that every strike of an expiry is measured against the same number.
3. As Keng, I want an expiry whose contracts report no forward to be left off the moneyness charts, named in a note above the IV charts and listed as "no forward" in the ATM details, so that it never appears at a made-up position.
4. As Keng, I want the Heatmap's moneyness axis in K/F, so that each expiry's at-the-money strikes line up at 1.
5. As Keng, I want the 3D surface's moneyness axis in K/F, so that the surface's valley follows the forward of each expiry.
6. As Keng, I want the IV smiles drawn against K/F, so that the bottom of each smile sits near 1 as on a desk screen.
7. As Keng, I want every moneyness axis titled "K / F (log scale)", so that I always know which basis I am reading.
8. As Keng, I want hover on every IV chart to report K/F, the strike in USD and the expiry's forward, so that I can check any cell's position by hand.
9. As Keng, I want Heatmap cells centred on each expiry's own K/F, so that a one-year strike sits where its forward puts it instead of on a column shared with short expiries.
10. As Keng, I want the 3D surface to place each expiry's points at that expiry's K/F, so that the mesh and the observed markers agree with the Heatmap.
11. As Keng, I want the filled surface interpolated on K/F and maturity, so that gaps are filled between strikes at the same distance from their forwards.
12. As Keng, I want the strike–time scale of the fill to stay at one year per 8 moneyness units, so that only the basis changes, not the fill's shape.
13. As Keng, I want a cell to keep the same value in every moneyness range, so that the range only changes the view.
14. As Keng, I want Core to mean K/F 0.8–1.2 and Wide K/F 0.5–2.0, so that the named windows keep their meaning around the forward.
15. As Keng, I want All listed to span every listed strike in K/F, so that no listed strike is cut off.
16. As Keng, I want the IV to come from the put below the forward and the call at or above it, so that every point on the smile is an out-of-the-money quote.
17. As Keng, I want no averaging of call and put near the money, so that a quote-midpoint gap between call and put shows as it is.
18. As Keng, I want a strike whose out-of-the-money side has no IV to stay blank, so that in-the-money quotes never stand in for it.
19. As Keng, I want the IV series called "OTM IV" in labels, captions, hover and expanders, so that the name says what the data are.
20. As Keng, I want hover to say whether a point's IV came from the put or the call, so that I can see the split at the forward.
21. As Keng, I want the coverage expander to count OTM IV cells by put and call, so that I see how much of the grid each side supplies.
22. As Keng, I want the bid–ask band to follow the same put/call split as the line, so that the band always belongs to the quote the line uses.
23. As Keng, I want ATM IV taken at the forward itself, so that the term structure reads true at-the-money vol for every expiry.
24. As Keng, I want ATM IV interpolated in total variance between the two strikes around the forward, so that it uses the same convention as the surface fill.
25. As Keng, I want ATM IV left blank when either side of the forward lacks a finite IV, so that the term structure never shows an extrapolated value.
26. As Keng, I want the ATM bid–ask band interpolated at the forward the same way, so that the band and the line describe the same point.
27. As Keng, I want ATM term structure hover to show the forward and each bracketing strike with its IV, so that I can see how each ATM value was built.
28. As Keng, I want the ATM selection details expander to list each expiry's forward, bracketing strikes and status, so that I can audit missing ATM values.
29. As Keng, I want sub-day expiries marked `<1d` wherever an expiry is labelled (axis ticks, legends, hover, the smile picker, ATM details), so that I read their noisy vol with care.
30. As Keng, I want sub-day expiries drawn as hollow markers on the ATM term structure, so that they stand apart from the rest of the curve at a glance.
31. As Keng, I want sub-day expiries kept in the surface and the fill, so that nothing listed is hidden.
32. As Keng, I want USD conversion, gamma exposure and the open-interest strike window to stay on spot, so that positioning charts are unchanged.
33. As Keng, I want the Quote midpoint solver to keep each contract's own reported forward, so that IV values themselves do not move with this change.
34. As Keng, I want both IV sources to follow the same forward, OTM IV and ATM IV rules, so that comparing them shows only source differences.
35. As Keng, I want a saved file from calculation version 4 to reopen with every number recomputed under version 5 and the usual notice, so that old files stay usable.
36. As Keng, I want the dashboard guide to describe the forward basis, OTM IV and ATM IV, so that it stays the reference for what each chart shows.
37. As Keng, I want the README highlights to mention the forward basis, so that readers of the repository see it.
38. As Keng, I want the coverage script to report coverage by K/F and by the OTM side against the forward, so that its counts match what the dashboard draws.
39. As an agent working in the repo, I want AGENTS.md to define the forward (median `underlying_price` per expiry), state that moneyness is `K / F`, and say that OTM IV and ATM IV follow the guide, so that later changes keep the basis.

## Implementation Decisions

- **Forward per expiry.** A chain helper beside the other parsing helpers
  adds a per-contract `forward_price` column during snapshot parsing: the
  median of finite, positive `underlying_price` over that contract's expiry,
  `NaN` when there is none. With an even count the median averages the two
  middle values; that value may be one no contract reported, which is
  accepted (the levels sit within about $18).
- **IV source result.** The per-source result carries `forward_prices`, one
  per expiry and aligned with `expiries`, alongside the existing
  `spot_price`.
- **OTM IV selection.** `combine_call_put_iv(call_iv, put_iv, strikes,
  spot_price)` becomes `select_otm_iv(call_iv, put_iv, strikes,
  forward_prices)`, with `forward_prices` aligned with the expiry rows. It
  returns labels `put`, `call` or `missing`; a row whose forward is `NaN` is
  all `missing`. The `near_atm_*` labels, their
  entries in the figure source labels and the 0.98–1.02 band are removed. The
  bid–ask band reuses the line's labels as today, so the old zone's averaged
  band goes too.
- **Long frame.** The signature becomes `surface_to_long_frame(iv_surface,
  expiries, strikes, spot_price, expiry_datetimes=None, source_grid=None, *,
  forward_prices)`: positional arguments keep their places and the forwards
  are a required keyword. The frame keeps its `spot_price` column and adds
  `forward_price`; `moneyness` is `strike / forward_price`. `forward_price`
  joins the required column sets of the fill, the ATM function and the
  `make_*` IV figures. An expiry with no forward stays in the frame with
  `forward_price` and `moneyness` `NaN`. The fill, the range slice and the
  figures skip those rows, and the smile picker leaves that expiry out; the
  ATM function reports it as `no_forward`; the IV section names it in an
  `st.info` above the IV charts: "No forward reported for <expiry labels>;
  left off the moneyness charts." `mark_iv` and `underlying_price` come from
  the same book summary, so this case is tested on synthetic chains only.
- **Fill.** The 2D linear total-variance fill keeps its contract and its
  strike–time scale; its moneyness coordinate is now K/F, over rows with a
  finite forward. The uniqueness check on (tau, moneyness) still holds, since
  the forward is constant within an expiry. `STRIKE_TIME_SCALE = 8` was
  calibrated on K/S; its comment says it is kept on K/F without
  re-validation.
- **ATM IV.** `atm_term_structure_frame(long_frame)` replaces the
  nearest-strike proxy and drops `max_moneyness_distance`. Per expiry it
  takes the nearest finite OTM IV strictly below the forward and the nearest
  at or above it, interpolates total variance linearly in `ln(K / F)` to
  `ln(K / F) = 0`, and converts back. If a strike sits exactly at the
  forward, its IV is used directly. Band edges are interpolated at the line's
  two bracketing strikes; if either strike lacks that edge, the edge is
  `NaN`. Output columns, which the ATM figure's required set and the details
  expander switch to: always `tau, forward_price, lower_strike, upper_strike,
  lower_iv, upper_iv, bracket_width, iv, status`; `expiry_datetime` and
  `band_low, band_high` only when the input has them, as today. The old
  `strike`, `moneyness`, `atm_distance`, `selection_status` and `source`
  columns go; the band hover names the band without a source label.
  `bracket_width` is `ln(upper_strike / lower_strike)` and shows in hover and
  the details, so a wide bracket is visible (on the frozen snapshot every
  bracket is an adjacent listed pair; the widest is $86,000–$88,000).
  `status` is one of:
  - `interpolated`: both bracketing columns filled.
  - `at_strike`: a strike equals the forward; lower and upper are that
    strike and its IV, `bracket_width` 0.
  - `missing_side`: the side that exists is filled, the other side's strike
    and IV are `NaN`, and `iv`, `bracket_width` and band edges are `NaN`.
  - `no_forward`: everything but `tau` and `expiry_datetime` is `NaN`.
- **Ragged moneyness grid.** With K/F the same strike sits at a different
  moneyness on every expiry row, so figures pivot on `strike` instead of
  `moneyness`, including the hover customdata pivots.
  - Figures receive the range-sliced frame, as today. After the strike
    pivot, a missing (expiry, strike) cell has `NaN` IV and x = strike / that
    row's forward, so no position is ever `NaN`.
  - Heatmap: one `go.Heatmap` trace per expiry, each with its own K/F cell
    edges (log-space midpoints as today) and two y edges, on one shared
    `coloraxis` with a single colourbar. Hover reads K/F from customdata,
    never from `%{x}`. On the tau axis the row edges are the midpoints
    between adjacent taus, the end rows mirrored. Equal expiry spacing moves
    from a category axis to a linear axis with rows at integer positions and
    the expiry labels as tick text. The x axis spans the selected range's
    bounds as today, widened only to show the outermost cells whole.
  - 3D surface: x is a per-cell K/F matrix (expiry × strike). Observed
    markers use the same K/F.
  - Smiles already draw one line per expiry and only change basis.
- **Ranges.** Range names and numbers are unchanged and read in K/F. A cell
  at exactly 0.8 or 1.2 is inside. All listed spans the K/F of listed
  contracts (0.2405–3.0063 on the frozen snapshot), not every cell of the
  rectangular expiry × strike grid, whose unlisted corners reach
  0.2315–3.0384.
- **Sub-day expiries.** An expiry with `tau < 1 / DAYS_PER_YEAR` (strict)
  gets `<1d` appended to its expiry label. One public helper,
  `visualization.expiry_label`, replaces the private label formatter and the
  smile picker's own `strftime` labels; it feeds the Heatmap and 3D y ticks,
  smile legend names, the smile picker, hover and the ATM details, which gain
  a string `expiry` column built with it. The ATM term structure draws it
  with a hollow marker. It is otherwise treated like any other expiry. On the
  frozen snapshot only 2026-10-16 (0.70 days) qualifies.
- **Labels.** Hover adds a Forward line on every IV chart. Every user-facing
  "K / S", moneyness-sense "spot", "Combined" and "proxy" string moves to
  K / F, forward, OTM IV and ATM IV. Known places: the band notes and the
  IV-name builder, the range caption and the strike–time scale note in the
  surface view, the coverage expander caption, the term structure caption,
  its "within 2% of spot" wording and its "no usable ATM proxy" info text,
  the smile view, the figure source labels, the coverage script's docstring
  and headers, README alt text and module table, and the guide's sections on
  IV sources, the spot paragraph, the test list and the ATM limits. The
  README images in `docs/images/` have the old axis title baked in and are
  re-captured.
- **Saved files.** `CALCULATION_VERSION` goes from 4 to 5. Stored settings
  (range by name, IV source, views) keep their format.
- **Conventions that change numbers** (to repeat in the implementation
  summary): forward = median `underlying_price` per expiry; put/call split at
  `K < F` / `K ≥ F`; ATM interpolation in total variance over `ln(K / F)`
  between bracketing strikes; sub-day threshold `tau < 1 day` on ACT/365.
- **Docs.** AGENTS.md contracts ("Moneyness is spot-based K / S", the Combined
  IV and ATM proxy line, the spot paragraph) move to the forward basis;
  `docs/dashboard-guide.md` sections on Combined IV, the axes, smiles, the
  bid–ask band and the ATM term structure are rewritten; README highlights
  follow.
- **Coverage script.** Buckets and the OTM side use K/F; the per-expiry table
  reports the forward and the K/F span.

## Testing Decisions

- Tests check behaviour at the existing public seams, never private helpers:
  the chain parsing helpers, the IV source result, the surface transforms
  (long frame, fill, ranges, ATM IV), the `visualization.make_*` figures, the
  dashboard through Streamlit's AppTest with `options_analytics` functions
  patched on their modules, saved-file reopen, and the coverage script.
  No new seam is needed.
- Forward: a chain with an expiry whose contracts report two levels gets the
  median, including an even-count tie; an expiry with no `underlying_price`
  gets `NaN` and is carried through the fill, ranges, ATM (`no_forward`), the
  figures (absent) and the IV section note.
- OTM IV: a strike just below the forward takes the put, a strike at or just
  above takes the call, and a missing OTM side leaves the cell blank even when
  the other side has IV. A strike between spot and the forward proves the
  split follows the forward.
- ATM IV: a hand-computed total-variance interpolation between two bracketing
  strikes; a strike exactly at the forward (synthetic, since snapshot
  forwards never equal a strike); a forward with every strike on one side
  (`missing_side`); the filled and `NaN` columns of each status; band edges
  interpolated alongside. On the frozen snapshot, pinned within 1e-4
  absolute in decimal IV: Exchange mark 0.70 days = 35.087% (between $82,000
  and $82,500) and 343.7 days = 39.674% (between $86,000 and $88,000); Quote
  midpoint 0.70 days = 35.112% and 343.7 days = 39.678%. The Exchange mark
  pins cannot catch a wrong put/call seam, since mark call and put agree;
  the Quote midpoint pins can.
- OTM IV on the snapshot: Exchange mark values equal the old Combined IV in
  every finite cell; Quote midpoint changes 44 cells by at most 1.08 vol
  points.
- Heatmap hover reports K/F equal to strike / forward for every cell.
- Ranges: cells at K/F exactly 0.8 and 1.2 are inside Core.
- Sub-day: `tau` exactly one day is not sub-day; just under is.
- Figures: one Heatmap trace per expiry with its own K/F edges on a shared
  colour axis, in both tau and equal-spacing modes; the 3D surface's x matrix
  varies by row with no `NaN` x; axis titles read "K / F (log scale)"; hover
  includes the forward; the sub-day expiry carries `<1d` in ticks, legend and
  hover and a hollow ATM marker. Existing tests that read the Heatmap's first
  trace move to the per-row traces.
- Dashboard: labels read OTM IV and ATM IV, the coverage and ATM expanders
  show the new fields, and a version 4 saved file reopens with the recompute
  notice.
- Pinned coverage counts in the coverage script test are recomputed on the
  frozen snapshot after the change (range cells move: Core 504 → 503, Wide
  936 → 938), and the test's comment stops pointing at the old spec's table.
- Prior art: `tests/test_iv_source.py` for the combination rule,
  `tests/test_surface_interpolation.py` for the fill, ranges and ATM frame,
  `tests/test_visualization.py` for figure traces and hover,
  `tests/test_dashboard.py` and `tests/test_dashboard_save_reopen.py` for the
  page, `tests/test_snapshot_coverage.py` for the script.
- Chart changes are accepted by capturing every IV surface range and view, the
  smiles and the ATM term structure in dark and light with the capture script,
  and by checking hover in a browser.

## Out of Scope

- The SVI fit, a fitted ATM, delta-space smiles, 25Δ risk reversal and
  butterfly, constant-maturity tenors and forward vol (Spec 1; see the
  agenda in Further Notes).
- ETH and the coin selector.
- Expected move, implied versus realized, and flow.
- Fetching Deribit futures tickers or changing the snapshot format.
- A put–call parity forward.
- Weighting time by weekday or event; time stays ACT/365.
- Positioning (open interest, gamma exposure) and its spot-based strike
  window.

## Further Notes

- Every convention this spec introduces was chosen against vol-desk practice
  (memory `desk-grade-vol-direction`): ATM forward, OTM smiles against the
  forward, total-variance interpolation.
- **Agenda for the Spec 1 grill.** These conventions date from the
  surface-only scope, before a fit was planned; once SVI lands each is
  revisited:
  1. Exchange mark as the default IV source and the gamma input. The
     proposal is our SVI fit on quotes as the main surface, with Deribit mark
     as a comparison line and a fallback where a fit fails. Which IV feeds
     GEX is Keng's call.
  2. The 2D linear total-variance fill and its strike–time scale, replaced by
     SVI per expiry joined across expiries in total variance.
  3. The AGENTS.md contract that missing quotes stay `NaN` and interpolation
     is a separate operation. A fit fills every cell, so the dashboard must
     instead mark which values lie between listed strikes and which are
     extrapolated.
  4. The Heatmap's Surface/Observed choice, which becomes market points
     against the fitted curve.
  5. The bid–ask band as a display aid, which becomes the test of fit
     quality.
  6. The ATM term structure on listed expiries only, joined by
     constant-maturity tenors (7/30/90 days).
  7. Core/Wide windows in moneyness, against delta windows (e.g. 10Δ–90Δ)
     that compare across expiries.
  8. Whether the headline ATM IV comes from the fit, with the bracketing
     interpolation from this spec kept as a check.
  9. Raw SVI per expiry (most flexible; butterfly and calendar arbitrage
     checked after the fit) against SSVI across all expiries
     (calendar-arbitrage-free by construction; may fit short expiries less
     closely). Show both on the snapshot before choosing.
  10. The forward source. ADR 0001 rejects a put–call parity forward partly
      because Deribit mark is the default source; if item 1 moves the main
      surface to a fit on quotes, that reason weakens, and quote-midpoint
      call and put IVs already differ by up to 3 vol points.
  11. Fit inputs and weights: mid against bid and ask, vega or spread
      weighting, the rule that bid and ask must both solve, the $0.01
      reprice tolerance, zero-bid wings.
  12. The jump at the forward that the no-averaging OTM split leaves in the
      fit inputs.
  13. Sub-day and other short expiries: whether they are fitted, and ACT/365
      against event or weekday time for them.
  14. The display grid: fill only the listed expiry × strike cells, as
      today, or draw a dense log-moneyness grid from the fit.
  15. The optimizer: our own against a library, given the AGENTS.md rule
      that root finding stays in our solver, and deterministic results so
      saved files recompute identically.
- The audit numbers in the Problem Statement come from the frozen snapshot
  and the 2026-11-08 audit in the session handoff; re-run
  `scripts/snapshot_coverage.py` before quoting new coverage figures.
