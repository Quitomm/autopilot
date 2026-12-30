#!/usr/bin/env python3
"""The books of one run: state, page, server. One call per event.

  ap.py init --slug S --title "…" [--size normal|big] [--depth quick|normal|deep]
  ap.py words                     stdin: one wish of the person per line, verbatim -> R1, R2 …
  ap.py word R3 [R4] open|done|need|later|no [--note "…"]
  ap.py stage study|choice|plan|build|check|ship [skip --note "why"]
  ap.py variants                  stdin: "name | gist | price" per line
  ap.py choose 2 [--note "their words"]
  ap.py idea "text" [--price "…"]      ap.py idea I1 [I2] yes|no|later
  ap.py tasks                     stdin: "01 | title | R1 R2 | after 02 03" per line; again: the new whole list, statuses stay
  ap.py task 01 [02] start|review|fix|done|fail [--note "…"]
  ap.py tests 34/0
  ap.py check review|accept|live start|ok|bad [--note "…"]
  ap.py prs                       stdin: "P1 | title | 01 02" per line: the work cut into pull requests
  ap.py ship [P1] pr=URL merge=wait|done deploy=run|done|bad|none [ci=run|green|red]
                                  with a GitHub URL the CI and the merge come from GitHub by themselves;
                                  deploy=none where a merge puts nothing out
  ap.py say "what is going on now"
  ap.py ask "what we wait for"         ap.py answered
  ap.py need "what only the person can give"      ap.py left "what stays open"
  ap.py finish --result "…" [--as-is "their words"]
  ap.py status                    where the run stands; what to read after a break
  ap.py use RUN                   this session goes on with an unfinished run

By themselves: a task moves with the agent whose description begins with its number ("02 build: …", "02 review: …",
"02 accept: …"); CI and merges come from GitHub, and a merge closes the tasks and wishes of its pull request; `say`
comes from update_plan and wrap_up; `answered` from the person's message; a pull request you open gets its strip, still
without a name and tasks. A call of yours always stands over these.

A run belongs to the session that opened it, so two sessions in one repository keep apart.
Everything lives in .autopilot/ of the main checkout, which git does not see.
"""
import datetime as dt
import glob
import json
import os
import re
import socket
import subprocess
import sys
import time

for _s in (sys.stdin, sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8")

CALL = json.load(sys.stdin) if sys.argv[1:] == ["hook"] else {}
if CALL.get("agent_id"):                             # a helper's call: nothing to do, and quickly
    sys.exit()

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "page.html")
WIN = os.name == "nt"
SESSION = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
BEGIN, END = "/*STATE-BEGIN*/", "/*STATE-END*/"
STAGES = ["study", "choice", "plan", "build", "check", "ship"]
WORD = ("open", "done", "need", "later", "no")
TASK = {"start": "now", "review": "review", "fix": "fix", "done": "done", "fail": "failed"}
CHECK = {"start": "now", "ok": "ok", "bad": "bad"}
SHIP = {"ci": ("run", "green", "red"), "merge": ("wait", "done"), "deploy": ("run", "done", "bad", "none")}
PASSED = ("SUCCESS", "SKIPPED", "NEUTRAL")
WATCH_S, GITHUB_S, QUIET_END, FORGOTTEN = 15, 45, 12 * 3600, 24 * 3600
CONFIG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
CHECKER = r"review|accept|check|critique|ревью|провер|приём"
STOP_DELAY = 12
QUIET_MIN, TURN_MIN = 20, 3
NAMING, HELD_S = 120, 900
COMPACTED, WORN = b'"subtype":"compact_boundary"', 2


def now():
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def die(msg):
    sys.exit("error: " + msg)


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip() if r.returncode == 0 else ""


