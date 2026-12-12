#!/usr/bin/env python3
"""Ship a branch to the running extension, without undoing anyone else's work. Standard library only.

The running folder (the main worktree) is branch `isaac-studio` (BASE): it always holds what Isaac runs. Work happens on
branches in git worktrees under .claude/worktrees/. See CLAUDE.md for the whole routine.

    tools/ship.py stage [--install] [--replace SHA]   from your worktree: stage your branch's changes
    tools/ship.py sync                                record an install on isaac-studio (moves it to the branch)
    tools/ship.py adopt -m "message"                  commit changes in the running folder no branch explains
    tools/ship.py status                              what is staged, installed and dirty

stage refuses unless your branch is committed and contains isaac-studio (rebase first). The update carries the
sha256 of each file as it is on isaac-studio; Isaac's server refuses it if the running copy differs (someone
installed since) or if another update is already waiting.
"""
import argparse
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

URL = os.environ.get("MICRODUCK_URL", "http://localhost:8765")


def git(*args, cwd=None, binary=False, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
    if check and r.returncode:
        sys.exit(f"git {' '.join(args)} failed:\n{r.stderr.decode().strip()}")
    return r.stdout if binary else r.stdout.decode().strip()


BASE = "isaac-studio"   # the branch the running folder holds; `main` is the carols-only repo now


def main_dir():
    """The main worktree (the running folder): the first entry of `git worktree list`."""
    first = git("worktree", "list", "--porcelain").splitlines()[0]
    return first.split(" ", 1)[1]


def server_module(root):
    spec = importlib.util.spec_from_file_location("ship_server", os.path.join(root, "microduck", "choir", "server.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def runtime(name, roots):
    return any(name == r or (r.endswith("/") and name.startswith(r)) for r in roots)


def blob(ref, path, cwd):
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=cwd, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def sha(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def http(method, path, data=None, headers=None, timeout=30):
    req = urllib.request.Request(URL + path, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"error": e.reason}


def dirty(root):
    """Paths in the running folder that differ from BASE (tracked changes and new files)."""
    out = git("status", "--porcelain", "-z", "--untracked-files=all", cwd=root, binary=True).decode()
    paths, items = [], out.split("\0")
    i = 0
    while i < len(items):
        entry = items[i]
        if len(entry) > 3:
            paths.append(entry[3:])
            if entry[0] in "RC":                    # a rename's old path follows; skip it
                i += 1
        i += 1
    return paths


def sync(root, quiet=False):
    """If the running folder holds an installed branch that BASE does not have yet, move BASE to it.
    Returns True when BASE matches the running folder afterwards."""
    changed = dirty(root)
    if not changed:
        return True
    for b in git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=root).splitlines():
        if b == BASE or subprocess.run(["git", "merge-base", "--is-ancestor", BASE, b], cwd=root).returncode:
            continue
        files = git("diff", "--name-only", BASE, b, cwd=root).splitlines()
        if not files or not set(changed) <= set(files):
            continue
        def same(f):
            fp = os.path.join(root, f)
            return os.path.isfile(fp) and open(fp, "rb").read() == blob(b, f, root)
        if all(same(f) for f in changed):
            git("update-ref", f"refs/heads/{BASE}", b, cwd=root)       # the base is checked out here: move it ...
            git("reset", "-q", cwd=root)                               # ... and its index; the files already match
            rest = dirty(root)                                         # the branch's files that were not installed
            if rest:
                git("checkout", "--", *rest, cwd=root)
            print(f"{BASE} moved to {b} ({git('rev-parse', '--short', 'HEAD', cwd=root)}): it was installed")
            return not dirty(root)
    if not quiet:
        print("The running folder has changes that no branch explains (installed by hand or the old way?):")
        for f in changed:
            print("   ", f)
        print(f"Look at them (git -C {root} diff), then record them: tools/ship.py adopt -m \"what they are\"")
    return False


def cmd_stage(a):
    here = os.getcwd()
    root = main_dir()
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if os.path.realpath(git("rev-parse", "--show-toplevel")) == os.path.realpath(root) or branch in (BASE, "HEAD"):
        sys.exit("Run this from your own worktree on its own branch, not the running folder (see CLAUDE.md).")
    if git("status", "--porcelain"):
        sys.exit("Commit your work first: stage ships what is committed on your branch.")
    if not sync(root):
        sys.exit(f"Stopped: {BASE} does not match what is running.")
    if subprocess.run(["git", "merge-base", "--is-ancestor", BASE, "HEAD"], cwd=here).returncode:
        sys.exit(f"Your branch does not contain the latest {BASE}. Run: git rebase {BASE}  (then check it still works)")
    srv = server_module(root)
    status = git("diff", "--name-status", BASE, "HEAD").splitlines()
    gone = [s.split("\t", 1)[1] for s in status if s.startswith("D")]
    if gone:
        sys.exit(f"The installer cannot delete files: {', '.join(gone)}. Leave them in place (empty them if needed).")
    files = [s.split("\t")[-1] for s in status]
    ship = [f for f in files if runtime(f, srv.UPDATE_ROOTS)]
    other = [f for f in files if f not in ship]
    if not files:
        sys.exit(f"Nothing to ship: your branch is the same as {BASE}.")
    if not ship:                                  # only notes, tools or the storyboard: nothing for Isaac to load
        git("merge", "--ff-only", branch, cwd=root)
        print(f"Nothing for Isaac in {', '.join(other)}: merged into {BASE} directly.")
        return
    base = {f: sha(blob(BASE, f, here)) for f in ship}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tf:
        for f in ship:
            data = blob("HEAD", f, here)
            info = tarfile.TarInfo(f)
            info.size, info.mtime, info.mode = len(data), int(time.time()), 0o664
            tf.addfile(info, io.BytesIO(data))
    path = "/api/update" + (f"?replace={a.replace}" if a.replace else "")
    code, res = http("POST", path, buf.getvalue(), {"X-Update-Base": json.dumps(base),
                                                    "X-Update-From": f"{branch} {git('rev-parse', '--short', 'HEAD')}",
                                                    "Content-Type": "application/x-xz"})
    if code != 200:
        print(json.dumps(res, indent=1))
        sys.exit(f"Not staged ({code}).")
    print(f"Staged {res['sha']}: {', '.join(ship)}")
    if other:
        print(f"  (also on the branch, not for Isaac: {', '.join(other)}; {BASE} gets them when this is installed)")
    if not a.install:
        print("Press Install in the Scene panel (or ask the user), then run: tools/ship.py sync")
        return
    code, res2 = http("POST", f"/api/install?sha={res['sha']}")
    if code != 202:
        print(json.dumps(res2, indent=1))
        sys.exit(f"Install not queued ({code}).")
    print("Install queued; waiting for Isaac ...")
    for _ in range(120):
        time.sleep(1)
        try:
            code, st = http("GET", "/api/status", timeout=3)
        except (urllib.error.URLError, OSError):
            continue                               # the server restarts while the extension reloads
        if code == 200 and st.get("update") != res["sha"] and (st.get("install") or "").startswith(res["sha"]):
            print("Isaac:", st["install"])
            break
    else:
        sys.exit("Isaac has not installed it after 2 minutes: is it running? Check the Scene panel.")
    if not sync(root):
        sys.exit(f"Installed, but {BASE} does not match the running folder: see above.")


def cmd_sync(a):
    root = main_dir()
    if sync(root):
        print(f"{BASE} matches the running folder.")
    else:
        sys.exit(1)


def cmd_adopt(a):
    root = main_dir()
    if not dirty(root):
        print(f"Nothing to adopt: the running folder matches {BASE}.")
        return
    git("add", "-A", cwd=root)
    git("commit", "-q", "-m", a.message, cwd=root)
    print(f"Committed on {BASE}: {git('log', '--oneline', '-1', cwd=root)}")


def cmd_status(a):
    root = main_dir()
    print(f"{BASE}:", git("log", "--oneline", "-1", cwd=root))
    d = dirty(root)
    print("running folder:", f"matches {BASE}" if not d else f"{len(d)} files differ from {BASE}: {', '.join(d)}")
    try:
        code, st = http("GET", "/api/status", timeout=3)
        print("staged update:", st.get("update") or "none", "| last install:", st.get("install") or "-")
    except (urllib.error.URLError, OSError) as e:
        print("Isaac's server is not answering:", e)
    print(git("worktree", "list", cwd=root))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage", help="stage your branch's changes for Isaac")
    s.add_argument("--install", action="store_true", help="also install it (only when the user asked for that)")
    s.add_argument("--replace", metavar="SHA", help="replace the waiting update with this sha (only if it is yours)")
    sub.add_parser("sync", help=f"move {BASE} to the branch that was installed")
    ad = sub.add_parser("adopt", help="commit unexplained changes in the running folder")
    ad.add_argument("-m", "--message", required=True)
    sub.add_parser("status")
    a = p.parse_args()
    {"stage": cmd_stage, "sync": cmd_sync, "adopt": cmd_adopt, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
