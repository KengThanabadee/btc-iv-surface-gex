# Options Dashboard — Convention research

How comparable products handle the strike range, incomplete GEX and Call/Put IV
views, and which convention this dashboard took from each. Sources were checked
on 2026-11-01 and 2026-11-02. A documented product behaviour is kept apart from
our own choices: a default this project picked is not presented as an industry
convention. The behaviour in use is described in
[dashboard-guide.md](dashboard-guide.md).

## 1. Strike range — starts near spot

The OI and GEX charts open near spot, as Fuelmaps does, rather than on all
strikes. The default is ±10% of spot, shared by the OI and GEX zoom, with a way
back to All strikes. ±10% is our choice, not a calibrated range or an industry
standard.

| Real example | Documented | Not yet confirmable |
| --- | --- | --- |
| [GammaFlip](https://gammaflip.io/methodology) | The app does not filter strikes or set a minimum OI; historical files are limited to ±25% of spot | Does not say which range the screen opens zoomed to. Keeping every strike does not mean every strike appears full-screen on first load |
| [MenthorQ Options Menu](https://menthorq.com/guide/options-menu/) | The Exposure chart zooms the strike range with a vertical bar, scroll/pinch, and shows a current-price marker; expiry selection is separate from the visible range | Does not state a default range as a percentage, or whether totals change with the viewport |
| [Fuelmaps](https://fuelmaps.io/options-analytics/) | Checked again 2026-11-02: OI states "within 15% of spot"; gamma has Near/±10%; the method says Near covers at least a one-day 2σ range | The text gives no complete Near formula. Near is not assumed to equal ±10% or to be a shared standard across sites |

Conclusion: products offer both wide views and near-price focus, with range
controls. These documents give no evidence of a shared default range.

- **All strikes:** shows concentration far from the price too, but a wide range
  can make bars near the current price hard to read.
- **Near spot:** levels near the price read clearly, but distant OI needs
  zooming out.
- The strike range is a display zoom over the full snapshot and the selected
  expiries. Any summary total states its calculation scope separately from the
  viewport.
- Alternatives considered: ±20% with All strikes, and All strikes with zoom.
  Near spot was chosen to match Fuelmaps' starting view.

A later look at the live GammaFlip, MenthorQ and Fuelmaps pages agreed with
the documents: the Fuelmaps options page loaded with Near selected and ±10%
available. No shared default across products was found.

## 2. GEX when some constituent contracts are missing

One strike can aggregate several expiries and both Call/Put, while some
contracts lack IV or gamma. The dashboard draws a bar only when every
contract at the strike is computable; otherwise it shows an **Incomplete data**
marker with the partial subtotal and coverage, or **Insufficient data** when no
contract is computable. The sources below informed the choice; they are not a
convention shared by every product.

- [IBKR Option Columns](https://www.ibkrguides.com/traderworkstation/option-columns.htm)
  states that IV is not shown when the midpoint IV does not converge.
- [Cboe DataShop FAQ](https://datashop.cboe.com/faqs) states that, for Greeks,
  the offer is used when IV cannot be found from the mid. This is that
  product's method; the dashboard takes gamma from Exchange mark IV and never
  substitutes another IV.
- No convention for incomplete aggregated GEX bars was found in these sources.
- Rule: a strike with incomplete data shows the **Incomplete data** or
  **Insufficient data** marker instead of a bar, with the partial subtotal,
  coverage and what is missing in the details. Net and Gross use the same
  rule, and OI still shows as before.
- Zero OI gives a zero contribution, not missing data; missing OI counts as
  missing. A partially computed total is never presented as the complete total,
  because Net can have the wrong sign.

## 3. Viewing IV split by Call/Put — not built

A Calls / Puts / blended selector for the smile was considered and set aside.
The dashboard keeps one IV per strike (OTM IV) and an IV source selector.

- [Optionomics Volatility Skew](https://docs.optionomics.ai/analytics/volatility-skew/)
  shows Call IV and Put IV lines with an expiry selector.
- [IBKR Volatility Lab](https://ibkrguides.com/traderworkstation/volatility.htm)
  compares skew across expiries; it does not establish three expiries as the
  default.
- A bid–ask IV band must trace back to its source contracts; a point that
  blends a Call and a Put has no single tradable quote interval.

## Source review

Two research passes split the strike range from the other topics. Each report
was then checked against the sources themselves: the GammaFlip, MenthorQ,
Fuelmaps, IBKR Option Columns, Optionomics and Cboe FAQ pages were opened and
confirmed, which corrected the notes on viewport versus coverage, optional
totals, and not extending per-side surfaces automatically.

## Correctness requirements carried into the dashboard

Bid, mid and ask are computed separately, with provenance, missingness and
units kept, all from the same snapshot. Display-interpolated IV never feeds
per-contract gamma.
