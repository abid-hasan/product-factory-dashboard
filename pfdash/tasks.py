"""Read and edit docs/product/TASKS.md in place, keeping everything the parser does not touch."""
from __future__ import annotations

import re
from pathlib import Path

from .config import file_lock, write_text

HEAD = re.compile(r"^###\s+(?P<id>[A-Za-z]*\d+[A-Za-z0-9.\-]*)\s*[—–\-:]+\s*(?P<title>.+?)\s*$")
FIELD = re.compile(r"^- (?P<key>[A-Za-z][A-Za-z /()+\-]*?):\s?(?P<val>.*)$")
SECTION = re.compile(r"^##\s+(?P<name>.+?)\s*$")


def tasks_path(root: Path) -> Path:
    return Path(root) / "docs/product/TASKS.md"


def lock(root: Path):
    return file_lock(Path(root) / "docs/product/.dashboard/tasks.lock")


def _blocks(lines: list[str]):
    """Yield (start, end, section) for every task block; end is exclusive."""
    section = ""
    i = 0
    n = len(lines)
    while i < n:
        m = SECTION.match(lines[i])
        if m and not lines[i].startswith("###"):
            section = m.group("name")
            i += 1
            continue
        if HEAD.match(lines[i]):
            j = i + 1
            while j < n and not lines[j].startswith("### ") and not (lines[j].startswith("## ")):
                j += 1
            # trailing separators and blank lines stay outside the block
            k = j
            while k > i + 1 and lines[k - 1].strip() in ("", "---"):
                k -= 1
            yield i, k, section
            i = j
            continue
        i += 1


def _fields(block: list[str]) -> dict:
    out: dict[str, str] = {}
    key = None
    for line in block[1:]:
        m = FIELD.match(line)
        if m:
            key = m.group("key").strip()
            out[key] = m.group("val").strip()
        elif key and (line.startswith("  ") or line.startswith("\t")):
            out[key] = (out[key] + "\n" + line.rstrip()).strip("\n")
        elif line.strip() == "":
            continue
        else:
            key = None
    return out


def _priority(section: str, fields: dict) -> str:
    for src in (section, fields.get("Feature", ""), fields.get("Priority", "")):
        m = re.search(r"\bP([0-2])\b", src or "")
        if m:
            return f"P{m.group(1)}"
    return ""


def parse(root: Path) -> list[dict]:
    p = tasks_path(root)
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()
    tasks = []
    for start, end, section in _blocks(lines):
        block = lines[start:end]
        h = HEAD.match(block[0])
        f = _fields(block)
        status = (f.get("Status", "todo").split()[0] if f.get("Status") else "todo").lower().strip(".,")
        acc = [re.sub(r"^\s*- \[[ xX]\]\s*", "", a).strip() for a in f.get("Acceptance", "").splitlines()
               if a.strip().startswith("- [")]
        tasks.append({
            "id": h.group("id"),
            "title": h.group("title"),
            "status": status,
            "size": (f.get("Size") or "").split()[0] if f.get("Size") else "",
            "component": f.get("Component", ""),
            "depends": [d.strip() for d in re.split(r"[,\s]+", f.get("Depends on", "")) if re.match(r"^[A-Za-z]*\d", d.strip())],
            "feature": f.get("Feature", ""),
            "priority": _priority(section, f),
            "section": section,
            "what": f.get("What", ""),
            "acceptance": acc,
            "qa_platform": f.get("QA platform", f.get("Platforms to QA", "")),
            "notes": f.get("Notes (filled by orchestrator)", f.get("Notes", "")),
            "fields": f,
            "raw": "\n".join(block),
        })
    return tasks


def get(root: Path, task_id: str) -> dict | None:
    return next((t for t in parse(root) if t["id"] == task_id), None)


def _rewrite(root: Path, fn) -> bool:
    p = tasks_path(root)
    with lock(root):
        if not p.exists():
            return False
        text = p.read_text(encoding="utf-8")
        lines = text.splitlines()
        new = fn(lines)
        if new is None:
            return False
        write_text(p, "\n".join(new) + ("\n" if text.endswith("\n") else ""))
        return True


def _find(lines: list[str], task_id: str):
    for start, end, section in _blocks(lines):
        h = HEAD.match(lines[start])
        if h and h.group("id") == task_id:
            return start, end, section
    return None


def set_field(root: Path, task_id: str, key: str, value: str) -> bool:
    """Set one `- Key: value` line of a task (single-line fields only)."""
    def fn(lines):
        loc = _find(lines, task_id)
        if not loc:
            return None
        start, end, _ = loc
        for i in range(start + 1, end):
            m = FIELD.match(lines[i])
            if m and m.group("key").strip() == key:
                # drop continuation lines of the old value
                j = i + 1
                while j < end and (lines[j].startswith("  ") or lines[j].startswith("\t")):
                    j += 1
                return lines[:i] + [f"- {key}: {value}"] + lines[j:]
        # not there yet: after Status, or at the end of the block
        at = next((i + 1 for i in range(start + 1, end) if lines[i].startswith("- Status:")), end)
        return lines[:at] + [f"- {key}: {value}"] + lines[at:]
    return _rewrite(root, fn)