def home():
    """.autopilot of the main checkout: every worktree reports to one page."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return os.path.join(os.getcwd(), ".autopilot"), None
    root = os.path.dirname(common) if os.path.basename(common) == ".git" else common
    return os.path.join(root, ".autopilot"), os.path.join(common, "info", "exclude")


A, EXCLUDE = home()


# ── state ───────────────────────────────────────────────────────────────────

def read(run):
    with open(os.path.join(A, run, "state.js"), encoding="utf-8") as f:
        s = dict({"prs": [], "agents": {}, "busy": 0, "worn": {}}, **json.loads(f.read().split("=", 1)[1]))
    if s["ship"] and not s["prs"]:                   # written before the page knew several pull requests
        s["prs"] = [dict(whole(s), **s["ship"])]
    return s


def whole(s):
    """The one pull request of a work nobody split. A big one may go on in others: its tasks are not all here."""
    return {"id": "P1", "title": s["title"], "tasks": [] if s["size"] == "big" else [t["id"] for t in s["tasks"]]}


def since(t):
    return time.time() - dt.datetime.fromisoformat(t).timestamp()


def replace(path, text):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    for _ in range(20):
        try:
            return os.replace(path + ".tmp", path)
        except PermissionError:                      # Windows: the server is reading it
            time.sleep(0.05)
    os.replace(path + ".tmp", path)


def save(s):
    s["rev"] += 1
    body = json.dumps(s, ensure_ascii=False, indent=1)
    replace(os.path.join(A, s["run"], "state.js"), "window.STATE=" + body)
    page = open(TEMPLATE, encoding="utf-8").read()
    i, j = page.index(BEGIN) + len(BEGIN), page.index(END)
    # The page carries its own copy of the state, so it opens by double click after the run.
    replace(os.path.join(A, s["run"], "index.html"),
            page[:i] + "window.STATE=" + body.replace("</", "<\\/") + ";" + page[j:])


def runs():
    out = []
    for p in glob.glob(os.path.join(A, "*", "state.js")):
        for last in (False, False, True):            # Windows: another call may be replacing it right now
            try:
                out.append(read(os.path.basename(os.path.dirname(p))))
                break
            except (ValueError, IndexError, KeyError, OSError):
                if last:
                    print("! unreadable: " + p, file=sys.stderr)
                time.sleep(0.03)
    return sorted(out, key=lambda s: s["updatedAt"], reverse=True)


def current():
    every = runs()
    mine = [s for s in every if s["session"] == SESSION]
    going = [s for s in mine if not s["finishedAt"]]
    if going or mine:
        return (going or mine)[0]
    open_ = [s for s in every if not s["finishedAt"]]
    die("this session has no run. " + ("Unfinished ones, take one with `use RUN`: "
        + ", ".join("%s (%s)" % (s["run"], s["title"]) for s in open_) if open_ else "Start with `init`."))


class Lock:
    """Calls sent in one message run side by side; the state is read, changed and written whole."""
    path = os.path.join(A, ".lock")

    def __init__(self, tries=200):
        self.tries = tries

    def __enter__(self):
        os.makedirs(A, exist_ok=True)
        for _ in range(self.tries):
            try:
                return os.mkdir(self.path)
            except (FileExistsError, PermissionError):
                try:
                    if time.time() - os.path.getmtime(self.path) > 30:
                        os.rmdir(self.path)          # left by a killed call
                except OSError:
                    pass
                time.sleep(0.05)
        die("%s is held by another call" % self.path)

    def __exit__(self, *_):
        os.rmdir(self.path)


def log(s, kind, **kw):
    s["log"].append(dict({"t": s["updatedAt"], "k": kind}, **{k: v for k, v in kw.items() if v}))


# ── server ──────────────────────────────────────────────────────────────────

def answers(port, run):
    import urllib.request                            # slow to load, and the hook never needs it
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/%s/state.js" % (port, run), timeout=2) as r:
            return r.status == 200
    except (OSError, ValueError):
        return False


def server():
    try:
        return [int(x) for x in open(os.path.join(A, "server"), encoding="utf-8").read().split()]
    except (OSError, ValueError):
        return [0, 0]


def free_port(prefer):
    for p in (prefer, 0):
        with socket.socket() as sock:
            if not WIN:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", p))
                return sock.getsockname()[1]
            except OSError:
                continue


def detached(args):
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if WIN \
        else {"start_new_session": True}
    null = subprocess.DEVNULL
    return subprocess.Popen(args, stdin=null, stdout=null, stderr=null, **kw)


def serve(run):
    port, _ = server()
    if not (port and answers(port, run)):
        port = free_port(port)                       # the same port: an open tab comes back by itself
        srv = detached([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", A])
        for _ in range(20):
            if answers(port, run):
                break
            time.sleep(0.25)
        else:
            srv.terminate()
            return "no server, open the file: " + os.path.join(A, run, "index.html")
        replace(os.path.join(A, "server"), "%d %d" % (port, srv.pid))
    return "http://localhost:%d/%s/" % (port, run)


def stop_server(run):
    """Runs apart, later: an open page must fetch the last state first."""
    time.sleep(STOP_DELAY)
    port, pid = server()
    if pid and answers(port, run) and all(s["finishedAt"] for s in runs()):
        os.kill(pid, 15)
        os.remove(os.path.join(A, "server"))


# ── commands ────────────────────────────────────────────────────────────────

def lines():
    rows = [r.strip() for r in sys.stdin.read().splitlines() if r.strip()]
    return rows or die("nothing on stdin")


def pick(items, ids, what):
    known = {x["id"]: x for x in items}
    for i in ids:
        if i not in known:
            die("no %s %s; there are: %s" % (what, i, " ".join(known) or "none"))
    return [known[i] for i in ids] or die("which %s?" % what)


def split_ids(args, allowed, usage):
    if len(args) < 2 or args[-1] not in allowed:
        die(usage)
    return args[:-1], args[-1]


def close_wait(s):
    if s["waiting"]:
        s["waits"].append([s["waiting"]["since"], s["updatedAt"]])
        s["waiting"] = None
        log(s, "answered")


def c_init(args, opt):
    if not opt.get("slug") or not opt.get("title"):
        die("init needs --slug and --title")
    size, depth = opt.get("size", "normal"), opt.get("depth", "normal")
    if size not in ("normal", "big") or depth not in ("quick", "normal", "deep"):
        die("--size normal|big, --depth quick|normal|deep")
    t = now()
    run = "%s-%s" % (t[:10], re.sub(r"[^a-z0-9]+", "-", opt["slug"].lower()).strip("-"))
    if os.path.exists(os.path.join(A, run)):
        die("%s exists; go on with `use %s` or take another slug" % (run, run))
    os.makedirs(os.path.join(A, run))
    if EXCLUDE:
        os.makedirs(os.path.dirname(EXCLUDE), exist_ok=True)
        with open(EXCLUDE, "a+", encoding="utf-8") as f:
            f.seek(0)
            if ".autopilot/" not in f.read().split():
                f.write("\n.autopilot/\n")
    return {"run": run, "title": opt["title"], "session": SESSION, "size": size, "depth": depth, "rev": 0,
            "startedAt": t, "updatedAt": t, "finishedAt": None, "result": None, "asIs": None,
            "stages": {x: {"status": "wait"} for x in STAGES}, "now": None, "waiting": None, "waits": [],
            "beats": [t], "words": [], "variants": [], "chosen": None, "ideas": [], "tasks": [], "tests": None,
            "checks": {}, "ship": {}, "prs": [], "agents": {}, "busy": 0, "worn": {}, "need": [], "left": [], "log": [{"t": t, "k": "init"}]}


def c_words(s, args, opt):
    n = len(s["words"])
    s["words"] += [{"id": "R%d" % (n + i), "text": x, "status": "open"} for i, x in enumerate(lines(), 1)]
    log(s, "words", n=len(s["words"]) - n)


def c_word(s, args, opt):
    ids, st = split_ids(args, WORD, "word R1 [R2] " + "|".join(WORD))
    if st in ("no", "later", "need") and not opt.get("note"):
        die("%s needs --note: their words, or what is missing" % st)
    for w in pick(s["words"], ids, "word"):
        w.update(status=st, note=opt.get("note"))


def enter(s, sid):
    t = s["updatedAt"]
    for x in STAGES:
        st = s["stages"][x]
        if st["status"] == "now" and x != sid:
            st.update(status="done", to=t)
    st = s["stages"][sid]
    if st["status"] != "now":
        st.update(status="now", **{"from": st.get("from", t)})
        st.pop("to", None)
        said = [e["t"] for e in s["log"] if e["k"] == "say"]
        if not said or since(said[-1]) > 60:         # what was said just now is of this stage
            s["now"] = None
        log(s, "stage", id=sid)


def c_stage(s, args, opt):
    if not args or args[0] not in STAGES or args[1:] not in ([], ["skip"]):
        die("stage %s [skip]" % "|".join(STAGES))
    if args[1:]:
        s["stages"][args[0]].update(status="skip", note=opt.get("note"))
    else:
        enter(s, args[0])


def c_variants(s, args, opt):
    s["variants"] = [dict(zip(("name", "gist", "price"), [c.strip() for c in x.split("|")])) for x in lines()]
    s["chosen"] = None
    log(s, "variants", n=len(s["variants"]))


def c_choose(s, args, opt):
    if len(args) != 1 or not args[0].isdigit() or not 1 <= int(args[0]) <= len(s["variants"]):
        die("choose 1..%d" % len(s["variants"]))
    s["chosen"] = {"n": int(args[0]), "note": opt.get("note")}
    log(s, "choose", name=s["variants"][int(args[0]) - 1]["name"])


def c_idea(s, args, opt):
    if len(args) == 1:
        s["ideas"].append({"id": "I%d" % (len(s["ideas"]) + 1), "text": args[0], "price": opt.get("price"),
                           "status": "open"})
        return
    ids, st = split_ids(args, ("yes", "no", "later"), 'idea "text" | idea I1 [I2] yes|no|later')
    for i in pick(s["ideas"], ids, "idea"):
        i["status"] = st
        if st == "yes":                              # from here on it is a wish like any other
            s["words"].append({"id": "R%d" % (len(s["words"]) + 1), "text": i["text"], "status": "open",
                               "idea": i["id"]})
            print("%s is now %s" % (i["id"], s["words"][-1]["id"]))


def c_tasks(s, args, opt):
    old = {t["id"]: t for t in s["tasks"]}
    fresh = []
    for x in lines():
        c = [p.strip() for p in x.split("|")] + ["", ""]
        if len(c) < 4 or not re.fullmatch(r"\w+", c[0]):
            die('a task is "01 | title | R1 R2 | after 02": ' + x)
        fresh.append(dict(old.get(c[0], {"status": "wait"}), id=c[0], title=c[1],
                          words=re.findall(r"R\d+", c[2]), after=re.findall(r"\w*\d\w*", c[3])))
    pick(s["words"], [w for t in fresh for w in t["words"]] or ["—"], "word")
    pick(fresh, [a for t in fresh for a in t["after"]] or [fresh[0]["id"]], "task")
    s["tasks"] = fresh
    lost = [w["id"] for w in s["words"] if w["status"] == "open" and not any(w["id"] in t["words"] for t in fresh)]
    if lost:
        print("! in no task: " + " ".join(lost))
    log(s, "tasks", n=len(fresh))


def c_task(s, args, opt):
    ids, act = split_ids(args, TASK, "task 01 [02] " + "|".join(TASK))
    t = s["updatedAt"]
    for k in pick(s["tasks"], ids, "task"):
        k["status"] = TASK[act]
        k.setdefault("from", t)
        k.pop("to", None)
        k["note"] = opt.get("note")
        if act in ("done", "fail"):
            k["to"] = t
        if act == "fix":
            k["fixes"] = k.get("fixes", 0) + 1
    log(s, "task", ids=ids, act=act, note=opt.get("note"))


def c_tests(s, args, opt):
    m = re.fullmatch(r"(\d+)/(\d+)", args[0] if args else "")
    if not m:
        die("tests PASSED/FAILED")
    s["tests"] = {"passed": int(m[1]), "failed": int(m[2])}


def c_check(s, args, opt):
    if len(args) != 2 or args[0] not in ("review", "accept", "live") or args[1] not in CHECK:
        die("check review|accept|live start|ok|bad")
    s["checks"][args[0]] = {"status": CHECK[args[1]], "note": opt.get("note"), "at": s["updatedAt"]}
    if args == ["accept", "ok"] and len(s["prs"]) < 2:   # of several, each closes its own at the merge
        for w in s["words"]:
            if w["status"] == "open":
                w["status"] = "done"
    log(s, "check", id=args[0], act=args[1], note=opt.get("note"))


def c_prs(s, args, opt):
    old, fresh = {p["id"]: p for p in s["prs"]}, []
    for x in lines():
        c = [p.strip() for p in x.split("|")]
        if len(c) != 3 or not re.fullmatch(r"\w+", c[0]) or not c[2]:
            die('a pull request is "P1 | title | 01 02": ' + x)
        fresh.append(dict(old.pop(c[0], {}), id=c[0], title=c[1], tasks=c[2].split(), auto=False))
    pick(s["tasks"], [i for p in fresh for i in p["tasks"]], "task")
    s["prs"] = fresh = fresh + [p for p in old.values() if p.get("auto")]
    lost = [t["id"] for t in s["tasks"] if not any(t["id"] in p["tasks"] for p in fresh)]
    if lost:
        print("! in no pull request: " + " ".join(lost))


def shipped(s, p, k, v, t):
    """One change of a pull request, told by the lead or by GitHub."""
    p[k] = v
    if v == "done":
        p[k + "At"] = t
    if (k, v) == ("merge", "done"):
        for task in s["tasks"]:
            if task["id"] in p["tasks"] and task["status"] != "done":
                task.update(status="done", to=t, note=None)
                task.setdefault("from", t)
        out = {i for x in s["prs"] if x.get("merge") == "done" for i in x["tasks"]}
        for w in s["words"]:                         # each part is accepted before it is merged
            its = {task["id"] for task in s["tasks"] if w["id"] in task["words"]}
            if w["status"] == "open" and its & set(p["tasks"]) and its <= out:
                w["status"] = "done"
    s["log"].append({"t": t, "k": "ship", "id": k, "act": v, "pr": p["id"]})


def c_ship(s, args, opt):
    s["prs"] = s["prs"] or [whole(s)]
    if s["size"] == "big" and not any(p["tasks"] for p in s["prs"]):
        print("! several pull requests? name them with `prs`: P1 | title | 01 02")
    if args and "=" not in args[0]:
        p = pick(s["prs"], [args.pop(0)], "pull request")[0]
    elif len(s["prs"]) == 1:
        p = s["prs"][0]
    else:
        die("which one: ship %s …" % "|".join(p["id"] for p in s["prs"]))
    for a in sorted(args, key=lambda x: not x.startswith("pr=")) or [""]:
        k, _, v = a.partition("=")
        if k != "pr" and v not in SHIP.get(k, ()):
            die("ship [P1] pr=URL merge=wait|done deploy=run|done|bad|none [ci=run|green|red]")
        if k == "pr" and p.get("pr", v) != v:        # another one in its place starts afresh
            for old in ("ci", "checks", "merge", "mergeAt", "deploy", "deployAt", "lost"):
                p.pop(old, None)
        twin = [x for x in s["prs"] if k == "pr" and x is not p and x.get("auto") and x.get("pr") == v]
        for x in twin:                               # the page had found it by itself
            p.update({a: b for a, b in x.items() if a not in ("id", "title", "tasks", "auto")})
            s["prs"].remove(x)
        shipped(s, p, k, v, s["updatedAt"])


def c_say(s, args, opt):
    s["now"] = args[0] if args else die("say what?")
    log(s, "say", note=s["now"])


def c_ask(s, args, opt):
    close_wait(s)
    s["waiting"] = {"since": s["updatedAt"], "note": args[0] if args else die("ask what?")}
    log(s, "ask", note=args[0])


def c_answered(s, args, opt):
    close_wait(s)


def c_need(s, args, opt):
    s["need"] += [x for x in args if x not in s["need"]]


def c_left(s, args, opt):
    s["left"] += [x for x in args if x not in s["left"]]


def c_finish(s, args, opt):
    if not opt.get("result"):
        die("finish needs --result: what the person can do now")
    undone = [w["id"] for w in s["words"] if w["status"] == "open"] \
        + ["task " + t["id"] for t in s["tasks"] if t["status"] != "done"]
    if undone and not opt.get("as-is"):
        die("not done: %s. Finish it, or give the person's words for landing as it is: --as-is \"…\""
            % ", ".join(undone))
    for st in s["stages"].values():
        if st["status"] == "now":
            st.update(status="done", to=s["updatedAt"])
        elif st["status"] == "wait":
            st["status"] = "skip"
    s.update(finishedAt=s["updatedAt"], result=opt["result"], asIs=opt.get("as-is"), now=None)
    log(s, "finish")


def on_github(s):
    return [p for p in s["prs"] if re.match(r"https://[^/]+/[^/]+/[^/]+/pull/\d+", p.get("pr", ""))
            and p.get("merge") != "done" and since(s["updatedAt"]) < FORGOTTEN]


def look(url):
    """What GitHub says of one pull request, in this file's words."""
    r = subprocess.run(["gh", "pr", "view", url, "--json", "state,mergedAt,statusCheckRollup"], capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        return {"lost": True}, None
    d = json.loads(r.stdout)
    got = [(c.get("name") or c.get("context"), c.get("conclusion") or c.get("state") or "") for c in d["statusCheckRollup"]]
    bad = [n for n, v in got if v and v not in PASSED + ("PENDING", "EXPECTED")]
    ok = sum(v in PASSED for _, v in got)
    return {"lost": False, "checks": {"ok": ok, "all": len(got), "bad": bad},
            "ci": "red" if bad else None if not got else "green" if ok == len(got) else "run",
            "merge": {"MERGED": "done", "CLOSED": "closed"}.get(d["state"])}, d.get("mergedAt")


def told(path):
    """How an agent's own transcript ends: ("run" or "end", who set it going last)."""
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - 300000))
        rows = f.read().decode("utf-8", "replace").splitlines()
    end = None
    for row in reversed(rows):
        try:
            d = json.loads(row)
        except ValueError:                           # the cut first line, or the last one half written
            continue
        if d.get("type") not in ("user", "assistant"):
            continue
        if end is None:
            end = "end" if d["type"] == "assistant" and d["message"].get("stop_reason") not in (None, "tool_use") else "run"
        if d["type"] == "user" and d.get("origin"):
            return end, d["origin"].get("kind")
    return end or "run", None


