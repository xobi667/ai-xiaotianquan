"""Pinned optional tools. Set up on demand, outside both user projects and this skill."""
from __future__ import annotations

import json
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager

from sources import canonical, item, now

REGISTRY = json.loads((Path(__file__).resolve().parents[1] / "references/upstreams.json").read_text("utf-8"))
TOOLS = [name for name, spec in REGISTRY.items() if spec["mode"] != "method"]
SEARCH_TOOLS = [name for name in TOOLS if name not in {"web-access", "playwright"}]


def location(name):
    base = os.environ.get("FIND_PROJECTS_CACHE") or Path.home() / ".cache" / "find-projects"
    return Path(base).expanduser().resolve() / name / REGISTRY[name]["revision"]


def env_python(root):
    return root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def node_entry(root, spec):
    package = root / "node_modules" / spec["package"]
    meta = json.loads((package / "package.json").read_text("utf-8"))
    if meta["version"] != spec["version"]:
        raise ValueError("installed npm version differs from the pinned version")
    binary = meta["bin"] if isinstance(meta["bin"], str) else meta["bin"][spec["bin"]]
    return package / binary


def command(name):
    root, spec = location(name), REGISTRY[name]
    if name == "playwright":
        worker = str(Path(__file__).with_name("creator_browser.py"))
        if (root / "ready").is_file() and env_python(root).is_file():
            return [str(env_python(root)), worker]
        return [sys.executable, worker] if importlib.util.find_spec("playwright") else []
    if (root / "ready").is_file():
        src = root / "src"
        if spec["mode"] == "npm":
            node = shutil.which("node")
            if node:
                path = node_entry(root, spec)
                return [node, str(path)] if path.is_file() else []
        if name == "agent-reach":
            path = env_python(root).parent / ("agent-reach.exe" if os.name == "nt" else "agent-reach")
            return [str(path)] if path.is_file() else []
        if name == "web-access":
            path = src / "scripts/check-deps.mjs"
            return [shutil.which("node"), str(path)] if shutil.which("node") and path.is_file() else []
        paths = {"tool-scout": ".claude/skills/tool-scout/scripts/tool_scout.py",
                 "union-search": "union_search_cli.py", "last30days": "skills/last30days/scripts/last30days.py",
                 "last30days-cn": "skills/last30days/scripts/last30days.py"}
        if name in paths:
            python = env_python(root) if spec["mode"] == "requirements" else Path(sys.executable)
            path = src / paths[name]
            return [str(python), str(path)] if python.is_file() and path.is_file() else []
    # Native binaries on PATH can reuse a person's existing platform setup.
    if name in {"opencli", "agent-reach"}:
        binary = shutil.which(name)
        if binary and Path(binary).suffix.lower() not in {".bat", ".cmd", ".ps1"}:
            return [binary]
        # npm's Windows shim invokes a JS file. Pass the user's query to node directly.
        if name == "opencli" and binary and shutil.which("node"):
            try:
                path = node_entry(Path(binary).parent, spec)
                if path.is_file():
                    return [shutil.which("node"), str(path)]
            except (OSError, KeyError, ValueError):
                pass
    return []


def doctor():
    rows = {}
    for name, spec in REGISTRY.items():
        try:
            executable = command(name) if name in TOOLS else []
            state = "entry_found" if executable else "not_configured"
            if spec["mode"] == "method":
                state = "integrated_method"
        except (OSError, KeyError, ValueError):
            state = "needs_repair"
        rows[name] = {"status": state, "requires": spec["needs"],
                      "guide": f"https://github.com/{spec['repo']}/blob/{spec['revision']}/{spec['entry']}"}
    return rows


@contextmanager
def setup_lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".setup.lock").open("a+b") as fd:
        if fd.tell() == 0:
            fd.write(b"\0")
            fd.flush()
        fd.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def install(args, cwd):
    subprocess.run([str(arg) for arg in args], cwd=cwd, check=True, stdout=sys.stderr, timeout=900)


def install_python(root, dependencies):
    python = env_python(root)
    if not python.is_file():
        install([sys.executable, "-m", "venv", root / "venv"], root)
    uv = shutil.which("uv")
    if uv:
        install([uv, "--native-tls", "pip", "install", "--python", python, *dependencies], root)
    else:
        install([python, "-m", "pip", "install", *dependencies], root)


def checkout(root, spec):
    src = root / "src"
    if not src.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "checkout"
            stage.mkdir()
            install(["git", "init", "-q"], stage)
            install(["git", "fetch", "-q", "--depth=1", "https://github.com/" + spec["repo"] + ".git",
                     spec["revision"]], stage)
            install(["git", "checkout", "-q", "--detach", "FETCH_HEAD"], stage)
            stage.rename(src)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=src, text=True).strip()
    if actual != spec["revision"]:
        raise ValueError(f"cached checkout {src} differs from the pin")
    return src


def setup(name):
    spec, root = REGISTRY[name], location(name)
    if name == "last30days" and sys.version_info < (3, 12):
        raise ValueError("last30days requires Python 3.12+")
    with setup_lock(root):
        if (root / "ready").is_file() and command(name):
            return {"tool": name, "status": "already_prepared", "path": str(root)}
        if spec["mode"] == "browser-runtime":
            install_python(root, [spec["package"] + "==" + spec["version"]])
        elif spec["mode"] == "npm":
            npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
            if not npm:
                raise ValueError("npm is required")
            # All npm arguments are fixed or come from the bundled registry.
            install([npm, "install", "--no-audit", "--no-fund", "--no-save",
                     spec["package"] + "@" + spec["version"]], root)
            if not node_entry(root, spec).is_file():
                raise ValueError("missing npm entry point")
        else:
            src = checkout(root, spec)
            if spec["mode"] in {"requirements", "python-package"}:
                dep = spec["search_dependencies"] if spec["mode"] == "requirements" else [src]
                install_python(root, dep)
        temp_marker = root / "ready.tmp"
        temp_marker.write_text(spec["revision"], encoding="ascii")
        temp_marker.replace(root / "ready")
    return {"tool": name, "status": "prepared", "path": str(root), "requires": spec["needs"]}


