# Ship

Go exactly as far as the person asked and the project allows. The project's CLAUDE.md names its gates; each one here applies where it exists. Every pull request goes this way by itself, as soon as it is ready.

1. Commit, bring in the fresh main branch, run the project's own gate before a push (not the full test suite, that is CI's), push.
2. Open the PR and name it to the page: `ship P1 pr=<url>`. Its text: what changes for the user, before and after with evidence, what could go wrong on merge. From here the page takes CI and the merge from GitHub by itself.
3. Watch CI with one background watcher that has a deadline. Red: read the log, fix all of it, push once.
4. **Merging needs the person's word**, for this PR or given earlier for this work. Without it `ship P1 merge=wait`, `ask` with what the merge sets off, and end the turn.
5. Watch the main branch's own checks. Where a merge deploys, see that it landed and works: `ship P1 deploy=run`, then `done`; where it puts nothing out, `deploy=none`.
6. Remove the worktrees and branches of this run, after a look that nothing uncommitted is in them.

`finish --result "what they can do now"`, one sentence in their words. Where the person drew the line earlier, at a commit or a push, finish there.

The report in the chat, short: what they can do now and where to see it; what you decided for them; what stays open.
