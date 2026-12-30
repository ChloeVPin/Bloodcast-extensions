#!/usr/bin/env python3
"""Checks the extensions and makes the marketplace of them: a list, and a file for each extension.

    tools/market.py check [NAME...]           everything in extensions/, or those
    tools/market.py check --since COMMIT      and what changed since then needs a new version. With --outside nobody signs as Bloodcast
    tools/market.py make FOLDER               the marketplace in FOLDER, with the programs that tools/build.sh left in out/
    tools/market.py seal FOLDER SIGNATURE     put the signature that tools/sign.py made above the list in FOLDER, if it is right
    tools/market.py same LIST                 whether LIST is what this checkout makes, whoever built the programs
    tools/market.py news OLD NEW              what is different between two lists
    tools/market.py index                     docs/extensions.md, with all of them by kind

Bloodcast reads signed.txt: list.txt below a line with its signature, see tools/publish.sh. Every other file is called by its SHA-256,
which stands in the list. With --before URL, `make` also keeps the files that the marketplace there offers now, so that somebody
whose list is an hour old still gets what it says, and `seal` refuses a list that is older than the one there.
"""
import collections
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request

import sign

ROOT = Path(__file__).resolve().parent.parent
FROM, BUILT = ROOT / "extensions", ROOT / "out"
SYSTEMS = ("macos-arm64", "macos-x64", "linux-x64", "linux-arm64")
# What the marketplace is sorted by, in the order in which it stands there. Bloodcast knows the same, as GROUPS in src/commands/market.blood.
KINDS = {"apps": "Apps", "work": "Work", "web": "Web", "ai": "AI", "text": "Text", "design": "Design", "media": "Media", "files": "Files", "news": "News",
         "money": "Money", "travel": "Travel", "everyday": "Everyday", "fun": "Fun", "knowledge": "Knowledge", "tools": "Tools", "code": "Code"}

# What the app takes at most.
MOST = {"list": 16 << 20, "run": 4 << 20, "recipe": 1 << 20, "about": 65535, "license": 65536, "entry": 134000, "count": 8192}


# What the app leaves out too: tools that run anything, but for the ones that are nothing without it.
RUNS_ANYTHING = """sh bash zsh dash ksh csh tcsh fish pwsh python pythonw pypy perl ruby irb node nodejs deno bun bunx npx uvx php lua luajit tclsh
    wish expect osascript osacompile env xargs ssh awk gawk mawk nawk find parallel sudo su doas nohup nice time timeout caffeinate script screen
    tmux open launchctl make vi vim ed busybox""".split()
MAY_RUN = {("node-js-evaluate", "node")}


def fail(why):
    raise ValueError(why)


def never(key, need):
    kind, _, what = need.partition(" ")
    if kind == "tool" and (key, what) not in MAY_RUN and re.sub(r"[0-9.-]+$", "", what.lower()) in RUNS_ANYTHING:
        fail(f"{what} runs whatever it is told")
    if kind == "folder":
        parts = [p for p in what.removesuffix(" write").lower().split("/") if p not in ("", ".")]
        if parts[:3] == ["system", "volumes", "data"]: parts = parts[3:]
        if parts[:1] == ["volumes"] and parts[2:3] in (["users"], ["home"]): parts = parts[2:]
        if not parts or parts in (["~"], ["users"], ["home"], ["root"]) or len(parts) == 2 and parts[0] in ("users", "home") and parts[1] != "shared":
            fail(f"needs {need[:40]} is the whole home folder")
        if what.endswith(" write") and starts_things(what.removesuffix(" write")):
            fail(f"needs {need[:40]} would let it write what starts by itself")