def set_status(root: Path, task_id: str, status: str) -> bool:
    return set_field(root, task_id, "Status", status)


def add_note(root: Path, task_id: str, note: str) -> bool:
    t = get(root, task_id)
    if not t:
        return False
    key = "Notes (filled by orchestrator)" if "Notes (filled by orchestrator)" in t["fields"] or "Notes" not in t["fields"] else "Notes"
    old = t["fields"].get(key, "").strip()
    old = "" if old in ("", "rounds, commit, blocked reason") else old.replace("\n", " ")
    return set_field(root, task_id, key, (old + " " if old else "") + note)


def move(root: Path, task_id: str, before_id: str | None) -> bool:
    """Move a task block before another task (or to the end of the last block when before_id is None)."""
    def fn(lines):
        loc = _find(lines, task_id)
        if not loc:
            return None
        start, end, _ = loc
        block = lines[start:end] + [""]
        rest = lines[:start] + lines[end:]
        # collapse the blank line left behind
        if start < len(rest) and start > 0 and rest[start - 1].strip() == "" and rest[start].strip() == "":
            del rest[start]
        if before_id:
            tgt = _find(rest, before_id)
            if not tgt:
                return None
            at = tgt[0]
        else:
            blocks = list(_blocks(rest))
            if not blocks:
                return None
            at = blocks[-1][1]
            block = [""] + block[:-1]
        return rest[:at] + block + rest[at:]
    return _rewrite(root, fn)


def move_after(root: Path, task_id: str, after_id: str) -> bool:
    """Move a task block right after another task's block (inside that task's section)."""
    def fn(lines):
        loc = _find(lines, task_id)
        if not loc or task_id == after_id:
            return None
        start, end, _ = loc
        block = lines[start:end]
        rest = lines[:start] + lines[end:]
        tgt = _find(rest, after_id)
        if not tgt:
            return None
        at = tgt[1]
        return rest[:at] + [""] + block + rest[at:]
    return _rewrite(root, fn)


def promote(root: Path, task_id: str, to: str = "P0") -> bool:
    """Move a P1 task to the end of the P0 tasks (under the P0 heading) and mark its feature P0."""
    tasks = parse(root)
    t = next((x for x in tasks if x["id"] == task_id), None)
    if not t:
        return False
    feat = t["fields"].get("Feature")
    if feat:
        set_field(root, task_id, "Feature", re.sub(r"\bP[0-2]\b", to, feat) if re.search(r"\bP[0-2]\b", feat) else f"{feat} ({to})")
    target_tasks = [x for x in tasks if x["priority"] == to and x["id"] != task_id]
    if target_tasks:
        return move_after(root, task_id, target_tasks[-1]["id"])
    return True


def merge(root: Path, keep_id: str, drop_id: str) -> bool:
    """Fold one todo task into another: its What, acceptance, QA steps and files are appended."""
    def fn(lines):
        a = _find(lines, keep_id)
        b = _find(lines, drop_id)
        if not a or not b:
            return None
        blk_b = lines[b[0]:b[1]]
        fb = _fields(blk_b)
        title_b = HEAD.match(blk_b[0]).group("title")
        extra = [f"- Merged from {drop_id}: {title_b}"]
        if fb.get("What"):
            extra.append(f"  - What: {fb['What'].splitlines()[0]}")
        for key in ("Acceptance", "QA steps", "Files (hint)"):
            if fb.get(key):
                extra.append(f"  - {key} ({drop_id}):")
                extra += ["    " + ln.strip() for ln in fb[key].splitlines() if ln.strip()]
        # remove b first if it comes after a, so a's indexes stay valid
        if b[0] > a[0]:
            lines = lines[:b[0]] + lines[b[1]:]
            lines = lines[:a[1]] + extra + lines[a[1]:]
        else:
            lines = lines[:a[1]] + extra + lines[a[1]:]
            lines = lines[:b[0]] + lines[b[1]:]
        h = _find(lines, keep_id)
        hm = HEAD.match(lines[h[0]])
        lines[h[0]] = f"### {keep_id} — {hm.group('title')} + {title_b}"
        # anything that depended on the dropped task now depends on the kept one
        return [re.sub(rf"\b{re.escape(drop_id)}\b", keep_id, ln) if ln.startswith("- Depends on:") else ln for ln in lines]
    return _rewrite(root, fn)


def insert_after(root: Path, after_id: str | None, block_text: str) -> bool:
    """Insert new task blocks (markdown) after a task, or at the end."""
    def fn(lines):
        new = [""] + block_text.strip("\n").splitlines()
        if after_id:
            loc = _find(lines, after_id)
            if loc:
                return lines[:loc[1]] + new + lines[loc[1]:]
        blocks = list(_blocks(lines))
        at = blocks[-1][1] if blocks else len(lines)
        return lines[:at] + new + lines[at:]
    return _rewrite(root, fn)


def counts(tasks: list[dict]) -> dict:
    c = {"done": 0, "in-progress": 0, "todo": 0, "blocked": 0, "skipped": 0}
    for t in tasks:
        c[t["status"] if t["status"] in c else "todo"] += 1
    c["total"] = len(tasks)
    return c
