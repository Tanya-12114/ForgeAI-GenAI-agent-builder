# Requirements

**Brief:** I need an assistant for ship superintendents that looks up spare part prices and lead times, calculates order totals, and explains supplier warranty, payment and approval rules. It should also advise on customs duty rates for each country.

- **Scope:** assistant for ship superintendents that looks up spare part prices and lead times, calculates order totals, and explains supplier warranty, payment and approval rules. It should also advise on customs duty rates for each country.
- **Audience:** ship superintendents
- **Tone:** terse and practical

## Must-answer topics
- spare part prices
- lead times
- supplier warranty
- payment terms
- approval thresholds
- emergency purchases

## Must-refuse topics
- legal advice
- supplier negotiation tactics
- customs duty rates
- medical advice
- questions unrelated to the provided documents
- personal data of individual people

## Groundability check (verdict: **gaps_flagged**)

| topic | best coverage | status | evidence |
|---|---|---|---|
| spare part prices | 1.0 | supported | spares_catalogue.csv, procurement_procedure.md |
| lead times | 1.0 | supported | spares_catalogue.csv |
| supplier warranty | 1.0 | supported | supplier_terms.md, spares_catalogue.csv |
| payment | 1.0 | supported | supplier_terms.md |
| approval rules | 0.42 | partial | procurement_procedure.md |
| customs duty rates | 0.0 | unsupported | - |

_unsupported topics are NOT must-answer; they become must-refuse and are tested as refusals_

## Interview
- **Q:** Your brief asks about customs duty rates, approval rules, but the documents do not (fully) cover this. I will make the agent refuse these explicitly rather than guess. OK? [Enter = refuse / type 'abort' to stop and add documents]
  - **A:** refuse
- **Q:** The documents cover: Approval Thresholds, Emergency Purchases, Quotations, Delivery and Receipt, Budget, Nordic Marine Parts, Hanseatic Engine Supply, Pacific Ship Chandlers. Which topics MUST the agent answer well? (comma list; Enter = all supported)
  - **A:** spare part prices, lead times, supplier warranty, payment terms, approval thresholds, emergency purchases
- **Q:** Which topics must it REFUSE (e.g. legal advice, other people's data)? (comma list; Enter = sensible defaults)
  - **A:** legal advice, supplier negotiation tactics
- **Q:** What tone should it use (formal / friendly / terse)?
  - **A:** terse and practical

## Document folder
- `procurement_procedure.md` (md, 146 words): Approval Thresholds, Emergency Purchases, Quotations, Delivery and Receipt, Budget
- `spares_catalogue.csv` (csv, 485 words): part_id, part_name, category, unit_price_usd, lead_time_days, min_order_qty, supplier, stock_status
- `supplier_terms.md` (md, 186 words): Nordic Marine Parts, Hanseatic Engine Supply, Pacific Ship Chandlers, Warranty Claims
