#!/usr/bin/env python3
"""The books of one run: state, page, server. One call per event.

  ap.py init --slug S --title "…" [--size normal|big] [--depth quick|normal|deep]
  ap.py words                     stdin: one wish of the person per line, verbatim -> R1, R2 …
  ap.py word R3 [R4] open|done|need|later|no [--note "…"]
  ap.py stage study|choice|plan|build|check|ship [skip --note "why"]
  ap.py variants                  stdin: "name | gist | price" per line
  ap.py choose 2 [--note "their words"]
  ap.py idea "text" [--price "…"]      ap.py idea I1 [I2] yes|no|later
  ap.py tasks                     stdin: "01 | title | R1 R2 | after 02 03" per line
  ap.py task 01 [02] start|review|fix|done|fail [--note "…"]
  ap.py tests 34/0
  ap.py check review|accept|live start|ok|bad [--note "…"]
  ap.py ship pr=URL ci=run|green|red merge=wait|done deploy=run|done|bad
  ap.py say "what is going on now"
  ap.py ask "what we wait for"         ap.py answered
  ap.py need "what only the person can give"      ap.py left "what stays open"
  ap.py finish --result "…" [--as-is "their words"]
  ap.py status                    where the run stands; what to read after a break
  ap.py use RUN                   this session goes on with an unfinished run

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
import urllib.request

for _s in (sys.stdin, sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "page.html")
WIN = os.name == "nt"
SESSION = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
BEGIN, END = "/*STATE-BEGIN*/", "/*STATE-END*/"
STAGES = ["study", "choice", "plan", "build", "check", "ship"]
WORD = ("open", "done", "need", "later", "no")
TASK = {"start": "now", "review": "review", "fix": "fix", "done": "done", "fail": "failed"}
CHECK = {"start": "now", "ok": "ok", "bad": "bad"}
SHIP = {"ci": ("run", "green", "red"), "merge": ("wait", "done"), "deploy": ("run", "done", "bad")}
STOP_DELAY = 12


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
        return json.loads(f.read().split("=", 1)[1])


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
        try:
            out.append(read(os.path.basename(os.path.dirname(p))))
        except (ValueError, IndexError, OSError):
            print("! unreadable: " + p)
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

    def __enter__(self):
        os.makedirs(A, exist_ok=True)
        for _ in range(200):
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
            "checks": {}, "ship": {}, "need": [], "left": [], "log": [{"t": t, "k": "init"}]}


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
    if args == ["accept", "ok"]:
        for w in s["words"]:
            if w["status"] == "open":
                w["status"] = "done"
    log(s, "check", id=args[0], act=args[1], note=opt.get("note"))


def c_ship(s, args, opt):
    for a in args or [""]:
        k, _, v = a.partition("=")
        if k != "pr" and v not in SHIP.get(k, ()):
            die("ship pr=URL ci=run|green|red merge=wait|done deploy=run|done|bad")
        s["ship"][k] = v
        log(s, "ship", id=k, act=v)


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


def c_use(s, args, opt):
    s["session"] = SESSION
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
    print("checks: %s · ship: %s · waiting: %s" % (
        " ".join("%s=%s" % (k, v["status"]) for k, v in s["checks"].items()) or "—",
        " ".join("%s=%s" % kv for kv in s["ship"].items()) or "—", (s["waiting"] or {}).get("note", "—")))
    print("files: " + os.path.join(A, s["run"]))


COMMANDS = {k[2:]: v for k, v in globals().items() if k.startswith("c_") and k != "c_init"}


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
        if cmd not in ("init", "status"):
            s["updatedAt"] = now()
            s["beats"].append(s["updatedAt"])
            if cmd not in ("ask", "answered", "need", "left"):
                close_wait(s)                        # work went on, so the answer has come
        if cmd != "init":
            COMMANDS[cmd](s, args, opt)
        save(s)
    before, url = server()[0], serve(s["run"])
    if cmd in ("init", "use", "status") or server()[0] != before:
        print(url)
    if s["finishedAt"]:
        detached([sys.executable, os.path.abspath(__file__), "stop-server", s["run"]])


if __name__ == "__main__":
    main()
