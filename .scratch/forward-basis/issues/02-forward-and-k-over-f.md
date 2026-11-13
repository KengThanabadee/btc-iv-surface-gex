# 02: Moneyness measured against each expiry's forward

**What to build:** Every moneyness chart (Heatmap, 3D surface, IV smiles) reads K/F, where F is the expiry's forward: the median of finite, positive `underlying_price` over that expiry's contracts. Axes are titled "K / F (log scale)" and every IV chart's hover adds a Forward line. The filled surface interpolates on K/F and maturity with the strike–time scale kept at 8. Core (0.8–1.2), Wide (0.5–2.0) and All listed read in K/F, cells at exactly 0.8 and 1.2 inside Core. An expiry with no forward stays out of the moneyness charts and the smile picker, and the IV section names it in a note above the IV charts. Spot keeps USD conversion, gamma exposure, the open-interest window and the Quote midpoint solver's inputs. Saved files move to calculation version 5, and version 4 files reopen with the recompute notice. The coverage script buckets by K/F and reports each expiry's forward and K/F span. The guide's axis and range sections describe K/F. See `../spec.md` (Solution; Implementation Decisions: Forward per expiry, IV source result, Long frame, Fill, Ranges, Saved files, Coverage script), `docs/adr/0001-forward-basis.md` and `GLOSSARY.md` (Spot, Forward, Moneyness).

**Blocked by:** 01

**Status:** resolved

**Model:** opus

- [x] An expiry whose contracts report two levels gets their median, including an even count; an expiry with no `underlying_price` gets `NaN` and is carried through the fill, ranges, figures (absent) and the IV section note.
- [x] Heatmap hover reports K/F equal to strike / forward for every cell; axis titles read "K / F (log scale)"; hover includes the forward.
- [x] Cells at K/F exactly 0.8 and 1.2 are inside Core; All listed spans the listed contracts' K/F (0.2405–3.0063 on the frozen snapshot).
- [x] The fill's scale comment says 8 was calibrated on K/S and kept on K/F without re-validation.
- [x] A version 4 saved file reopens with the recompute notice.
- [x] The coverage script test pins Core 503 and Wide 938 cells, recomputed on the frozen snapshot.
- [x] Every IV surface range and view and the smiles captured in dark and light and viewed; hover checked in a browser.
- [x] Lint and tests pass; the summary names the forward convention and why.

## Comments

- 2026-11-13: Resolved on `forward-basis` (b1930fc); review fixes at 2402695.
