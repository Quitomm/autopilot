# Plan (big work only)

1. Name the core: the part of the wish that is most likely to fail or to disappoint, with all it needs to work from end to end, on one example, where it will live and with what it will really use (the service, the AI, the person's data). If the work joins an algorithm and an AI, both are in it. It is the first task, stands on no other, and leaves out whatever it can do without. "The base is laid" is no core: after it the person can do or judge something they could not before.
2. Write down the borders between the parts before anything is built: names, types, routes, tables, who owns which file. One page in the run's folder (`ap.py status` names it): `borders.md`. Builders get it, and nothing in it changes in silence.
3. Cut the work into tasks a person would recognise ("Кнопка на плитке", not "refactor hooks"), each one piece that can be built and checked apart, about an hour of one builder. The cut is for the work: it does not show in what the person gets.
4. `tasks`, one per line, the core on the first, each naming the wishes it covers; `after` for those that touch the same files. The rest run together, as many as the machine can build and test at once.
5. `prs`: which tasks go out together, as the project's rules split the work. A part that is ready ships without waiting for the others, unless the person wants one release.