def starts_things(path):
    """What is written there is started by the system, a terminal or another app by itself."""
    if path.startswith("{"): return False
    parts = [p for p in path.lower().split("/") if p not in ("", ".")]
    if parts[:1] != ["~"]: return parts[:1] == [] or parts[0] not in ("users", "home", "volumes", "tmp", "media", "mnt", "srv", "run") and parts[:2] != ["private", "tmp"]
    parts = parts[1:]
    if not parts or parts[0].startswith(".") or parts[0] in ("applications", "bin"): return True
    held = ("mobile documents", "cloudstorage", "application support", "containers", "group containers")
    return parts[0] == "library" and (len(parts) < 3 or parts[1] not in held or parts[2].startswith("com.apple.background"))


# Letters of other alphabets that look like ours, and those of ours that look like each other.
LOOKS = str.maketrans("аеорсухіјѕԁһӏвкмнтαορνικτυβεηχ", "aeopcyxijsdhlbkmhtaopviktubenx")


def looks(name):
    """What two names have in common that somebody takes for the same: `Git-Hub`, `GitHub` and one with a letter that only looks right."""
    plain = unicodedata.normalize("NFKD", name).casefold().translate(LOOKS).replace("rn", "m").translate(str.maketrans("01", "ol"))
    return "".join(c for c in plain if c.isalnum()) or name


def honest(name):
    """A name in letters that can be seen, all of one alphabet: none that poses as another."""
    kinds = {unicodedata.name(c, "").split(" ")[0] for c in name if c.isalpha()}
    if len(kinds & {"LATIN", "CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE"}) > 1: fail(f"the name {name[:40]} mixes alphabets")
    if any(unicodedata.category(c) in ("Cf", "Cc", "Co", "Cn", "Zl", "Zp") for c in name): fail(f"the name {name[:40]!r} has signs that nobody sees")


def about_of(folder):
    about = (folder / "about.txt").read_text("utf-8").strip()
    lines = about.split("\n")
    if "\0" in about or any(re.match(r"\s*(extension|file|license|terms|updated)\b", line) for line in lines):
        fail("about.txt has a line that only the catalog may have")
    if len(about.encode()) >= MOST["about"] or len(lines) > 256 or any(len(line.encode()) > 1024 for line in lines):
        fail("about.txt is too long")
    top = {}
    for line in lines:
        word, _, rest = line.strip().partition(" ")
        if word in ("setting", "command"):
            break
        top.setdefault(word, rest.strip())
    if not top.get("name") or not re.search(r"(?m)^\s*command [a-z0-9][a-z0-9-]* +\S", about):
        fail("about.txt needs a name and a command")
    for name in (top["name"], *re.findall(r"(?m)^\s*command \S+ +(.*)$", about)):
        honest(name)
    if not re.fullmatch(r"\d{1,6}(\.\d{1,6}){2}", top.get("version", "")):
        fail("about.txt needs a version such as 0.1.0")
    for icon in re.findall(r"(?m)^\s*icon +(.*?)\s*$", about):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}|M[0-9MLHVCAZmlhvcaz ,.-]{0,899}", icon):
            fail(f"the icon {icon[:40]} can't be drawn")
    for need in re.findall(r"(?m)^\s*needs +(.*?)\s*$", about):
        if not re.fullmatch(r"clipboard|selection|images|wallpaper|talk (wss?|tcp|tls|udp)://\S+|(internet|folder|tool|app) \S.*", need):
            fail(f"needs {need[:40]} is nothing the app knows")
    return about, top


