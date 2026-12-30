# Check

Each pull request is checked by itself, before its merge.

**First both at once**, in one message:

- **Review** (`02 review: …`). A fresh agent with `prompts/reviewer.md`, the base, the head, one sentence on what the change is for. Risky work (sign-in, money, permissions, data that can be lost, things running at once) gets an agent per pass, big work an agent per part.
- **Acceptance** (`02 accept: …`). A fresh agent with `prompts/acceptor.md`, the person's words verbatim (leave out the refused and postponed) and how to run the result. No plan, no variants, no reasons. A small low-risk change: one agent with both prompts.

`check live|review|accept start`, and `ok` or `bad` with a note as each ends.

One round of fixes for all of it together. Judge each finding against the code first; a wrong one and a matter of taste are dropped. Whoever found something serious looks once more at that place alone; what is not serious by then goes to `left`, not into another round. A second serious round means the approach is wrong: tell the person.

**Then your own live look**, on the final state, after all the fixes and before the push: use it as the person would, on their sizes and data, where the change can be seen or felt only while running. Fix what you see and look at that place again. A fix that changed more than its own place goes back to its reviewer.

What you could not check goes to `left`, and so does the limit in every `shortcut:` comment the change adds.