def follow(s, seen):
    """The parts move with their agents: "02 build" at work, "02 build" ended, "02 review" at work."""
    t, start = now(), dt.datetime.fromisoformat(s["startedAt"]).timestamp()
    known, checked, busy, worn = s["agents"], set(), 0, {}
    for meta in glob.glob(os.path.join(CONFIG, "projects", "*", s["session"] or "-", "subagents", "agent-*.meta.json")):
        path = meta[:-len(".meta.json")] + ".jsonl"
        try:
            size, at = os.path.getsize(path), os.path.getmtime(path)
            if at < start:
                continue
            was, *_, cut = seen.get(path, (0, 0))
            if was != size:
                with open(path, "rb") as f:          # up to hundreds of megabytes: only what is new
                    f.seek(was)
                    cut += sum(row.count(COMPACTED) for row in f)
                with open(meta, encoding="utf-8") as f:
                    seen[path] = size, json.load(f).get("description") or "", told(path), cut
        except (OSError, ValueError):
            continue
        _, title, (state, by), cut = seen[path]
        alive = state == "run" and time.time() - at < 1200
        busy += alive
        if alive and cut >= WORN:
            worn[os.path.basename(path)[6:-6]] = [title, cut]
        ids, role = [], ""
        for word in re.findall(r"\w+", title):
            if word not in [k["id"] for k in s["tasks"]]:
                role = word
                break
            ids.append(word)
        if not ids:
            continue
        check, name = re.match(CHECKER, role, re.I), os.path.basename(path)[6:-6]
        if check and alive:
            checked.update(ids)
        if known.get(name) == state:
            continue
        for step in (["run"] if name not in known and state == "end" else []) + [state]:
            for k in s["tasks"]:
                was = k["status"]
                if k["id"] not in ids or was == "done":
                    continue
                to = ("review" if step == "run" and was == "now" else was) if check else \
                    ("review" if was in ("now", "fix") else was) if step == "end" else \
                    ("fix" if by == "coordinator" or k.get("fixes") else "now") if was == "review" else \
                    "now" if was in ("wait", "failed") else was
                if to == was:
                    continue
                k.update(status=to, note=None)
                k.setdefault("from", t)
                k.pop("to", None)
                k["fixes"] = k.get("fixes", 0) + (to == "fix" and by == "coordinator")
                s["log"].append({"t": t, "k": "task", "ids": [k["id"]], "act": "start" if to == "now" else to})
        known[name] = state
    for k in s["tasks"]:
        if k.get("checking", False) != (k["id"] in checked):
            k["checking"] = k["id"] in checked
    s["busy"], s["worn"] = busy, worn
    if s["stages"]["build"]["status"] == "wait" and any(k["status"] in ("now", "review", "fix") for k in s["tasks"]):
        kept = {k: s[k] for k in ("updatedAt", "now")}
        s["updatedAt"] = t
        enter(s, "build")
        s.update(kept)                               # what the lead said last still stands
    if busy and since(s["beats"][-1]) > 240:
        s["beats"].append(t)                         # agents at work are work: the clock goes on


