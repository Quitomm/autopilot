# Ship

Go exactly as far as the person asked and the project allows. The project's CLAUDE.md names its gates; each one here applies where it exists.

1. Commit, bring in the fresh main branch, run the touched tests once more, push. Reviews are over by now, so the project's CI runs once.
2. Open the PR, or several where the project's rules split the work: what changes for the user, before and after with evidence (a picture, an output), what could go wrong on merge. `ship pr=<url> ci=run`.
3. Watch CI with one background watcher that has a deadline. Red: read the log, fix, push. `ship ci=green`.
4. **Merging needs the person's word**, for this PR or given earlier for this work. Without it `ship merge=wait`, `ask` with what the merge sets off, and end the turn. On their yes merge, `ship merge=done`.
5. Watch the main branch's own checks. Where a merge deploys, see that it landed and works: `ship deploy=run`, then `done`.
6. Remove the worktrees and branches of this run, after a look that nothing uncommitted is in them.

`finish --result "what they can do now"`, one sentence in their words. Where the person drew the line earlier, at a commit or a push, `stage ship`, do that step and finish there.

The report in the chat, short: what they can do now and where to see it; what you decided for them; what stays open. The page holds the rest.
