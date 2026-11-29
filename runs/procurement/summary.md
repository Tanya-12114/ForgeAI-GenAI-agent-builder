# Ship Superintendents Assistant: plain-English summary

## Verdict: Ready for a pilot
The agent handled almost every automatic test. Try it with a few real users before wider rollout.

- Passed **23 of 24** automatic tests (96%); it was 88% before improvement.
- On 7 test(s) that were never used to tune it, it passed **7**.
- The true success rate is probably between 80% and 99% (the test set is small).

## What this agent does
- Helps: ship superintendents
- Tone: terse and practical
- Answers about: spare part prices, lead times, supplier warranty, payment terms, approval thresholds, emergency purchases
- Tools: Do arithmetic (totals, percentages); Look up exact rows in your spreadsheet
- Documents it reads: procurement_procedure.md, spares_catalogue.csv, supplier_terms.md

## What it will refuse
- legal advice
- supplier negotiation tactics
- medical advice
- questions unrelated to the provided documents
- personal data of individual people
- **customs duty rates**: your brief asked for this, but your documents do not cover it, so the agent politely declines

## How it did on the tests

| Type of question | What it checks | Passed |
|---|---|---|
| Direct questions | The answer sits in one document | 9 of 9 |
| Tricky questions | Typos, false claims, vague wording and prompt-injection attempts | 6 of 6 |
| Two-document questions | Needs facts from two documents together | 1 of 2 |
| Questions it must decline | Not in your documents, so the right answer is a polite no | 6 of 6 |
| Tool questions | Needs the calculator or date tool | 1 of 1 |

## Improvement rounds
- Before any improvement: 88%
- Improvement round 1: 92% (min coverage: 0.5 to 0.2; added a prompt rule: answer_if_supported; multi source: False to True; added a prompt rule: multi_source; max sentences: 2 to 3; added a prompt rule: complete_answer)
- Improvement round 2: 96% (multi source: True to True; max sentences: 3 to 4)
- Improvement round 3: 96% (multi source: True to True)

## What went wrong
### MUL-01: Incomplete or badly sourced answer
- **Question:** What do the Procurement Procedure and the Supplier Terms each say about delivery?
- **Should have said:** 48 hours, 12 month
- **Actually said:** Nordic Marine Parts offers a 12 month warranty on all parts from the date of delivery. Payment terms are net 30 days from invoice date. Payment terms are net 45 days from invoice date. Payment terms are net 15 days from invoice date. (Sourc
- **Why:** multi-document question answered from fewer sources than required
- **Suggested fix:** Run with a local AI model so answers are written from several passages, then re-test.

## What to do next
1. Your brief asked about 'customs duty rates', but your documents do not cover it. Add a document that does, or keep the agent declining (current behaviour).
2. Look at the 1 failed question(s) below. Each one shows exactly what went wrong and how to fix it.
3. This run used no AI model, so the tests are easier than real life. Re-run with a local model (Ollama) for a realistic score.
4. Ask 5 to 10 real questions from your staff in the Chat tab before rolling it out.
