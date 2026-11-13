# 04: ATM IV at the forward

**What to build:** The ATM term structure shows ATM IV, the IV at `K = F` of each expiry: total variance interpolated linearly in `ln(K / F)` between the nearest finite OTM IV strike strictly below the forward and the nearest at or above it, converted back to IV. A strike exactly at the forward gives its IV directly. Without a finite strike on both sides the value is missing; nothing is extrapolated. Band edges are interpolated at the same two strikes. Each expiry gets a status (`interpolated`, `at_strike`, `missing_side`, `no_forward`) and a bracket width `ln(upper / lower)`. Hover shows the forward and each bracketing strike with its IV; the ATM details expander lists forward, bracketing strikes, bracket width and status. Labels say "ATM IV", and the guide's ATM section is rewritten. See `../spec.md` (Implementation Decisions: ATM IV, with its output columns and statuses) and `GLOSSARY.md` (ATM IV).

**Blocked by:** 03

**Status:** resolved

**Model:** opus

- [x] A hand-computed total-variance interpolation between two bracketing strikes matches; band edges are interpolated alongside.
- [x] A synthetic strike at the forward gives `at_strike` with bracket width 0; every strike on one side gives `missing_side`; a `NaN` forward gives `no_forward`; each status fills and blanks the columns the spec lists.
- [x] On the frozen snapshot within 1e-4: Exchange mark 0.70 days 0.35087 and 343.7 days 0.39674; Quote midpoint 0.70 days 0.35112 and 343.7 days 0.39678.
- [x] No user-facing "proxy" or "within 2% of spot" wording remains.
- [x] The ATM term structure captured in dark and light and viewed; hover checked in a browser.
- [x] Lint and tests pass; the summary names the ATM interpolation convention.

## Comments

- 2026-11-13: Resolved on `forward-basis` (745677d); review fixes at 2402695.
