# Plan (big work only)

1. Write down the borders between the parts before anything is built: names, types, routes, tables, who owns which file. One page in the run's folder (`ap.py status` names it): `borders.md`. Builders get it, and nothing in it changes in silence.
2. Cut the work into tasks a person would recognise ("Кнопка на плитке", not "refactor hooks"). A task is one dense piece for one builder, up to about 3000 changed lines. Fewer, larger tasks beat many small ones: every builder reads the code anew.
3. Tasks that touch the same files run one after another (`after`); the rest run together, three at most.
4. `tasks`, one per line, each naming the wishes it covers. The tool prints wishes that are in no task.

A change of a contract that others use goes in three steps: add the new, move the users, remove the old.