def listen(s, seen):
    """What the lead tells the person and does in the chat, from its own transcript: its words, its question, the
    person's answer, a pull request it opened, a step that does not end."""
    floor = s.get("joinedAt", s["startedAt"])
    for path in glob.glob(os.path.join(CONFIG, "projects", "*", (s["session"] or "-") + ".jsonl")):
        got = seen.setdefault((path, s["run"]), {"at": 0, "msg": None, "open": {}, "creates": set(), "made": []})
        with open(path, "rb") as f:                  # up to hundreds of megabytes: only what is new
            f.seek(got["at"])
            for row in f:
                if not row.endswith(b"\n"):          # half written
                    break
                got["at"] += len(row)
                if not re.search(rb'"type":"(user|assistant|queued_command)"', row) or row.startswith(b'{"type":"api-request'):
                    continue
                try:
                    d = json.loads(row)
                    t = dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).astimezone().replace(microsecond=0).isoformat()
                except (ValueError, KeyError):
                    continue
                if t >= floor and not d.get("isSidechain"):
                    heard(s, got, d, t)
        for t, url in got["made"]:
            if since(t) < NAMING or url in [p.get("pr") for p in s["prs"]]:
                continue
            if s["size"] != "big" and (not s["prs"] or len(s["prs"]) == 1 and not s["prs"][0].get("pr")):
                s["prs"] = s["prs"] or [whole(s)]
                p = s["prs"][0]
            else:
                n = max([int(x["id"][1:]) for x in s["prs"] if re.fullmatch(r"P\d+", x["id"])], default=0) + 1
                p = {"id": "P%d" % n, "title": "PR #" + url.split("/")[-1], "tasks": [], "auto": True}
                s["prs"].append(p)
            shipped(s, p, "pr", url, t)
        held = min(got["open"].values(), default=None)
        s["held"] = held if held and since(held) > HELD_S else None


