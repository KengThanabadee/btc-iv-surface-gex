# Measure moneyness and ATM against each expiry's forward

Each expiry's options are priced off that expiry's forward, and vol desks
quote smiles and ATM against it, so moneyness is `K / F` and ATM IV sits at
`K = F`. Spot remains the basis for USD conversion and gamma exposure. Spot
was used before; on the 2026-10-15 snapshot the forward ran up to 5% above
spot at one year, which put the old ATM strike and the put/call split on the
wrong side of the money for the long expiries.

The forward of an expiry is the median `underlying_price` of its contracts.
Every contract of an expiry reports the same Deribit underlying (its future,
or a synthetic one when no future is listed), but Deribit builds its book
summary from per-contract state refreshed at slightly different moments, so
one capture holds two to five levels within about $18; the median keeps one
value per expiry.

## Considered Options

- Forward implied from put–call parity on quote midpoints: rejected, it moves
  with the bid–ask spread and departs from the forward behind Deribit's
  `mark_iv`, the default IV source.
- Fetching the futures' book summary as its own request: rejected. It reads
  the same futures prices that Deribit already attaches to each option, but
  at a different moment from the options' `mark_iv`. Expiries whose options
  reference a synthetic underlying (`SYN.BTC-…`) would still need the
  option-side value, and the snapshot format would change for a 0.01%
  difference.
