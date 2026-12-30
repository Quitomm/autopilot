# Autopilot, Quitom's edition

A fork of [autopilot](https://github.com/nick-vels/skills) by Nick Vels (MIT), remade for one person's way of working, with practices from [superpowers](https://github.com/obra/superpowers) and [Matt Pocock's skills](https://github.com/mattpocock/skills).

- `skills/autopilot/SKILL.md`: the lead's rules; it names the phase file to read when a stage begins.
- `phases/`, `prompts/`: one stage or one agent each.
- `tools/ap.py`: the state of a run and the local server of its page (`page.html`). Python 3, nothing to install. The page follows the agents' own transcripts, GitHub (`gh`) and the app's hooks, so most of it moves without a call.

Install: link `skills/autopilot` to `~/.claude/skills/autopilot`. Test: `python tests/test_ap.py`.

A rule goes in only after a run showed that it is missing.