def heard(s, got, d, t):
    """One row of the lead's transcript."""
    last = lambda *kinds: max([e["t"] for e in s["log"] if e["k"] in kinds], default="")
    at = d.get("attachment") or {}
    if (d.get("origin") or at.get("origin") or {}).get("kind") == "human" and s["waiting"] and t > s["waiting"]["since"]:
        s["waits"].append([s["waiting"]["since"], t])
        s["waiting"] = None
        s["log"].append({"t": t, "k": "answered"})
    message = d.get("message") or {}
    parts = message.get("content") if isinstance(message.get("content"), list) else []
    if d["type"] == "assistant" and message.get("id") != got["msg"]:
        got.update(msg=message.get("id"), open={})   # it went on, so nothing before holds it
    for x in parts:
        if x.get("type") == "tool_result":
            got["open"].pop(x["tool_use_id"], None)
            if x["tool_use_id"] in got["creates"]:
                got["made"] += [(t, url) for url in re.findall(r"https://[\w.-]+/[\w.-]+/[\w.-]+/pull/\d+", json.dumps(x.get("content")))[-1:]]
        if x.get("type") != "tool_use":
            continue
        got["open"][x["id"]] = t
        said = x["input"]
        if re.search(r"\bgh pr create\b", str(said.get("command", ""))):
            got["creates"].add(x["id"])
        text = (said.get("recap") or said.get("intro")) if x["name"].startswith("mcp__ccd_turn__") else None
        if text and t > last("say"):
            s["now"] = re.split(r"(?<=[.!?])\s", text.strip())[0]
            s["log"].append({"t": t, "k": "say", "note": s["now"]})
            s["updatedAt"] = max(s["updatedAt"], t)
            if t > s["beats"][-1]:
                s["beats"].append(t)
        if text and said.get("blocked") and said.get("ask") and t > last("ask", "answered"):
            s["waiting"] = {"since": t, "note": said["ask"]}
            s["log"].append({"t": t, "k": "ask", "note": said["ask"]})


