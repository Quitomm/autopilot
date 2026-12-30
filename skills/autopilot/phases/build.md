# Build

Work in a branch of its own worktree, cut from the fresh main branch; the person's checkout stays as it is. A new project has its first commit instead.

Before the first line of code invoke the `ponytail:ponytail` skill, unless its rules are already in front of you: the cheapest place to remove code is before it is written.

**Normal: you write.** `tasks` with two to five steps the person would recognise, so the page can show progress, then one after another: `task 01 start` … `task 01 done`, chained. New logic gets a test that fails without it, also for its failed and disconnected cases. Run the tests of what you touched, and `tests 34/0`.

**Big: builders write.**
1. `task 01 02 start`, and in the same message one agent per task with no open `after`, each in its own worktree (`isolation: "worktree"`). The dispatch: "Read `<this skill>/prompts/builder.md`", the task's wishes verbatim, `borders.md`, the files to read with line ranges, the test command, the branch to start from.
   Whoever studied a part builds it (`SendMessage`): it knows the code already.
2. The code is theirs. Yours is joining it, the live look and the person.
3. As one returns: merge its branch into the one it ships with, run its tests, `task 01 done`, start what it unblocked.
4. A builder that comes back stuck gets one answer or one better brief. Stuck again means the cut was wrong: change the task or do it yourself.

Sign-in, money, permissions, keys, deletion and anything other parts stand on: have the task reviewed (`prompts/reviewer.md`) before others build on it, beside the next task.

Something you learn may change the choice the person made. Then stop and ask, with the new price.