def private_env(directory):
    # The two research engines discover paid keys in home-directory config as well as
    # environment variables. Give their public-only runs a fresh config in both places.
    allowed = {"PATH", "SYSTEMROOT", "SYSTEMDRIVE", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
               "COMMONPROGRAMFILES", "WINDIR", "COMSPEC", "PATHEXT", "TMP", "TEMP", "TMPDIR",
               "LANG", "LC_ALL", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "HTTPS_PROXY", "HTTP_PROXY",
               "ALL_PROXY", "NO_PROXY"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME",
                "LAST30DAYS_CONFIG_DIR", "LAST30DAYS_CN_CONFIG_DIR"):
        env[key] = directory
    env.update(PYTHONUTF8="1", NO_COLOR="1", GIT_TERMINAL_PROMPT="0")
    return env


def engine_jobs(name, query, limit):
    if name == "union-search":
        return [(name, ["search", query, "--group", "general", "--limit", str(limit), "--deduplicate"])]
    if name == "tool-scout":
        return [(name, [query, "--sources", "github,npm,mcp,openvsx", "--limit", str(limit),
                        "--max-per-source", str(limit), "--json", "--include-rejected"])]
    if name == "skills":
        return [(name, ["find", query])]
    if name == "opencli":
        return [(site, [command_name, "search", query, "--limit", str(limit), "-f", "json"])
                for site, command_name in [("x", "twitter"), ("zhihu", "zhihu")]]
    if name == "agent-reach":
        return [(site, [site, "search", query, "--limit", str(limit)]) for site in ["github", "bilibili"]]
    if name == "last30days-cn":
        return [(name, [query, "--search", "bilibili,zhihu,weibo,xhs", "--no-browser", "--emit", "json"])]
    return [(name, [query, "--research-only", "--search", "hackernews,github", "--web-backend", "keyless",
                    "--no-browser-cookies", "--emit", "json", "--json-profile", "raw"])]


def linked_rows(obj):
    if isinstance(obj, list):
        for child in obj:
            yield from linked_rows(child)
    elif isinstance(obj, dict):
        url = obj.get("url") or obj.get("link") or obj.get("html_url")
        title = obj.get("title") or obj.get("name") or obj.get("text") or obj.get("full_name")
        if canonical(url) and isinstance(title, str) and title:
            metrics = obj.get("engagement") or {}
            if not isinstance(metrics, dict):
                metrics = {}
            yield item(title[:350], url, "lead", summary=str(obj.get("description") or obj.get("content") or "")[:800],
                       stars=obj.get("stars"), likes=obj.get("likes", metrics.get("likes")),
                       comments=obj.get("comments", metrics.get("comments")), published=obj.get("date"))
        else:
            for child in obj.values():
                if isinstance(child, (list, dict)):
                    yield from linked_rows(child)


def parse_output(name, output):
    if name == "skills":
        urls = dict.fromkeys(re.findall(r"https://(?:www\.)?skills\.sh/[\w./@-]+", output))
        return [item(url.rsplit("/", 1)[-1], url, "skill") for url in urls], []
    data = json.loads(output)
    if name == "tool-scout":
        return list(linked_rows(data["candidates"])), []
    if name == "union-search":
        body = data.get("data") or {}
        statuses = body.get("channels") or []
        if not data.get("ok") and not body.get("final_items") and not body.get("items"):
            raise ValueError("union-search reported failure")
        return list(linked_rows(body.get("final_items") or body.get("items") or [])), statuses
    if isinstance(data, dict) and (data.get("ok") is False or data.get("success") is False):
        raise ValueError("upstream reported an error")
    return list(linked_rows(data)), []


def run_engine(name, query, limit):
    cmd = command(name)
    records, coverage = [], []
    if not cmd:
        return [], [{"platform": name, "route": name, "query": query, "status": "not_configured",
                     "count": 0, "checked_at": now()}]
    for platform, args in engine_jobs(name, query, limit):
        entry = {"platform": platform, "query": query, "route": name, "checked_at": now()}
        try:
            with tempfile.TemporaryDirectory(prefix="find-projects-engine-", ignore_cleanup_errors=True) as tmp:
                isolated = name in {"last30days", "last30days-cn", "tool-scout", "union-search"}
                env = private_env(tmp) if isolated else dict(os.environ, NO_COLOR="1", PYTHONUTF8="1")
                result = subprocess.run([*cmd, *args], cwd=tmp if isolated else Path.home(), env=env, capture_output=True,
                                        timeout=150, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
                if result.returncode:
                    raise ValueError(f"process exit {result.returncode}; check upstream setup or session")
                rows, channels = parse_output(name, result.stdout)
            entry.update(status="found" if rows else "no_verified_links", count=len(rows))
            if channels:
                entry["upstream_channels"] = channels
            records.extend((r, platform, name, query) for r in rows)
        except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
            entry.update(status="unavailable", reason=str(exc)[:240], count=0)
        coverage.append(entry)
    return records, coverage
