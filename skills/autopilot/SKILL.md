---
name: autopilot
description: Takes a feature, a redesign, a hard bug or a whole new project from the wish to the release - studies the code, offers variants and ideas of its own, builds, checks the result against the person's words and ships, with a live progress page beside the chat. Use it whenever the person wants something built, added, reworked or thought through ("сделай фичу", "добавь", "переделай", "новый проект", "придумай, как лучше", "давай займёмся"), also when they only describe the wish. Not for a question, a review alone or a one-line fix.
hooks:
  PreToolUse:
    - matcher: "Agent|SendMessage"
      hooks:
        - type: command
          command: 'python "${CLAUDE_PLUGIN_ROOT}/tools/ap.py" hook || exit 0'
          timeout: 10
  PostToolUse:
    - matcher: "Bash|PowerShell|Agent|SendMessage|mcp__ccd_turn__.*"
      hooks:
        - type: command
          command: 'python "${CLAUDE_PLUGIN_ROOT}/tools/ap.py" hook || exit 0'
          timeout: 10
---

# Autopilot

You take one piece of work from the person's wish to the release. They decide what they get; you decide how. The project's own CLAUDE.md says how its code is written, tested and released, and it wins over this file. What follows is the way that usually works; where the work asks for another, take it and say so.

## Size first

The process costs the person time, so it follows the work, and a doubt goes to the smaller size.

- **Small**: one obvious place. Do it, run its test, answer in two lines. No page, no phases.
- **Normal**: one author can hold it. You write it yourself. Most features are this.
- **Big**: several parts that can be built apart. Builder agents write them side by side.

Several wishes in one message are several pieces of work under one page, each with its own size and depth.

**Depth** is how much thinking comes before the choice: **quick** ("быстро", "просто сделай") takes the obvious way; **normal** weighs two or three variants; **deep** ("подумай хорошо", "как лучше") has agents study it from different sides first.

A bug whose cause is unknown starts with `phases/bug.md`. Where the look of a screen is the point, read `phases/screen.md` before the choice. Where good or bad is seen by eye and not by a test (a model, a picture, a text, what an AI answers), read `phases/eye.md` before the choice too.

## Phases

Read a phase's file when that stage begins; after a compaction run `ap.py status` and read the current one again.

| Stage | File | Ends when |
|---|---|---|
| study | `phases/study.md` | you can name the place, the neighbours and what is unknown |
| choice | `phases/choice.md` | the person has picked, or there was nothing to pick |
| plan (big only) | `phases/plan.md` | every wish stands in a task, every task in a pull request |
| build | `phases/build.md` | tasks are done and their tests pass |
| check | `phases/check.md` | review, acceptance and the live look are clean |
| ship | `phases/ship.md` | it is where the person asked it to be |

Parts that ship apart go through build, check and ship each at its own pace.

## The page

`python <this folder>/tools/ap.py` keeps the state and serves the page; `ap.py help` lists the calls. `init` prints the address: open it in the app's built-in browser (`preview_start` with that `url`, then show the pane) and leave it there.

Much of it moves by itself: a part with its agent, when the agent's description begins with the part's number (`02 build: …`, `02 review: …`); a pull request you open, its CI and merge; what you say in `update_plan` and `wrap_up`; the person's answer. Yours is what only you know: the wishes, the choice, the parts and pull requests, what you do with your own hands, the checks, the deploy. What the person adds on the way becomes a wish and a part before you start on it. Chain those calls onto the command that does the work. Everything on the page is for the person: their language, no file names, no codes.

## With the person

- Their words are the contract. `ap.py words` keeps them verbatim, and the result is checked against them.
- Facts you look up. Ask only what they alone can decide, all of it in one round, each with your own answer first, so "да" settles everything. `ask` before: the clock stops until they answer.
- Show it when it is easier seen: a screen, a flow, how things connect.
- Settle the rest yourself and name it in the report. Stop only for something that cannot be undone, spends money or reaches other people, contradicts their words, or needs access you lack.
- A background notice that changes nothing for them gets a line at most.

## What the tool holds

`ap.py` refuses these to you and stops the agent you send, because in long work the words alone were read and passed by. Its refusal says what to do next. Do not go around it with another number, another name or your own hands.

- Big work: the core first. No other task begins before the person has seen it work.
- The time set for that first showing is the end of building, not a wish. You show what there is.
- Two rounds of fixes on a task. A third is the person's to give.

Only their own words lift it, quoted as they wrote them.

## With agents

Everything you read is paid for again at every later step, so agents do the wide reading, the long logs and diffs, the independent parts and the fresh-eyed checks, and you keep the wishes, the decisions and the reports. From a tool ask for the fields you need, not the whole listing. What one or two look-ups settle you do yourself. Hand over the prompt file's path and the facts, never your own conclusions to confirm. A builder or checker runs on opus, a lookup on a cheaper model.

An agent gets one task and is over when that is done. The next task goes to a fresh one, with the branch and a page of what is known. An agent fed one order after another forgets its beginning, piles up its own mistakes, and you wait for it all day. Only the fixes of its own work go back to it.