def watch():
    """Runs apart: brings what the agents and GitHub do to the pages, so nobody has to report it."""
    beat, me, seen, asked = os.path.join(A, "watch"), str(os.getpid()), {}, 0
    with Lock():
        if watched():
            return                                   # calls sent together start several: the first one stays
        replace(beat, me)
    while True:
        try:
            with open(beat, encoding="utf-8") as f:
                if f.read() != me:
                    return
            os.utime(beat)
        except OSError:
            return
        going = [s for s in runs() if not s["finishedAt"]]
        if not any(on_github(s) or s["busy"] or since(s["updatedAt"]) < QUIET_END for s in going):
            return os.remove(beat)
        news = {}
        if time.time() - asked >= GITHUB_S:
            asked = time.time()
            for url in {p["pr"] for s in going for p in on_github(s)}:
                try:
                    news[url] = look(url)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    news[url] = {"lost": True}, None
        for run in [s["run"] for s in going]:
            with Lock():
                try:
                    s = read(run)
                except (OSError, ValueError):        # its folder was removed meanwhile
                    continue
                if s["finishedAt"]:
                    continue
                before, t = json.dumps(s), now()
                follow(s, seen)
                if s["run"] == next(x["run"] for x in going if x["session"] == s["session"]):
                    listen(s, seen)          # the run its session is at
                for p in on_github(s):
                    got, merged = news.get(p["pr"], ({}, None))
                    for k, v in got.items():
                        if k == "merge" and not v:
                            if p.get(k) == "closed":
                                p.pop(k)             # opened again
                            continue
                        if p.get(k) == v:
                            continue
                        if k in ("ci", "merge") and v:
                            shipped(s, p, k, v, merged if k == "merge" and merged else t)
                        else:
                            p[k] = v
                if json.dumps(s) != before:
                    save(s)
        time.sleep(WATCH_S)


