# Check

**First your own live look**, when the change can be seen or felt only while running: open it and use it as the person would, on their sizes and data. Fix what you see and commit, so the others judge the final state.

Then both at once, in one message:

- **Review.** A fresh agent with `prompts/reviewer.md`, the base, the head, one sentence on what the change is for. It makes two passes: does it break, then `ponytail:ponytail-review`. Big, deep or risky work (sign-in, money, permissions, data that can be lost, things running at once) gets two agents, one per pass: two pairs of eyes find more, and side by side they take no longer.
- **Acceptance.** A fresh agent with `prompts/acceptor.md`, the person's words verbatim (`status` prints them; leave out the refused and postponed) and how to run the result. No plan, no variants, no reasons.

`check live start`, then `check review start` and `check accept start`, and `ok` or `bad` with a note as each ends.

One round of fixes for all of it together: you, or one agent when the work was big. Judge each finding against the code first; a wrong one is dropped with a reason, a matter of taste is dropped. Run the touched tests again. Whoever found something serious looks once more at that place alone. A second serious round means the approach is wrong: tell the person.

Small, low-risk normal work: review and acceptance may be one agent with both prompts.

Done when each wish is `done`, or `need`, `later` or `no` with the person's reason, and the checks are green. What you could not check goes to `left`, and so does the limit in every `shortcut:` comment the change adds.
