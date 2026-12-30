#!/usr/bin/env python3
"""Install and sync skills with optional runtime files from a Git remote. Python 3.9+."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

HOME = Path.home().resolve()
ROOT = HOME / ".local/share/dding-agnet-skills"
CURRENT = ROOT / "current"
TOOL = ROOT / "skills.py"
REMOTE = "https://github.com/DDINGJOO/DDing-Agnet-Skills.git"
CLAUDE = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude").expanduser().resolve()
TARGETS = {"codex": HOME / ".agents/skills", "claude": CLAUDE / "skills"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def catalog(base):
    """Keep the public format deliberately small and dependency-free."""
    entries = {}
    for path in sorted(base.rglob("*")):
        rel = path.relative_to(base)
        require(not path.is_symlink(), f"Unsupported link: {rel}")
        if path.is_dir():
            continue
        require(path.is_file() and len(rel.parts) >= 3, f"Invalid path: {rel}")
        category, name, *parts = rel.parts
        require(SLUG.fullmatch(category) and SLUG.fullmatch(name) and len(name) <= 64,
                f"Invalid skill name: {rel}")
        require(parts in (["SKILL.md"], ["agents", "openai.yaml"]) or
                (parts[0] == "references" and path.suffix == ".md"), f"Unexpected file: {rel}")
        folder = base / category / name
        require(entries.setdefault(name, folder) == folder, f"Duplicate name: {name}")
        text = path.read_text(encoding="utf-8")
        require(text.strip() and "\0" not in text and "[TODO" not in text, f"Incomplete: {rel}")
        if parts == ["SKILL.md"]:
            header = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (\S[^\n]*)\n---\n", text)
            require(header and header[1] == name and text[header.end():].strip(), f"Invalid header: {rel}")
            for link in re.findall(r"\]\((references/[^)]+)\)", text):
                target = folder / link
                require(target.is_file() and folder.resolve() in target.resolve().parents,
                        f"Missing reference: {link}")
    require(entries, "No skills found")
    for name, folder in entries.items():
        require((folder / "SKILL.md").is_file(), f"Missing SKILL.md: {name}")
    return entries


def runtime_files(base, entries):
    """Only map declared code and assets, never evaluate downloaded code here."""
    mapping = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    require(isinstance(mapping, dict) and mapping, "Invalid runtime manifest")
    for name, files in mapping.items():
        require(name in entries and isinstance(files, list) and files, f"Unknown runtime: {name}")
        seen = set()
        for rel in files:
            require(isinstance(rel, str) and re.fullmatch(r"[a-z0-9_-]+(?:/[a-z0-9_-]+)*[.](?:py|m?js|svg|css)", rel),
                    f"Invalid runtime path: {rel}")
            src, dest = base / name / rel, entries[name] / rel
            require(rel not in seen and not dest.exists(), f"Duplicate runtime path: {rel}")
            seen.add(rel)
            require(src.is_file() and src.resolve() == base.resolve() / name / rel and src.stat().st_size,
                    f"Missing or linked runtime file: {rel}")
            yield src, dest


def merge_runtime(base, entries):
    for src, dest in list(runtime_files(base, entries)):
        dest.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dest)


def git(*args, timeout=10):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run(["git", "--git-dir", str(ROOT / "cache.git"), *args], cwd=ROOT,
                          env=env, check=True, capture_output=True, timeout=timeout).stdout


def fetch(source, with_runtime):
    if not (ROOT / "cache.git/HEAD").exists():
        git("init", "--bare", "-q")
    git("fetch", "--depth=1", "--no-tags", "--quiet", source, "refs/heads/main")
    rev = git("rev-parse", "--verify", "FETCH_HEAD^{commit}").decode().strip()
    release = ROOT / ("runtime-releases" if with_runtime else "releases") / rev
    roots = ("skills/", "runtime/") if with_runtime else ("skills/",)
    if not release.exists():
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            tree = Path(tmp) / "tree"
            for entry in git("ls-tree", "-rz", rev, *roots).split(b"\0"):
                if not entry:
                    continue
                meta, path = entry.decode().split("\t", 1)
                mode, kind, oid = meta.split()
                require(mode == "100644" and kind == "blob" and path.startswith(roots)
                        and ".." not in Path(path).parts, f"Unsafe entry: {path}")
                dest = tree / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(git("cat-file", "blob", oid))
            entries = catalog(tree / "skills")
            if with_runtime:
                merge_runtime(tree / "runtime", entries)
            bundle = Path(tmp) / "bundle"
            bundle.mkdir()
            for name, folder in entries.items():
                folder.rename(bundle / name)
            release.parent.mkdir(exist_ok=True)
            bundle.rename(release)
    return release


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def managed(dest):
    return dest.is_symlink() and Path(os.readlink(dest)) == CURRENT / dest.name


def links(targets, names):
    add, remove = [], []
    for directory in sorted(set(map(Path, targets.values()))):
        for name in sorted(names):
            dest = directory / name
            if not managed(dest):
                require(not os.path.lexists(dest), f"Existing skill left untouched: {dest}")
                add.append(dest)
        if directory.exists():
            remove.extend(p for p in directory.iterdir() if managed(p) and p.name not in names)
    return add, remove


def release_names(release):
    names = {p.name for p in release.iterdir()}
    require(names and all(SLUG.fullmatch(n) and (release / n / "SKILL.md").is_file()
                          for n in names), f"Damaged release. Move {release} aside and run sync.")
    return names


def activate(targets, release):
    names = release_names(release)
    add, remove = links(targets, names)
    created = []
    try:
        for dest in add:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(CURRENT / dest.name)
            created.append(dest)
        if not CURRENT.is_symlink() or CURRENT.resolve() != release:
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                pending = Path(tmp) / "current"
                pending.symlink_to(release)
                os.replace(pending, CURRENT)
    except Exception:
        for dest in created:
            if managed(dest):
                dest.unlink()
        raise
    for dest in remove:
        if managed(dest):
            dest.unlink()
    return sorted(names)


def hook_paths(agents):
    if "codex" in agents:
        yield Path(os.environ.get("CODEX_HOME") or HOME / ".codex").expanduser().resolve() / "hooks.json"
    if "claude" in agents:
        yield CLAUDE / "settings.json"


def hook_entry():
    cmd = shlex.join([sys.executable, "-I", str(TOOL), "hook"])
    return {"matcher": "startup|resume", "hooks": [{"type": "command", "command": cmd, "timeout": 20}]}


def hook_changes(paths, enable, entry):
    for name in paths:
        path = Path(name)
        require(not path.is_symlink(), f"Refusing to replace settings link: {path}")
        original = path.read_bytes() if path.exists() else None
        data = json.loads(original) if original is not None else {}
        rules = data.get("hooks", {}).get("SessionStart", [])
        require(isinstance(rules, list), f"Invalid SessionStart: {path}")
        if (entry in rules) == enable:
            continue
        if enable:
            data.setdefault("hooks", {}).setdefault("SessionStart", []).append(entry)
        else:
            rules.remove(entry)
            if not rules:
                del data["hooks"]["SessionStart"]
            if not data["hooks"]:
                del data["hooks"]
        yield path, original, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def apply_settings(changes):
    for path, original, data in changes:
        current = path.read_bytes() if path.exists() else None
        require(not path.is_symlink() and current == original, f"Settings changed. Retry: {path}")
        write(path, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "install", "sync", "hook", "status", "uninstall"])
    parser.add_argument("--agent", choices=["both", *TARGETS], default="both")
    parser.add_argument("--source", default=REMOTE, help="trusted HTTPS Git URL or local repository for install")
    parser.add_argument("--docs-only", action="store_true", help="skip declared runtime assets")
    parser.add_argument("--manual", action="store_true", help="install without startup hooks")
    parser.add_argument("--dry-run", action="store_true", help="preview install from the local tree")
    args = parser.parse_args()
    agents = sorted(TARGETS) if args.agent == "both" else [args.agent]
    targets = {a: str(TARGETS[a].resolve()) for a in agents}
    if args.action == "check" or (args.action == "install" and args.dry_run):
        entries = catalog(Path(__file__).resolve().parents[1] / "skills")
        runtime = Path(__file__).resolve().parents[1] / "runtime"
        if not args.docs_only and runtime.is_dir():
            print("Runtime files:", len(list(runtime_files(runtime, entries))))
        print("Skills:", ", ".join(entries))
        if args.dry_run:
            print("Targets:", *[TARGETS[a] for a in agents])
            links(targets, entries)
            if not args.manual:
                for path, _, _ in hook_changes(hook_paths(agents), True, hook_entry()):
                    print("SessionStart:", path)
        return
    require(not args.dry_run, "--dry-run is for install only")
    config = ROOT / "config.json"
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if args.action == "hook" else 0))
        state = json.loads(config.read_text()) if config.exists() else {}
        if args.action == "install":
            source = args.source
            if not source.startswith("https://"):
                source = str(Path(source).resolve(strict=True))
            require("@" not in source.split("://")[-1].split("/")[0], "Use a public URL without credentials")
            hooks = [] if args.manual else list(map(str, hook_paths(agents)))
            entry = state.get("entry", hook_entry())
            desired = dict(targets=targets, hooks=hooks, source=source, entry=entry)
            previous = dict(state)
            previous.pop("runtime", None)
            enabled = not args.docs_only
            require(not previous or previous == desired, "Uninstall first to change targets")
            desired["runtime"] = enabled
            release = fetch(source, enabled)
            changes = list(hook_changes(hooks, True, entry))
            names = activate(targets, release)
            write(TOOL, Path(__file__).read_bytes())
            write(config, json.dumps(desired).encode())
            apply_settings(changes)
        else:
            require(state, "Run install first")
            targets = state["targets"]
            if args.action == "uninstall":
                apply_settings(list(hook_changes(state["hooks"], False, state["entry"])))
                for path in links(targets, set())[1]:
                    path.unlink()
                config.unlink()
                print("Removed managed links and hooks. Local cache retained.")
                return
            if args.action == "status":
                release = CURRENT.resolve(strict=True)
                names = sorted(release_names(release))
                require(links(targets, set(names)) == ([], []), "Links need repair. Run sync.")
                require(not list(hook_changes(state["hooks"], True, state["entry"])), "Hooks missing. Run install.")
            else:
                release = fetch(state["source"], state.get("runtime", False))
                names = activate(targets, release)
        if args.action != "hook":
            mode = "runtime" if release.parent.name == "runtime-releases" else "docs"
            print(release.name[:12], mode, *targets, *names)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError, KeyError) as error:
        if sys.argv[1:2] == ["hook"]:
            if not isinstance(error, BlockingIOError):
                print(f"Skill sync skipped: {error}", file=sys.stderr)
            sys.exit(0)
        sys.exit(str(error))