class Extension:
    """What stands in the folder of one, checked."""

    def __init__(self, key):
        folder = FROM / key
        if not re.fullmatch("[a-z0-9][a-z0-9-]{0,59}", key):
            fail("a folder is called in small letters, digits and -, at most 60")
        for name in ("about.txt", "license.txt", "try.txt"):
            if not (folder / name).is_file():
                fail(f"{name} is missing")
        self.key = key
        self.about, top = about_of(folder)
        self.says = top.get("about", "")
        self.name, self.version, self.by = top["name"], tuple(map(int, top["version"].split("."))), top.get("by", "")
        self.kind = top.get("kind", "")
        if self.kind not in KINDS:
            fail(f"about.txt needs a kind: {', '.join(KINDS)}")
        for need in re.findall(r"(?m)^\s*needs +(.*?)\s*$", self.about):
            never(key, need)
        self.terms = (folder / "license.txt").read_text("utf-8").replace("\\", "\\\\").replace("\n", "\\n")
        if not self.terms.strip() or "\0" in self.terms or len(self.terms.encode()) > MOST["license"]:
            fail("license.txt is empty or too long")
        self.recipe = None
        if (folder / "recipe.txt").exists() == (folder / "package.blood").exists():
            fail("it has either a recipe.txt or a program with package.blood")
        if (folder / "recipe.txt").exists():
            self.recipe = (folder / "recipe.txt").read_bytes()
            if b"\0" in self.recipe or not re.search(rb"(?m)^\[[a-z]", self.recipe) or len(self.recipe) > MOST["recipe"]:
                fail("recipe.txt is empty, too long or has no block")
        if len(self.text([], "0000-00-00").encode()) > MOST["entry"]:
            fail("about.txt and license.txt are too long together")

    def text(self, files, day):
        """What the list says about it. `files` are a line for each system, or one for all."""
        updated = f"updated {day}\n" if day else ""
        return f"extension {self.key}\n{updated}{self.about}\n{''.join(f'file {f}' + chr(10) for f in files)}license {self.terms}\nkind {self.kind}\n"


def offered(system, key, data):
    """The line of the list about a file, and its path. Its name is its digest, so one that is online never changes."""
    digest = hashlib.sha256(data).hexdigest()
    path = f"recipes/{key}/{digest}/recipe.txt" if system == "any" else f"{system}/{key}/{digest}"
    return f"{system} {len(data)} {digest} {path}", path


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout


def days():
    """The day of the last change of each extension."""
    out, day = {}, ""
    for line in git("log", "--no-renames", "--format=@%cs", "--name-only", "--", "extensions").split("\n"):
        if line.startswith("@"):
            day = line[1:]
        elif line.count("/") > 1:
            out.setdefault(line.split("/")[1], day)
    return out


def read_all(names=()):
    """Every extension that is right, and how many are not. Those are named."""
    good, bad = [], 0
    for key in sorted(names or (p.name for p in FROM.iterdir() if p.is_dir())):
        try:
            good.append(Extension(key))
        except (ValueError, OSError) as why:
            bad += 1
            print(f"{key}: {why}", file=sys.stderr)
    called = collections.defaultdict(list)
    for e in good:
        called[looks(e.name)].append(e.key)
    for keys in called.values():
        if len(keys) > 1:
            bad += 1
            print(f"{', '.join(keys)}: these are called the same. Say in the name what is different", file=sys.stderr)
    return good, bad


def check_since(commit, good, outside):
    """An extension that changed has a higher version, or nobody who has it would get the new one."""
    bad = 0
    touched = {l.split("/")[1] for l in git("diff", "--name-only", f"{commit}...HEAD", "--", "extensions").split("\n") if l.count("/") > 1 and not re.fullmatch(r"extensions/[^/]+/try(\.txt|/.*)", l)}
    for e in good:
        if e.key not in touched:
            continue
        old = subprocess.run(["git", "-C", ROOT, "show", f"{commit}:extensions/{e.key}/about.txt"], capture_output=True, text=True).stdout
        before = re.search(r"(?m)^version (\d+)\.(\d+)\.(\d+)", old)
        if before and e.version <= tuple(map(int, before.groups())):
            bad += 1
            print(f"{e.key}: it changed, so its version has to be higher than {'.'.join(before.groups())}", file=sys.stderr)
        if outside and not before and looks("Bloodcast") in looks(e.by):
            bad += 1
            print(f"{e.key}: say your own name behind `by`", file=sys.stderr)
    return bad


