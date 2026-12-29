"""python tests/test_ap.py — a whole run in a throwaway repository, through the command line."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor

AP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "autopilot", "tools", "ap.py")


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = os.path.realpath(self.tmp.name)
        subprocess.run(["git", "init", "-q", self.dir], check=True)

    def tearDown(self):
        try:
            os.kill(int(pathlib.Path(self.dir, ".autopilot", "server").read_text().split()[1]), 15)
        except OSError:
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
