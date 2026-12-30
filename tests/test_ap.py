"""python tests/test_ap.py — a whole run in a throwaway repository, through the command line."""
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

    def test_the_app_tells_the_page(self):
        self.init()
        self.ap("say", "пишу")
        path = next(pathlib.Path(self.dir, ".autopilot").glob("*-a")) / "state.js"

        def hook(**kw):
            return self.ap("hook", text=json.dumps({"session_id": "one", "hook_event_name": "PostToolUse", **kw}))

        self.assertEqual(hook(), "")                          # just written
        s = self.state()
        s["updatedAt"] = "2020-01-01T10:00:00+00:00"
        path.write_text("window.STATE=" + json.dumps(s), "utf-8")
        self.assertEqual(hook(agent_id="sub"), "")            # a helper does not keep the page
        self.assertEqual(hook(session_id="two"), "")
        said = json.loads(hook())["hookSpecificOutput"]["additionalContext"]
        self.assertIn("since 10:00", said)
        self.assertIn("пишу", said)
        self.assertEqual(hook(), "")                          # not at every call
        self.assertEqual(self.state()["rev"], s["rev"])

        wrap = {"recap": "Часть 1.2 готова. Дальше вторая.", "ask": "Вливать?"}
        hook(tool_name="mcp__ccd_turn__wrap_up", tool_input=wrap)
        s = self.state()
        self.assertEqual((s["now"], s["waiting"]), ("Часть 1.2 готова.", None))
        hook(tool_name="mcp__ccd_turn__wrap_up", tool_input=dict(wrap, blocked=True))
        self.assertEqual(self.state()["waiting"]["note"], "Вливать?")
        hook(hook_event_name="UserPromptSubmit", prompt="<task-notification>\n<task-id>x</task-id>")
        self.assertTrue(self.state()["waiting"])
        hook(hook_event_name="UserPromptSubmit", prompt="да")
        self.assertEqual((self.state()["waiting"], len(self.state()["waits"])), (None, 1))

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


if __name__ == "__main__":
    unittest.main()
