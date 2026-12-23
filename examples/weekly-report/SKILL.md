---
name: weekly-report
description: Turn a week of commits, pull requests and notes into a short status update for a team lead or manager. Use when the user asks for a weekly report, weekly update, status report, standup summary, progress log, work log, or a "what did I do this week" summary from a Git repository or notes file — even if they do not say "weekly report."
---

# Weekly report

Write one short, outcome-first status update the user can paste into Slack, email or a 1:1 doc.

## Steps

1. **Fix the date range.** Default to the last 7 days ending today. If the user names a range
   ("since Monday", "past two weeks"), use it.
2. **Collect the raw material.**
   - In a Git repository, run the bundled script from the skill directory:

     ```bash
     python3 scripts/commit_digest.py --days 7
     ```

     It prints one line per commit, grouped by day: `date · subject (short hash)`.
     Pass `--since 2026-12-15 --until 2026-12-21` for an explicit range, or
     `--path src/api` to narrow it.
   - If there is no Git history, or the user pasted notes, use what they gave you instead of
     inventing activity.
3. **Group by outcome, not by file.** Collapse commits that belong to one change. Three
   fixes to the same retry path are one bullet: "Made the retry path survive timeouts".
4. **Sort into four headings** and drop any heading that is empty:

   ```markdown
   ## Weekly update — <start date> to <end date>

   **Shipped**
   - <what changed, and why it matters>

   **In progress**
   - <what is underway, and how far along>

   **Blocked / needs a decision**
   - <what is stuck, and from whom>

   **Next week**
   - <the next 1-3 items>
   ```

5. **Keep it tight.** Five to eight bullets in total. Mention a pull request or commit only
   when it proves the point (`(#482)`); never paste raw hashes into a heading.
6. **Match the user's language.** Write in the language of the request.

## Rules

- Every bullet is an outcome a manager cares about, not a file name.
- If the week was thin (under three commits), say so in one line and ask for notes rather
  than padding.
- Put anything that needs a decision from someone else under **Blocked / needs a decision**.
- Do not claim work that the commits or notes do not support.

## Example

Input: 11 commits touching `retry.py`, `client.py` and two tests, plus a note that the
billing migration is waiting on a schema review.

Output:

```markdown
## Weekly update — Dec 15 to Dec 21

**Shipped**
- Retry path now survives gateway timeouts instead of failing the whole batch (#482)
- Client tests cover the timeout and half-open cases

**Blocked / needs a decision**
- Billing migration is waiting on the schema review from the platform team

**Next week**
- Finish the billing migration once the review lands
```
