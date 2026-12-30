# Plan (big work only)

1. Write down the borders between the parts before anything is built: names, types, routes, tables, who owns which file. One page in the run's folder (`ap.py status` names it): `borders.md`. Builders get it, and nothing in it changes in silence.
2. Cut the work into tasks a person would recognise ("Кнопка на плитке", not "refactor hooks"), each one piece that can be built and checked apart, about an hour of one builder. The cut is for the work: it does not show in what the person gets.
3. `tasks`, one per line, each naming the wishes it covers; `after` for those that touch the same files. The rest run together, as many as the machine can build and test at once.
4. `prs`: which tasks go out together, as the project's rules split the work. A part that is ready ships without waiting for the others, unless the person wants one release.
