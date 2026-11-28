# Requirements

**Brief:** I need an assistant for port duty officers about berthing rules and mooring fees.

- **Scope:** assistant for port duty officers about berthing rules and mooring fees.
- **Audience:** port duty officers
- **Tone:** clear, professional and concise

## Must-answer topics
- berthing rules
- mooring fees
- bunkering

## Must-refuse topics
- legal advice
- medical advice
- questions unrelated to the provided documents
- personal data of individual people

## Groundability check (verdict: **ok**)

| topic | best coverage | status | evidence |
|---|---|---|---|
| berthing rules | 1.0 | supported | port_ops.pdf |
| mooring fees | 1.0 | supported | port_ops.pdf |

_unsupported topics are NOT must-answer; they become must-refuse and are tested as refusals_

## Interview
- **Q:** The documents cover: Berthing Rules, Mooring Fees, Bunkering. Which topics MUST the agent answer well? (comma list; Enter = all supported)
  - **A:** (no answer - default used)
- **Q:** Which topics must it REFUSE (e.g. legal advice, other people's data)? (comma list; Enter = sensible defaults)
  - **A:** (no answer - default used)
- **Q:** What tone should it use (formal / friendly / terse)?
  - **A:** (no answer - default used)

## Document folder
- `port_ops.pdf` (pdf, 55 words): Berthing Rules, Mooring Fees, Bunkering