def watched():
    try:
        return time.time() - os.path.getmtime(os.path.join(A, "watch")) < 120
    except OSError:
        return False


def keep_watch():
    if not watched():
        detached([sys.executable, os.path.abspath(__file__), "watch"])


def c_use(s, args, opt):
    s["session"], s["joinedAt"] = SESSION, s["updatedAt"]
    s["finishedAt"] = None


def c_status(s, args, opt):
    at = [x for x in STAGES if s["stages"][x]["status"] == "now"]
    print("%s · %s · %s, %s · stage: %s" % (s["run"], s["title"], s["size"], s["depth"], " ".join(at) or "—"))
    if s["chosen"]:
        print("chosen: " + s["variants"][s["chosen"]["n"] - 1]["name"])
    for kind in ("words", "ideas", "tasks"):
        for x in s[kind]:
            print("  %s %s · %s%s" % (x["id"], x["status"], x.get("text") or x["title"],
                                      " · " + x["note"] if x.get("note") else ""))
    for p in s["prs"]:
        print("  %s %s · %s · %s" % (p["id"], " ".join("%s=%s" % (k, p[k]) for k in ("ci", "merge", "deploy", "pr")
                                                     if p.get(k)) or "not open", p["title"], " ".join(p["tasks"])))
    print("checks: %s · waiting: %s" % (
        " ".join("%s=%s" % (k, v["status"]) for k, v in s["checks"].items()) or "—",
        (s["waiting"] or {}).get("note", "—")))
    print("files: " + os.path.join(A, s["run"]))


COMMANDS = {k[2:]: v for k, v in globals().items() if k.startswith("c_") and k != "c_init"}


