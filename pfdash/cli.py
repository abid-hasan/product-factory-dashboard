"""product-factory-dashboard [folder] | status | stop | doctor"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, config, launcher, models_api, project, state, tasks

USAGE = """product-factory-dashboard — run and watch Product Factory and Idea Lab in Chrome

  product-factory-dashboard .          open the dashboard for this folder (new project or continue)
  product-factory-dashboard            open the list of all projects
  product-factory-dashboard status     where every project is, in the terminal
  product-factory-dashboard stop       stop the build in this folder after the current task
                       stop --now      stop it now (Continue later picks up from where it stopped)
                       stop --server   stop the dashboard server (builds keep running)
  product-factory-dashboard doctor     which tools, models and skills this computer has
"""

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def cmd_open(folder: str | None) -> None:
    port = launcher.ensure_server()
    url = f"http://127.0.0.1:{port}/"
    if folder is not None:
        root = Path(folder).expanduser().resolve()
        if not root.is_dir():
            sys.exit(f"No such folder: {root}")
        pid = config.register_project(root)
        kind = project.folder_kind(root)
        url += f"#/p/{pid}"
        if kind == "empty":
            url = url.replace(f"#/p/{pid}", f"#/new/{pid}")
            note = "empty folder: the new-project wizard opens"
        elif kind == "foreign":
            url = url.replace(f"#/p/{pid}", f"#/new/{pid}")
            note = "this folder already holds other files: the dashboard asks before starting here"
        else:
            st = state.read(root)
            note = f"project found, phase {st['phase']}"
        print(f"{root.name}: {note}")
    launcher.open_browser(url)
    print(f"Dashboard: {url}")
    print("Closing the tab or this terminal does not stop the work. Run the same command again to come back.")


def cmd_status() -> None:
    reg = config.load_registry()
    srv = launcher.running_server()
    print(f"Server: {'http://127.0.0.1:%d' % srv['port'] if srv else 'not running'}")
    if not reg["projects"]:
        print("No projects yet. Run `product-factory-dashboard .` in a product folder.")
        return
    for pid, e in reg["projects"].items():
        root = Path(e["path"])
        kind = project.folder_kind(root)
        if kind != "project":
            print(f"- {root.name:24} {kind}  {root}")
            continue
        c = project.card(pid, root)
        cnt = c["counts"]
        st = c["status"]
        prog = f"{cnt['done']}/{cnt['total']} tasks" if cnt["total"] else ""
        cur = f"now {c['current_task']} ({c['stage']})" if c.get("current_task") not in (None, "-") else ""
        print(f"- {c['name']:24} {c['phase']:16} {st['group']}:{st['code']:12} {prog:12} {cur}")
        print(f"  {root}")


def cmd_stop(now: bool, server: bool) -> None:
    if server:
        print("Server stopped." if launcher.stop_server() else "Server was not running.")
        return
    root = Path.cwd()
    if project.folder_kind(root) != "project":
        sys.exit("Run this inside a project folder (one with docs/product/).")
    alive = project.engine_info(root).get("alive")
    if not alive:
        print("Nothing is running in this folder.")
        return
    project.stop_engine(root, now=now)
    print("Stopped. Continue from the dashboard when you want." if now else
          "The build stops after the current task. Continue from the dashboard when you want.")


def cmd_doctor() -> None:
    print("Checking…")
    d = models_api.doctor()
    ok = lambda b: "ok " if b else "-- "
    print("\nTools")
    for c, v in d["clis"].items():
        print(f"  {ok(v['installed'])}{c:8} {v['version']}")
    print("\nSkills (shipped inside the dashboard)")
    for name, s in d["skills"].items():
        where = "bundled" if s.get("source") == "bundled" else (s["path"] or "not found")
        print(f"  {ok(bool(s['path']))}{name:16} {s['version']:8} {where}")
    print(f"\nModels: {len(d['models'])} available of {d['catalog_models']} in the catalog"
          + (f" (checked {d['models_checked']})" if d["models_checked"] else " (never checked: run the model check in the dashboard)"))
    for m in d["models"]:
        print(f"  {m}")
    print("\nThis computer")
    print(f"  {ok(bool(d.get('git')))}git: {d.get('git') or 'missing (needed for the build: commits)'}")
    print(f"  {ok(bool(d['gh_user']))}GitHub (gh): {d['gh_user'] or 'not signed in (optional: without it the repo stays on this computer)'}")
    print(f"  {ok(d['git_identity'])}git identity")
    print(f"  {ok(d['chrome'])}Chrome")
    print(f"  ok Python {d['python']}")
    if not any(v["installed"] for v in d["clis"].values()):
        print("\nInstall and sign in to at least one AI tool: claude, codex or agy.")
    print("\nAll good." if d["ok"] else "\nSomething is missing; see the lines marked --.")


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return
    if argv and argv[0] in ("-V", "--version"):
        print(__version__)
        return
    if argv and argv[0] == "status":
        cmd_status()
        return
    if argv and argv[0] == "stop":
        ap = argparse.ArgumentParser(prog="product-factory-dashboard stop")
        ap.add_argument("--now", action="store_true")
        ap.add_argument("--server", action="store_true")
        a = ap.parse_args(argv[1:])
        cmd_stop(a.now, a.server)
        return
    if argv and argv[0] == "doctor":
        cmd_doctor()
        return
    if len(argv) > 1:
        print(USAGE)
        sys.exit(2)
    cmd_open(argv[0] if argv else None)


if __name__ == "__main__":
    main()