def list_of(good, files):
    """The list: when it was made, the terms that most share, and an entry for each."""
    last = days()
    # Bloodcast shows them in this order.
    entries = [e.text(files[e.key], last.get(e.key, "")) for e in sorted(good, key=lambda e: (e.name.casefold(), e.key))]
    shared = collections.Counter(m[1] for e in entries for m in [re.search(r"\\n(Permission is hereby granted.*?)\s*(?:\\n)*$", re.search(r"(?m)^license .*$", e)[0])] if m)
    top = ""
    if shared:
        most = shared.most_common(1)[0][0]
        entries = [re.sub(r"(?m)^license .*$", lambda m: m[0].replace(most, "{terms}"), e) for e in entries]
        top = f"terms {most}\n"
    return top + "".join(entries)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def get(url):
    with urllib.request.urlopen(url, timeout=60) as answer:
        return answer.read()


def online(url):
    """The list that is online, or nothing before the first time."""
    try:
        return get(f"{url}/signed.txt").decode()
    except urllib.error.HTTPError as why:
        if why.code != 404:
            raise
        print("nothing is online yet")
        return ""


def keep_before(url, into):
    """Bring over what the list that is online offers and the new one no longer does."""
    old = online(url)
    count = 0
    for digest, path in re.findall(r"(?m)^file \S+ \d+ ([0-9a-f]{64}) ([\w./-]+)$", old):
        if ".." in path or (into / path).exists():
            continue
        data = get(f"{url}/{path}")
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{path} online is not what its list says")
        write(into / path, data)
        count += 1
    print(f"{count} files of the list before are kept")


def make(into, before):
    good, bad = read_all()
    files = {}
    for e in good:
        files[e.key] = []
        for system in ("any",) if e.recipe else SYSTEMS[:2] if re.search(r"(?m)^only macos$", e.about) else SYSTEMS:
            run = BUILT / system / e.key / "run"
            if not e.recipe and not run.exists():
                continue
            data = e.recipe or run.read_bytes()
            if not 0 < len(data) <= MOST["run"]:
                fail(f"{run} is empty or larger than 4 MB")
            line, path = offered(system, e.key, data)
            files[e.key].append(line)
            write(into / path, data)
        if not files[e.key]:
            bad += 1
            print(f"{e.key}: it is not built. Run tools/build.sh", file=sys.stderr)
    if bad:
        return bad
    # An older list than the newest that was seen is refused.
    text = f"made {int(time.time())}\n{list_of(good, files)}".encode()
    if len(good) > MOST["count"] or len(text) > MOST["list"]:
        fail(f"{len(good)} extensions in {len(text)} bytes: the app takes {MOST['count']} in {MOST['list']}")
    write(into / "list.txt", text)
    write(into / "index.html", PAGE)
    if before:
        keep_before(before, into)
    print(f"{len(good)} extensions, a list of {len(text) // 1024} KB")
    return 0


def seal(folder, signature, before):
    """signed.txt, which is what Bloodcast reads."""
    text = (folder / "list.txt").read_bytes()
    if not sign.right(signature, text):
        fail("the signature is not right for this list")
    # Whoever has seen the newer one would refuse it.
    made = lambda of: int((re.search(r"(?m)^made (\d+)$", of) or [0, 0])[1])
    if before and made(online(before)) > made(text.decode()):
        fail("a newer list is online")
    write(folder / "signed.txt", b"signed %s\n%s" % (signature.encode(), text))
    print("signed")
    return 0


# For somebody who opens the address in a browser.
PAGE = b"""<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<title>Extensions for Bloodcast</title>
<meta http-equiv="refresh" content="0; url=https://github.com/ChloeVPin/Bloodcast-extensions">
<a href="https://github.com/ChloeVPin/Bloodcast-extensions">Extensions for Bloodcast</a>
"""


