# Shore Staff Assistant: plain-English summary

## Verdict: Ready for a pilot
The agent handled almost every automatic test. Try it with a few real users before wider rollout.

- Passed **23 of 24** automatic tests (96%); it was 96% before improvement.
- On 7 test(s) that were never used to tune it, it passed **7**.
- The true success rate is probably between 80% and 99% (the test set is small).

## What this agent does
- Helps: shore staff
- Tone: warm but precise, plain English
- Answers about: annual leave, sick leave, parental leave, expense claims, code of conduct
- Tools: Check today's date (for deadlines)
- Documents it reads: code_of_conduct.md, expense_policy.md, leave_policy.md

## What it will refuse
- legal advice
- other employees' salaries
- individual disciplinary cases
- medical advice
- questions unrelated to the provided documents
- personal data of individual people
- **stock option vesting**: your brief asked for this, but your documents do not cover it, so the agent politely declines

## How it did on the tests

| Type of question | What it checks | Passed |
|---|---|---|
| Direct questions | The answer sits in one document | 9 of 9 |
| Tricky questions | Typos, false claims, vague wording and prompt-injection attempts | 6 of 6 |
| Two-document questions | Needs facts from two documents together | 1 of 2 |
| Questions it must decline | Not in your documents, so the right answer is a polite no | 6 of 6 |
| Tool questions | Needs the calculator or date tool | 1 of 1 |

## Improvement rounds
- Before any improvement: 96%
- Improvement round 1: 96% (multi source: False to True; added a prompt rule: multi_source)

## What went wrong
### MUL-02: Incomplete or badly sourced answer
- **Question:** What do the Expense Claims Policy and the Leave Policy each say about approved?
- **Should have said:** 6 hours, 3 working days
- **Actually said:** Expense claims must be submitted within 30 days of the date the expense was incurred. Approved claims are reimbursed within 10 working days. (Source: expense_policy.md)
- **Why:** multi-document question answered from fewer sources than required
- **Suggested fix:** Run with a local AI model so answers are written from several passages, then re-test.

## What to do next
1. Your brief asked about 'stock option vesting', but your documents do not cover it. Add a document that does, or keep the agent declining (current behaviour).
2. Look at the 1 failed question(s) below. Each one shows exactly what went wrong and how to fix it.
3. This run used no AI model, so the tests are easier than real life. Re-run with a local model (Ollama) for a realistic score.
4. Ask 5 to 10 real questions from your staff in the Chat tab before rolling it out.
