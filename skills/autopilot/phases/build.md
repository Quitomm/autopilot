# Build

Work in a branch of its own worktree, cut from the fresh main branch; the person's checkout stays as it is. A new project has its first commit instead.

The full test suite is CI's, for you as for the agents: on the person's computer run only the tests of what changed, after a merge of the parts and before a push too. A project without CI gets one full run, before the push.

**Normal: you write.** `tasks` with two to five steps the person would recognise, then one after another: `task 01 start` … `task 01 done`, chained. New logic gets a test that fails without it. Run the tests of what you touched, and `tests 34/0`.

**Big: builders write**, every part, the first one too. Yours is joining the parts, the live look and the person.

The core goes alone. When it runs, look at it yourself, show it to the person as it is, with what is still bad about it, `ask`, and end the turn. `first shown` with their words opens the rest. What they say may change the plan: change it before you go on.

1. One agent per task with no open `after`, all in one message, each in its own worktree (`isolation: "worktree"`), its description beginning with the task's number: `02 build: …`. The dispatch: "Read `<this skill>/prompts/builder.md`", the task's wishes verbatim, `borders.md`, the files to read with line ranges, the test command, the branch to start from. A study's report goes into the dispatch; its author does not build.
2. As one returns: merge its branch into the one it ships with, run the tests of what it touched, start its review and what it unblocked.
3. What came back half done, or what you thought of meanwhile, is a new task for a fresh agent. A builder that comes back stuck gets one answer or one better brief. Stuck again means the cut was wrong: change the task or do it yourself.

Anything other parts stand on is reviewed before they build on it, beside the next task.

Something you learn may change the choice the person made. Then stop and ask, with the new price.