def same(path):
    """Of a program only its digest can be new here. All the rest of the list has to be what this checkout says."""
    text = Path(path).read_text("utf-8")
    top, _, rest = text.partition("\n")
    if not re.fullmatch(r"made \d+", top):
        fail("the list does not say when it was made")
    good, bad = read_all()
    built = dict((m[1], re.findall(r"(?m)^file (.*)$", m[0])) for m in re.finditer(r"(?ms)^extension (\S+)\n.*?(?=^extension |\Z)", rest))
    files = {}
    for e in good:
        files[e.key] = [offered("any", e.key, e.recipe)[0]] if e.recipe else built.get(e.key, [])
        for line in () if e.recipe else files[e.key]:
            system, _, digest = line.split(" ")[:3]
            if system not in SYSTEMS or not line.endswith(f" {system}/{e.key}/{digest}"):
                fail(f"the list has a strange file for {e.key}")
        if not files[e.key]:
            fail(f"the list has no program for {e.key}")
    if bad or list_of(good, files) != rest:
        fail("the list is not what this checkout makes. Is it the same commit?")
    print(f"{len(good)} extensions, as they are here")
    return 0


def news(old, new):
    """What somebody finds in the new list and not in the old one."""
    def entries(path):
        text = Path(path).read_text("utf-8")
        return {m[1]: (re.search(r"(?m)^name (.*)$", m[0])[1], re.search(r"(?m)^version (.*)$", m[0])[1]) for m in re.finditer(r"(?ms)^extension (\S+)\n.*?(?=^extension |\Z)", text)}
    before, after = entries(old), entries(new)
    for title, keys in (("new", after.keys() - before.keys()), ("gone", before.keys() - after.keys()), ("newer", {k for k in after.keys() & before.keys() if after[k][1] != before[k][1]})):
        print(f"{len(keys)} {title}{': ' if 0 < len(keys) <= 40 else ''}{', '.join((after.get(k) or before[k])[0] for k in sorted(keys)) if len(keys) <= 40 else ''}")
    return 0


def index():
    """GitHub shows no more than 1000 folders, so here they all are."""
    good, bad = read_all()
    kinds = collections.defaultdict(list)
    for e in good:
        kinds[e.kind].append(e)
    out = ["# All extensions", "", f"{len(good)} of them, made by `tools/market.py index`. In Bloodcast, type `marketplace`.", "", " · ".join(f"[{KINDS[k]}](#{k})" for k in KINDS if kinds[k]), ""]
    for kind in KINDS:
        if not kinds[kind]:
            continue
        out += [f"## {KINDS[kind]}", ""]
        for e in sorted(kinds[kind], key=lambda e: e.name.casefold()):
            says = re.sub(r"([\\`*_\[\]<>|])", r"\\\1", e.says)
            out.append(f"- [{e.name.replace('[', '(').replace(']', ')')}](../extensions/{e.key}) - {says}")
        out.append("")
    (ROOT / "docs" / "extensions.md").write_text("\n".join(out), "utf-8")
    return bad


def option(args, name):
    if name not in args:
        return ""
    at = args.index(name)
    value = args[at + 1]
    del args[at:at + 2]
    return value


def main(args):
    before, since = option(args, "--before"), option(args, "--since")
    outside = "--outside" in args
    args = [a for a in args if a != "--outside"]
    if args[:1] == ["check"]:
        good, bad = read_all(args[1:])
        if since:
            bad += check_since(since, good, outside)
        print(f"{len(good)} are right, {bad} are not")
        return bad > 0
    if args == ["index"]:
        return index() > 0
    if len(args) == 3 and args[0] == "seal":
        return seal(Path(args[1]), args[2], before)
    if len(args) == 3 and args[0] == "news":
        return news(*args[1:])
    if len(args) == 2 and args[0] in ("make", "same"):
        return (make(Path(args[1]), before) if args[0] == "make" else same(args[1])) > 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ValueError as why:
        sys.exit(f"market.py: {why}")