def hook():
    """Told by the app of a tool call of the lead. Speaks to the lead: a page it has left alone for long, sooner at the
    end or the start of a turn, and an agent that has forgotten its beginning, each time it does."""
    call = CALL
    mine = [s for s in runs() if s["session"] == call["session_id"] and not s["finishedAt"]]
    if not mine:
        return
    keep_watch()
    s = mine[0]
    mark = lambda name: os.path.join(A, s["run"], name)
    open(mark("hooked"), "w").close()

    def tell(text):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": call["hook_event_name"], "additionalContext": text}}))

    if s["worn"]:
        heard = json.loads(open(mark("worn")).read()) if os.path.exists(mark("worn")) else {}
        fresh = ["\"%s\" (%s), %d times" % (title, name, n) for name, (title, n) in s["worn"].items() if n > heard.get(name, 0)]
        if fresh:
            replace(mark("worn"), json.dumps({**heard, **{name: n for name, (_, n) in s["worn"].items()}}))
            return tell("Agents whose context has been summarized: %s. They no longer know their beginning. Give them nothing "
                        "more: let each commit what works and write down what is open, and a fresh agent take the rest." % ", ".join(fresh))
    turn = call.get("tool_name", "").startswith("mcp__ccd_turn__")
    last = s.get("calledAt", s["updatedAt"])
    told_ago = time.time() - os.path.getmtime(mark("reminded")) if os.path.exists(mark("reminded")) else 1e9
    if s["waiting"] or since(last) < 60 * (TURN_MIN if turn else QUIET_MIN) or told_ago < 60 * QUIET_MIN:
        return
    open(mark("reminded"), "w").close()
    stage = " ".join(x for x in STAGES if s["stages"][x]["status"] == "now") or "none"
    tasks = ", ".join("%s %s" % (t["id"], t["status"]) for t in s["tasks"]) or "none"
    prs = ", ".join("%s %s" % (p["id"], " ".join(filter(None, [
        "without a name" if p.get("auto") else "", "merged" if p.get("merge") == "done" else p.get("ci") or "not open",
        "deploy=" + p.get("deploy", "unknown") if p.get("merge") == "done" else ""]))) for p in s["prs"]) or "none"
    tell("Your last word to the autopilot page was at %s. It shows stage: %s; tasks: %s; pull requests: %s. Put right what is "
         "not true, chained onto your next command: work that is in no task yet (`tasks`), a pull request without a name "
         "(`prs`), what has ended (`task`, `ship`)." % (last[11:16], stage, tasks, prs))


def main():
    args, opt, argv = [], {}, sys.argv[1:]
    while argv:
        a = argv.pop(0)
        if a.startswith("--") and a[2:] in ("slug", "title", "size", "depth", "note", "price", "result", "as-is"):
            opt[a[2:]] = argv.pop(0) if argv else die(a + " needs a value")
        else:
            args.append(a)
    cmd = args.pop(0) if args else "help"
    if cmd in ("help", "--help", "-h"):
        return print(__doc__.strip())
    if cmd == "stop-server":
        return stop_server(args[0])
    if cmd == "hook":
        return hook()
    if cmd == "watch":
        return watch()
    if cmd != "init" and cmd not in COMMANDS:
        die("no command %s; see `ap.py help`" % cmd)
    with Lock():
        if cmd == "init":
            s = c_init(args, opt)
        elif cmd == "use":
            s = read(args[0]) if args and os.path.exists(os.path.join(A, args[0], "state.js")) else die("use RUN")
        else:
            s = current()
        if s["finishedAt"] and cmd not in ("status", "use", "init"):
            die("%s is finished; `use %s` opens it again, `init` starts another" % (s["run"], s["run"]))
        before, mark = s.get("calledAt"), os.path.join(A, s["run"], "hooked")
        if cmd not in ("init", "use") and before and since(before) > 120 \
                and not (os.path.exists(mark) and time.time() - os.path.getmtime(mark) <= since(before) + 1):
            print("! the app does not remind this session of the page: invoke the autopilot skill once more, the work goes on")
        s["calledAt"] = now()
        if cmd not in ("init", "status"):
            s["updatedAt"] = now()
            s["beats"].append(s["updatedAt"])
            if cmd not in ("ask", "answered", "need", "left"):
                close_wait(s)                        # work went on, so the answer has come
        if cmd != "init":
            COMMANDS[cmd](s, args, opt)
        save(s)
    if not s["finishedAt"]:
        keep_watch()
    before, url = server()[0], serve(s["run"])
    if cmd in ("init", "use", "status") or server()[0] != before:
        print(url)
    if s["finishedAt"]:
        detached([sys.executable, os.path.abspath(__file__), "stop-server", s["run"]])


if __name__ == "__main__":
    main()
