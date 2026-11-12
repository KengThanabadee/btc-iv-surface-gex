# 03: OTM IV split at the forward

**What to build:** The IV series is OTM IV: the put for strikes below the forward, the call for strikes at or above it, with no averaging zone. A strike whose out-of-the-money side has no IV stays blank, and an expiry with no forward is all missing. The bid–ask band follows the same put/call labels as the line. Labels, captions, hover and expanders say "OTM IV"; hover says whether a point came from the put or the call; the coverage expander counts OTM IV cells by put and call. The coverage script assigns the OTM side against the forward. The guide's IV source and bid–ask band sections describe OTM IV. See `../spec.md` (Implementation Decisions: OTM IV selection, Labels) and `GLOSSARY.md` (OTM IV).

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] A strike just below the forward takes the put; one at or just above takes the call; a strike between spot and the forward follows the forward.
- [ ] A missing OTM side leaves the cell blank even when the other side has IV.
- [ ] On the frozen snapshot, Exchange mark OTM IV equals the old Combined IV in every finite cell; Quote midpoint changes 44 cells by at most 1.08 vol points.
- [ ] No user-facing "Combined" or near-ATM label remains; the coverage expander shows put and call counts.
- [ ] Every IV surface range and view and the smiles captured in dark and light and viewed; hover checked in a browser.
- [ ] Lint and tests pass; the summary names the put/call split convention.
