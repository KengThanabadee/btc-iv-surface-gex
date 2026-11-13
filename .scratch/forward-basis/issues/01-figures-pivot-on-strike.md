# 01: IV figures place each cell by its own row's moneyness

**What to build:** The Heatmap and 3D surface lay out cells by expiry and strike, and each cell takes its moneyness from its own row, so a later basis where the same strike sits at a different moneyness on every expiry draws correctly. The Heatmap draws one `go.Heatmap` trace per expiry, each with its own log-space cell edges and two y edges, on one shared `coloraxis` with a single colourbar, in both tau and equal-spacing modes. On the tau axis row edges are the midpoints between adjacent taus, the end rows mirrored; equal spacing uses a linear axis with rows at integer positions and expiry labels as tick text. The 3D surface takes x as a per-cell moneyness matrix (expiry × strike), and observed markers use the same values. Hover reads moneyness from customdata. Moneyness is still K/S in this ticket, so every chart looks as it does today. See `../spec.md` (Implementation Decisions: Ragged moneyness grid).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The Heatmap has one trace per expiry on a shared colour axis with one colourbar, in tau and equal-spacing modes.
- [x] The 3D surface's x is a matrix with one row per expiry and no `NaN` x; observed markers sit at the same x.
- [x] Heatmap hover reports moneyness equal to strike / spot for every cell.
- [x] Every IV surface range and view looks as before in dark and light (captured with the capture script and viewed).
- [x] Tests that read the Heatmap's first trace read the per-row traces; lint and tests pass.

## Comments

- 2026-11-13: Resolved on `forward-basis` (45df179); review fixes at 2402695.
