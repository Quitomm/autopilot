"""python tests/test_ap.py — a whole run in a throwaway repository, through the command line."""
import datetime as dt
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

AP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "autopilot", "tools", "ap.py")


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = os.path.realpath(self.tmp.name)
        subprocess.run(["git", "init", "-q", self.dir], check=True)

    def tearDown(self):
        for name in ("server", "watch"):
            try:
                os.kill(int(pathlib.Path(self.dir, ".autopilot", name).read_text().split()[-1]), 15)
            except (OSError, IndexError):
                pass
        self.tmp.cleanup()

    def ap(self, *args, text="", ok=True, session="one", cwd=None):
        r = subprocess.run([sys.executable, AP, *args], input=text, capture_output=True, encoding="utf-8",
                           cwd=cwd or self.dir, env=dict(os.environ, CLAUDE_CODE_SESSION_ID=session))
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def state(self, slug="a"):
        root = os.path.join(self.dir, ".autopilot")
        run = next(d for d in os.listdir(root) if d.endswith("-" + slug))
        return json.loads(pathlib.Path(root, run, "state.js").read_text("utf-8").split("=", 1)[1])

    def init(self, slug="a", **kw):
        return self.ap("init", "--slug", slug, "--title", "Проба </script>", **kw)

    def test_whole_run(self):
        url = self.init().strip()
        self.assertIn("</script>", self.state()["title"])
        page = urllib.request.urlopen(url).read().decode()
        self.assertIn("Проба <\\/script>", page)
        self.ap("words", text="первое\nвторое\nтретье\n")
        self.ap("stage", "choice")
        self.ap("variants", text="А | коротко | 20 мин\nБ | иначе | час\n")
        self.ap("choose", "2")
        self.ap("idea", "ещё кнопка", "--price", "5 мин")
        self.assertIn("I1 is now R4", self.ap("idea", "I1", "yes"))
        self.ap("ask", "когда?")
        self.ap("answered")
        self.assertIn("in no task: R3 R4", self.ap("tasks", text="01 | раз | R1 |\n02 | два | R2 | after 01\n"))
        self.ap("stage", "build")
        self.ap("task", "01", "start")
        self.assertIn("not done", self.ap("finish", "--result", "готово", ok=False))
        self.ap("task", "01", "02", "done")
        self.ap("word", "R3", "later", "--note", "потом")
        self.ap("check", "accept", "ok")
        self.ap("finish", "--result", "готово")
        s = self.state()
        self.assertEqual([w["status"] for w in s["words"]], ["done", "done", "later", "done"])
        self.assertEqual(s["tasks"][1]["after"], ["01"])
        self.assertEqual((len(s["waits"]), s["waiting"]), (1, None))
        self.assertIn("finished", self.ap("say", "ещё", ok=False))

    def test_bad_calls_change_nothing(self):
        self.init()
        self.ap("words", text="одно\n")
        before = self.state()
        for bad in (["task", "09", "done"], ["choose", "1"], ["word", "R1", "no"], ["ship", "ci=blue"], ["stage", "x"],
                    ["tests", "many"], ["nope"]):
            self.assertIn("error", self.ap(*bad, ok=False))
        self.ap("tasks", text="01 | раз | R7 |\n", ok=False)
        self.assertEqual(self.state(), before)

    def test_calls_side_by_side_all_land(self):
        self.init()
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda i: self.ap("left", "дело %d" % i), range(8)))
        self.assertEqual(len(self.state()["left"]), 8)

    def test_sessions_keep_apart_and_can_hand_over(self):
        self.init("a")
        self.assertIn("no run", self.ap("say", "x", session="two", ok=False))
        self.init("b", session="two")
        self.ap("say", "моё", session="two")
        self.assertIsNone(self.state("a")["now"])
        self.ap("use", os.path.basename(next(d for d in os.listdir(os.path.join(self.dir, ".autopilot"))
                                             if d.endswith("-a"))), session="three")
        self.ap("say", "дальше", session="three")
        self.assertEqual(self.state("a")["now"], "дальше")

    def module(self):
        """The tool itself, on this throwaway repository, with its own place for the agents' transcripts."""
        spec = importlib.util.spec_from_file_location("ap", AP)
        ap = importlib.util.module_from_spec(spec)
        with mock.patch.multiple(sys, stdin=mock.Mock(), stdout=mock.Mock(), stderr=mock.Mock()):
            spec.loader.exec_module(ap)
        ap.A, ap.CONFIG = os.path.join(self.dir, ".autopilot"), self.dir
        ap.Lock.path = os.path.join(ap.A, ".lock")
        for _ in range(100):                                  # the one that watches apart makes room for the test
            try:
                os.kill(int(pathlib.Path(ap.A, "watch").read_text()), 15)
                os.remove(os.path.join(ap.A, "watch"))
                break
            except (OSError, ValueError):
                time.sleep(0.05)
        return ap

    def test_the_app_reminds_the_lead(self):
        self.init()
        self.ap("say", "пишу")
        path = next(pathlib.Path(self.dir, ".autopilot").glob("*-a")) / "state.js"

        def hook(**kw):
            return self.ap("hook", text=json.dumps({"session_id": "one", "hook_event_name": "PostToolUse", **kw}))

        def called(minutes):
            s = dict(self.state(), calledAt=(dt.datetime.now().astimezone() - dt.timedelta(minutes=minutes)).isoformat())
            path.write_text("window.STATE=" + json.dumps(s), "utf-8")
            return s

        self.assertEqual(hook(), "")                          # just written
        s = called(5)
        self.assertEqual(hook(), "")
        self.assertEqual(hook(tool_name="mcp__ccd_turn__wrap_up", agent_id="sub"), "")   # a helper does not keep the page
        self.assertEqual(hook(tool_name="mcp__ccd_turn__wrap_up", session_id="two"), "")
        said = json.loads(hook(tool_name="mcp__ccd_turn__wrap_up"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("was at %s" % s["calledAt"][11:16], said)
        self.assertEqual(hook(tool_name="mcp__ccd_turn__wrap_up"), "")   # not at every call
        self.assertEqual(self.state()["rev"], s["rev"])
        os.remove(path.parent / "reminded")
        called(25)
        self.assertIn("tasks: none", hook())

        called(5)
        self.assertNotIn("once more", self.ap("say", "дальше"))
        called(5)
        os.utime(path.parent / "hooked", (1, 1))              # the last call of this tool went by unseen
        self.assertIn("once more", self.ap("say", "дальше"))

    def test_the_page_reads_the_lead_itself(self):
        self.init("a", session="one")
        self.ap("words", text="раз\n")
        self.ap("tasks", text="01 | а | R1 |\n")
        ap = self.module()
        root = pathlib.Path(self.dir, "projects", "p")
        root.mkdir(parents=True)
        begin = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
        s, seen = ap.read(next(r["run"] for r in ap.runs())), {}
        s["startedAt"] = s["updatedAt"] = begin.astimezone().isoformat()
        s["beats"], s["log"], ids = [s["startedAt"]], [], iter(range(99))

        def lead(minute, kind, *parts, **kw):
            row = {"type": kind, "timestamp": (begin + dt.timedelta(minutes=minute)).isoformat().replace("+00:00", "Z"), **kw}
            if parts:
                row["message"] = {"id": "m%d" % next(ids), "content": list(parts)}
            with open(root / "one.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
            ap.listen(s, seen)

        use = lambda i, name, **kw: {"type": "tool_use", "id": i, "name": name, "input": kw}
        result = lambda i, text="": {"type": "tool_result", "tool_use_id": i, "content": text}
        turn, human = "mcp__ccd_turn__wrap_up", {"origin": {"kind": "human"}}
        lead(-5, "assistant", use("t0", turn, recap="Прошлая работа."))
        self.assertIsNone(s["now"])
        lead(1, "assistant", use("t1", turn, recap="Часть 1.2 готова. Дальше вторая.", ask="Вливать?"))
        self.assertEqual((s["now"], s["waiting"]), ("Часть 1.2 готова.", None))
        lead(2, "assistant", use("t2", turn, recap="Жду.", ask="Вливать?", blocked=True))
        self.assertEqual(s["waiting"]["note"], "Вливать?")
        lead(3, "user", origin={"kind": "task-notification"}, message={"content": "готово"})
        self.assertTrue(s["waiting"])
        lead(4, "user", message={"content": "да"}, **human)
        self.assertEqual((s["waiting"], len(s["waits"])), (None, 1))

        lead(5, "assistant", use("t3", "Bash", command="cd x && gh pr create --fill"))
        lead(6, "user", result("t3", "https://github.invalid/o/r/pull/7\n"))
        self.assertEqual([(p["id"], p["title"], p["pr"][-1]) for p in s["prs"]], [("P1", "Проба </script>", "7")])
        lead(7, "assistant", use("t4", "Bash", command="gh pr create --fill"))
        lead(8, "user", result("t4", [{"type": "text", "text": "https://github.invalid/o/r/pull/8"}]))
        self.assertEqual([p["title"] for p in s["prs"]], ["Проба </script>", "PR #8"])
        lead(9, "assistant", use("t5", "Bash", command="gh pr view https://github.invalid/o/r/pull/9"))
        self.assertEqual(s["held"][:16], (begin + dt.timedelta(minutes=9)).astimezone().isoformat()[:16])
        lead(60, "user", result("t5", "https://github.invalid/o/r/pull/9"))
        self.assertEqual((s["held"], len(s["prs"])), (None, 2))    # looking at one is not opening it

        s["log"].append({"t": ap.now(), "k": "say", "note": "сам"})
        ap.save(s)
        self.ap("prs", text="P1 | раз | 01\n")                # the unnamed one stays until it is named
        self.assertEqual([p["id"] for p in self.state()["prs"]], ["P1", "P2"])
        self.ap("prs", text="P1 | раз | 01\nP3 | два | 01\n")
        self.ap("ship", "P3", "pr=https://github.invalid/o/r/pull/8")
        self.assertEqual([(p["id"], p["title"]) for p in self.state()["prs"]], [("P1", "раз"), ("P3", "два")])
        s = ap.read(s["run"])
        s["now"] = "сам"
        ap.listen(s, {})                                      # the watcher begins anew: nothing comes twice
        self.assertEqual((s["now"], len(s["prs"]), s["waiting"], len(s["waits"])), ("сам", 2, None, 1))

    def test_parts_move_with_their_agents(self):
        self.init()
        self.ap("words", text="раз\nдва\n")
        self.ap("tasks", text="01 | а | R1 |\n02 | б | R2 |\n03 | в | R2 |\n")
        self.ap("say", "пишу")
        ap = self.module()
        root = pathlib.Path(self.dir, "projects", "p", "one", "subagents")
        root.mkdir(parents=True)
        seen, s = {}, ap.read(next(r["run"] for r in ap.runs()))

        def agent(name, title, *rows):
            (root / ("agent-%s.meta.json" % name)).write_text(json.dumps({"description": title}), "utf-8")
            with open(root / ("agent-%s.jsonl" % name), "a", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
            ap.follow(s, seen)
            return [k["status"] for k in s["tasks"]]

        ask, end = {"type": "user", "message": {}}, {"type": "assistant", "message": {"stop_reason": "end_turn"}}
        step = {"type": "assistant", "message": {"stop_reason": "tool_use"}}
        by = lambda kind: {"type": "user", "origin": {"kind": kind}, "message": {}}
        self.assertEqual(agent("r", "Study the code", ask, step), ["wait"] * 3)
        self.assertEqual(s["busy"], 1)
        self.assertEqual(agent("a", "01 02 build", ask, step), ["now", "now", "wait"])
        self.assertEqual((s["stages"]["build"]["status"], s["now"]), ("now", "пишу"))
        self.assertEqual(agent("a", "01 02 build", end), ["review", "review", "wait"])
        self.assertEqual(agent("a", "01 02 build", by("task-notification"), step), ["now", "now", "wait"])
        self.assertEqual(agent("a", "01 02 build", end), ["review", "review", "wait"])
        agent("c", "01 review: does it break", ask, step)
        self.assertEqual([k.get("checking", False) for k in s["tasks"]], [True, False, False])
        agent("c", "01 review: does it break", end)
        self.assertEqual([k.get("checking", False) for k in s["tasks"]], [False, False, False])
        self.assertEqual(agent("a", "01 02 build", by("coordinator"), step), ["fix", "fix", "wait"])
        self.assertEqual(s["tasks"][0]["fixes"], 1)
        s["tasks"][1]["status"] = "done"                      # the lead's word stands
        self.assertEqual(agent("a", "01 02 build", end), ["review", "done", "wait"])
        self.assertEqual(agent("d", "03 build: check the file", ask, step, end), ["review", "done", "review"])

        cut = {"type": "system", "subtype": "compact_boundary"}
        with open(root / "agent-r.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(cut, separators=(",", ":")) + "\n")
        agent("r", "Study the code", step)
        self.assertEqual(s["worn"], {})                       # once is no harm yet
        with open(root / "agent-r.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(cut, separators=(",", ":")) + "\n")
        agent("r", "Study the code", step)
        self.assertEqual(s["worn"], {"r": ["Study the code", 2]})
        ap.save(s)
        hook = lambda: self.ap("hook", text=json.dumps({"session_id": "one", "hook_event_name": "PostToolUse"}))
        self.assertIn("Study the code", hook())
        self.assertEqual(hook(), "")                          # once for each time
        agent("r", "Study the code", end)
        self.assertEqual(s["worn"], {})

    def test_a_run_from_before_keeps_its_release(self):
        self.init()
        self.ap("tasks", text="01 | а | — |\n", ok=False)
        self.ap("words", text="раз\nдва\n")
        self.ap("tasks", text="01 | а | R1 |\n02 | б | R2 |\n")
        path = next(pathlib.Path(self.dir, ".autopilot").glob("*-a")) / "state.js"
        s = self.state()
        s.update(size="big", ship={"pr": "old", "ci": "green", "merge": "done", "deploy": "run"})
        for new in ("prs", "agents", "busy"):
            s.pop(new)
        path.write_text("window.STATE=" + json.dumps(s), "utf-8")
        self.ap("ship", "deploy=done")
        self.assertEqual(self.state()["prs"][0]["deploy"], "done")
        self.ap("ship", "ci=green", "merge=wait", "pr=new")   # in any order
        p = self.state()["prs"][0]
        self.assertEqual((p["ci"], p["merge"], p.get("deploy")), ("green", "wait", None))
        self.ap("ship", "merge=done")
        self.assertEqual([w["status"] for w in self.state()["words"]], ["open", "open"])
        self.ap("prs", text="P1 | раз | 01\nP2 | два | 02\n")
        self.ap("task", "02", "done")
        self.ap("ship", "P1", "merge=done")
        self.assertEqual([w["status"] for w in self.state()["words"]], ["done", "open"])

    def test_pull_requests_and_what_github_says(self):
        self.init()
        self.ap("words", text="раз\nдва\n")
        self.ap("tasks", text="01 | а | R1 |\n02 | б | R2 |\n03 | в | R2 |\n")
        self.assertIn("in no pull request: 03", self.ap("prs", text="P1 | первый | 01\nP2 | второй | 02\n"))
        self.ap("prs", text="P3 | чужой | 09\n", ok=False)
        self.assertIn("P1|P2", self.ap("ship", "merge=wait", ok=False))
        self.ap("task", "01", "02", "start")
        self.ap("ship", "P2", "merge=wait", "pr=https://github.invalid/o/r/pull/2")
        ap = self.module()
        checks = [{"name": "test", "conclusion": "FAILURE"}, {"name": "lint", "conclusion": "SUCCESS"},
                  {"name": "slow", "conclusion": ""}, {"context": "old", "state": "SUCCESS"}]
        said = [mock.Mock(returncode=1), mock.Mock(returncode=0, stdout=json.dumps({"state": "OPEN", "statusCheckRollup": checks})),
                mock.Mock(returncode=0, stdout=json.dumps({"state": "MERGED", "mergedAt": "2026-01-01T10:00:00Z", "statusCheckRollup": checks[1:2]}))]
        seen, before = [], self.state()["updatedAt"]
        with mock.patch.object(ap.subprocess, "run", side_effect=said), \
                mock.patch.multiple(ap, GITHUB_S=0, QUIET_END=0), \
                mock.patch.object(ap.time, "sleep", lambda _: seen.append(self.state()["prs"][1])):
            ap.watch()                                       # ends by itself: nothing is open any more
        self.assertTrue(seen[0]["lost"])
        self.assertEqual((seen[1]["ci"], seen[1]["merge"], seen[1]["lost"]), ("red", "wait", False))
        self.assertEqual(seen[1]["checks"], {"ok": 2, "all": 4, "bad": ["test"]})
        s = self.state()
        self.assertEqual((s["prs"][1]["ci"], s["prs"][1]["merge"]), ("green", "done"))
        self.assertEqual(s["prs"][1]["mergeAt"], "2026-01-01T10:00:00Z")
        self.assertEqual([t["status"] for t in s["tasks"]], ["now", "done", "wait"])
        self.assertEqual([w["status"] for w in s["words"]], ["open", "open"])       # 03 still owes the second
        self.assertEqual(s["updatedAt"], before)             # GitHub's news is not the lead's
        self.assertFalse(os.path.exists(os.path.join(ap.A, "watch")))

    def test_one_pull_request_needs_no_split(self):
        self.init()
        self.ap("ship", "pr=local", "ci=green", "merge=done", "deploy=none")
        p = self.state()["prs"][0]
        self.assertEqual((p["id"], p["merge"], p["deploy"]), ("P1", "done", "none"))
        self.ap("ship", "pr=another")
        self.assertNotIn("merge", self.state()["prs"][0])

    def test_worktree_reports_to_the_main_checkout_and_git_sees_nothing(self):
        git = ["git", "-C", self.dir, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "x"], check=True)
        wt = os.path.join(self.dir, "wt")
        subprocess.run(git + ["worktree", "add", "-q", wt], check=True)
        self.init()
        self.ap("say", "из ветки", cwd=wt)
        self.assertEqual(self.state()["now"], "из ветки")
        status = subprocess.run(git + ["status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertNotIn(".autopilot", status)

    def chat(self, *said, session="one", minute=0, **kw):
        """The person's words in the chat of a session."""
        root = pathlib.Path(self.dir, "projects", "p")
        root.mkdir(parents=True, exist_ok=True)
        with open(root / (session + ".jsonl"), "a", encoding="utf-8") as f:
            for text in said:
                t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minute)
                row = {"type": "user", "timestamp": t.isoformat().replace("+00:00", "Z"), "message": {"content": text}}
                f.write(json.dumps(dict(row, **(kw or {"origin": {"kind": "human"}})), ensure_ascii=False) + "\n")

    def change(self, **kw):
        path = next(pathlib.Path(self.dir, ".autopilot").glob("*-a")) / "state.js"
        path.write_text("window.STATE=" + json.dumps(dict(self.state(), **kw)), "utf-8")

    def hook(self, tool, event="PreToolUse", **said):
        out = self.ap("hook", text=json.dumps({"session_id": "one", "hook_event_name": event, "tool_name": tool, "tool_input": said}))
        return out and next(v for k, v in json.loads(out)["hookSpecificOutput"].items() if k in ("permissionDecisionReason", "additionalContext"))

    def test_the_core_comes_first(self):
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=self.dir):
            self.chat("сделай коллизию, окклюзию и лоды", minute=-5)
            self.init("a", ok=True)
            self.change(size="big")
            self.ap("words", text="раз\nдва\n")
            self.assertIn("stands on no other", self.ap("tasks", text="01 | а | R1 | after 02\n02 | б | R2 |\n", ok=False))
            self.ap("tasks", text="01 | а | R1 |\n02 | б | R2 |\n")
            self.assertIn("how long", self.hook("Agent", description="01 build: core"))
            self.assertIn("how long", self.ap("task", "01", "start", ok=False))
            self.ap("first", "--hours", "0", ok=False)
            self.ap("first", "--hours", "2", "--money", "3 $")
            self.assertEqual(self.hook("Agent", description="01 build: core"), "")
            self.assertIn("nothing is built", self.ap("first", "shown", "--note", "хорошо", ok=False))
            self.ap("task", "01", "start")
            self.assertIn("02 waits", self.ap("task", "02", "start", ok=False))
            self.assertIn("02 waits", self.hook("Agent", description="02 build: next"))
            for free in ("02 review: plan", "Study the code"):
                self.assertEqual(self.hook("Agent", description=free), "")
            self.assertIn("2 h, 3 $", self.ap("status"))

            s = self.state()                                  # three hours at work, one of them waiting: right at the end
            ago = lambda h: (dt.datetime.now().astimezone() - dt.timedelta(hours=h)).replace(microsecond=0).isoformat()
            s["tasks"][0]["from"] = ago(3)
            self.change(tasks=s["tasks"], waits=[[ago(4), ago(1.9)]])
            self.assertEqual(self.hook("Agent", description="01 build: more"), "")
            self.change(waits=[[ago(2), ago(1.5)]])
            self.assertIn("are over", self.hook("Agent", description="01 build: more"))
            self.assertIn("are over", self.hook("Bash", event="PostToolUse"))
            self.assertEqual(self.hook("Bash", event="PostToolUse"), "")   # not at every call
            self.assertEqual(self.hook("Agent", description="01 accept: look"), "")
            self.ap("first", "--hours", "9", ok=False)
            self.assertIn("did not write", self.ap("first", "--hours", "9", "--note", "ещё час", ok=False))

            self.change(tasks=[dict(s["tasks"][0], **{"from": ago(0.01)}), s["tasks"][1]], waits=[])
            self.assertIn("did not write", self.ap("first", "shown", "--note", "сделай коллизию", ok=False))   # said before it
            self.chat("отлично", origin={"kind": "task-notification"})
            self.assertIn("did not write", self.ap("first", "shown", "--note", "отлично", ok=False))
            self.chat("Да, уже отлично. Дальше!")
            self.assertIn("did not write", self.ap("first", "shown", "--note", "лично", ok=False))
            self.ap("first", "shown", "--note", "уже отлично, дальше")
            self.assertEqual(self.hook("Agent", description="02 build: next"), "")
            self.ap("task", "02", "start")

    def test_no_showing_when_they_want_none(self):
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=self.dir):
            self.chat("делай всё без показов", minute=-5)
            self.init()
            self.change(size="big")
            self.ap("words", text="раз\n")
            self.ap("tasks", text="01 | а | R1 |\n02 | б | R1 |\n")
            self.ap("first", "skip", "--note", "без показов")
            self.ap("task", "02", "start")

    def test_a_third_round_of_fixes_is_the_persons(self):
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=self.dir):
            self.init()
            self.ap("words", text="раз\n")
            self.ap("tasks", text="01 | а | R1 |\n02 | б | R1 |\n")
            self.ap("task", "01", "start")
            self.chat("чини сколько надо")
            self.ap("task", "01", "fix")
            self.ap("task", "01", "fix", "--note", "ещё")
            for act in (["01", "fix"], ["02", "01", "fix"]):
                self.assertIn("another one is not yours", self.ap("task", *act, ok=False))
            self.assertEqual(self.state()["tasks"][1]["status"], "wait")
            s = self.state()
            s["tasks"][0]["fixedAt"] = (dt.datetime.now().astimezone() + dt.timedelta(minutes=1)).isoformat()
            self.change(tasks=s["tasks"])
            self.assertIn("did not write", self.ap("again", "01", "--note", "чини сколько надо", ok=False))
            self.chat("answered", minute=2, toolUseResult={"answers": {"Как дальше?": "Другой подход"}})
            self.assertIn("has rounds left", self.ap("again", "02", "--note", "другой подход", ok=False))
            self.ap("again", "01", "--note", "другой подход")
            self.ap("task", "01", "fix")
            self.assertIn("rounds of fixes: 3 of 4", self.ap("status"))

    def test_rounds_are_counted_from_the_agents(self):
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=self.dir):
            self.init()
            self.ap("words", text="раз\n")
            self.ap("tasks", text="01 | а | R1 |\n02 | б | R1 |\n")
            ap = self.module()
            root = pathlib.Path("\\\\?\\" * (os.name == "nt") + self.dir, "projects", "p" * 200, "one", "subagents")
            root.mkdir(parents=True)                          # over the 260 signs Windows opens without asking
            seen, s = {}, ap.read(next(r["run"] for r in ap.runs()))

            def agent(name, title, *rows):
                (root / ("agent-%s.meta.json" % name)).write_text(json.dumps({"description": title}), "utf-8")
                with open(root / ("agent-%s.jsonl" % name), "a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r) + "\n" for r in rows)
                ap.follow(s, seen)
                return s["tasks"][0]["status"], s["tasks"][0].get("fixes", 0)

            ask, end = {"type": "user", "message": {}}, {"type": "assistant", "message": {"stop_reason": "end_turn"}}
            step = {"type": "assistant", "message": {"stop_reason": "tool_use"}}
            back, news = ({"type": "user", "origin": {"kind": k}, "message": {}} for k in ("coordinator", "task-notification"))
            self.assertEqual(agent("a", "01 build", ask, step, end), ("review", 0))
            self.assertEqual(agent("a", "01 build", news, step, end), ("review", 0))   # its own test run ended
            self.assertEqual(agent("a", "01 build", back, step, end), ("review", 1))   # a whole round between two looks
            self.assertEqual(ap.follow(s, {}), None)          # the watcher begins anew: nothing comes twice
            self.assertEqual(s["tasks"][0]["fixes"], 1)
            ap.save(s)
            self.assertEqual(self.hook("SendMessage", to="a"), "")
            s = ap.read(s["run"])
            self.assertEqual(agent("b", "01 fix: a fresh hand", ask, step), ("fix", 2))
            self.assertEqual(agent("c", "01 fix: beside it", ask, step), ("fix", 2))   # the same round
            ap.save(s)
            self.assertEqual(self.hook("SendMessage", to="b"), "")                     # at work: a word to it is no round
            self.assertEqual(self.hook("SendMessage", to="nobody"), "")
            agent("b", "01 fix: a fresh hand", end)
            self.assertIn("2 rounds", self.hook("SendMessage", to="b"))
            self.assertIn("2 rounds", self.hook("Agent", description="01 fix: third"))
            self.assertEqual(self.hook("Agent", description="02 build: other"), "")

            hand = {"type": "assistant", "message": {"stop_reason": "tool_use", "content": [{"type": "tool_use", "name": "SubagentHandback"}]}}
            got = {"type": "user", "message": {"content": [{"type": "tool_result"}]}}
            s["tasks"][0].update(fixes=0, status="now")       # an agent that ends by handing over its report
            self.assertEqual(agent("e", "01 build", ask, step, got), ("now", 0))
            self.assertEqual(agent("e", "01 build", hand, got), ("review", 0))
            self.assertEqual(agent("e", "01 build", back, step, got), ("fix", 1))
            self.assertEqual(agent("e", "01 build", hand, got), ("review", 1))

            agent("d", "02 build", ask, step, end)            # the lead says it, then sends the agent: one round
            ap.save(s)
            self.ap("task", "02", "fix")
            s = ap.read(s["run"])
            agent("d", "02 build", back, step)
            self.assertEqual((s["tasks"][1]["status"], s["tasks"][1]["fixes"]), ("fix", 1))
            ap.save(s)
            self.ap("task", "02", "fix", "--note", "что")     # and the other way round
            self.assertEqual(self.state()["tasks"][1]["fixes"], 1)


if __name__ == "__main__":
    unittest.main()
