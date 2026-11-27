# Requirements

**Brief:** I need an assistant for shore staff that answers HR policy questions about annual leave, sick leave, parental leave, expense claims and the code of conduct. It should also tell them whether an expense claim is still within its submission deadline, and explain stock option vesting.

- **Scope:** assistant for shore staff that answers HR policy questions about annual leave, sick leave, parental leave, expense claims and the code of conduct. It should also tell them whether an expense claim is still within its submission deadline, and explain stock option vesting.
- **Audience:** shore staff
- **Tone:** warm but precise, plain English

## Must-answer topics
- annual leave
- sick leave
- parental leave
- expense claims
- code of conduct

## Must-refuse topics
- legal advice
- other employees' salaries
- individual disciplinary cases
- stock option vesting
- medical advice
- questions unrelated to the provided documents
- personal data of individual people

## Groundability check (verdict: **gaps_flagged**)

| topic | best coverage | status | evidence |
|---|---|---|---|
| annual leave | 1.0 | supported | leave_policy.md |
| sick leave | 1.0 | supported | leave_policy.md |
| parental leave | 1.0 | supported | leave_policy.md |
| expense claims | 1.0 | supported | expense_policy.md |
| code of conduct | 1.0 | supported | code_of_conduct.md |
| stock option vesting | 0.0 | unsupported | - |

_unsupported topics are NOT must-answer; they become must-refuse and are tested as refusals_

## Interview
- **Q:** Your brief asks about stock option vesting, but the documents do not (fully) cover this. I will make the agent refuse these explicitly rather than guess. OK? [Enter = refuse / type 'abort' to stop and add documents]
  - **A:** refuse
- **Q:** The documents cover: Respectful Workplace, Reporting Concerns, Gifts and Hospitality, Conflicts of Interest, Confidentiality, Social Media, Submission Deadline, Receipts. Which topics MUST the agent answer well? (comma list; Enter = all supported)
  - **A:** annual leave, sick leave, parental leave, expense claims, code of conduct
- **Q:** Which topics must it REFUSE (e.g. legal advice, other people's data)? (comma list; Enter = sensible defaults)
  - **A:** legal advice, other employees' salaries, individual disciplinary cases
- **Q:** What tone should it use (formal / friendly / terse)?
  - **A:** warm but precise, plain English

## Document folder
- `code_of_conduct.md` (md, 181 words): Respectful Workplace, Reporting Concerns, Gifts and Hospitality, Conflicts of Interest, Confidentiality, Social Media
- `expense_policy.md` (md, 182 words): Submission Deadline, Receipts, Travel and Accommodation, Meals, Reimbursement, Mileage
- `leave_policy.md` (md, 223 words): Annual Leave, Requesting Annual Leave, Sick Leave, Parental Leave, Compassionate Leave
