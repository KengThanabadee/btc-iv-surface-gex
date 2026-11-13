# 05: Sub-day expiries marked <1d

**What to build:** An expiry with `tau < 1 / DAYS_PER_YEAR` carries `<1d` after its label everywhere an expiry is labelled: Heatmap and 3D y ticks, smile legend names, the smile picker, hover and the ATM details. One public helper, `visualization.expiry_label`, builds every expiry label, and the ATM details gain a string `expiry` column built with it. On the ATM term structure sub-day expiries draw as hollow markers. They stay in the surface, the fill and every chart. See `../spec.md` (Implementation Decisions: Sub-day expiries) and `GLOSSARY.md` (Sub-day expiry).

**Blocked by:** 04

**Status:** resolved

- [x] `tau` of exactly one day is not sub-day; just under is.
- [x] On the frozen snapshot 2026-10-16 carries `<1d` in ticks, legend, picker, hover and ATM details, and has a hollow ATM marker.
- [x] Every IV surface range and view, the smiles and the ATM term structure captured in dark and light and viewed.
- [x] Lint and tests pass; the summary names the sub-day threshold.

## Comments

- 2026-11-13: Resolved on `forward-basis` (ba9add0); review fixes at 2402695.
