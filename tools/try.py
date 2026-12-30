#!/usr/bin/env python3
"""Starts extensions the way Bloodcast does, in the same lock, and compares what they say with NAME/try.txt.

    tools/try.py [NAME...]        all, or those. What came from the web is kept in .try/ and used again
    tools/try.py --fresh NAME     get it anew
    tools/try.py --show NAME COMMAND [VALUE [TYPED]]    print what it says

Only on a Mac. A recipe is run by the program that comes with Bloodcast: the one in Applications, or the file that BLOODCAST_RECIPE names.

A line of try.txt is a question and a text that has to be in the answer: COMMAND | VALUE | TYPED | TEXT. With `do ` before
COMMAND it has something done, and with `!` before TEXT that must not be there. A line `@ FACT` tells it something from then on,
such as `@ set token yes` or `@ filter new`, and `@` alone forgets all of it. `@ came TEXT` is what a script or a tool answers
in the next question, since scripts are never run here, and `@ came failed TEXT` a tool that fails and says why. A line with # is a note.
"""
import atexit, hashlib, itertools, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

import market

ROOT = str(market.ROOT)
HERE, OUT = f"{ROOT}/extensions", f"{ROOT}/out/try"
MINE = "macos-arm64" if os.uname().machine == "arm64" else "macos-x64"
KNOWN = set("about good section row beside note words icon picture tiles again nothing say copy copy-secret paste open show go page do ask label question kind choice start link site settings fetch method header body save run with input script refusals answer-header more copy-picture clear-clipboard remind send part attach then into most image fit format quality talk tell hear bytes wallpaper large trash speak finder-folder finder-selection press".split())
# Where answers from the web are kept.
STORE = os.environ.get("TRY_STORE") or f"{ROOT}/.try"
SIGNS = set(open(f"{ROOT}/kit/icons.txt").read().split())
SYSTEM = ('(version 1)(deny default)(allow file-read* file-map-executable (subpath "/usr/lib") (subpath "/usr/share") (subpath "/System") (subpath "/private/var/db/timezone")'
          ' (subpath "/private/var/db/dyld") (literal "/") (literal "/dev/null") (literal "/dev/random") (literal "/dev/urandom") (literal "/private/etc/localtime"))(allow file-read-metadata (literal "/var"))(allow sysctl-read)')


def unwritten(t): return re.sub(r"\\([n\\])", lambda m: "\n" if m[1] == "n" else "\\", t)


def is_icon(name):
    name = re.sub(r"(?<=[a-z0-9]) #[0-9a-f]{6}$", "", name)
    return name in SIGNS or re.fullmatch(r"#[0-9a-f]{6}", name) or re.fullmatch(r"M[MmLlHhVvCcAaZz0-9 .,-]{3,900}", name)


def about(name):
    """The lines of about.txt as pairs, and what is wrong with it."""
    lines, bad = [], []
    for l in open(f"{HERE}/{name}/about.txt", encoding="utf-8"):
        word, _, rest = l.strip().partition(" ")
        if word: lines.append((word, rest.strip()))
    have = dict(reversed(lines))
    for w in ("name", "about", "version", "by", "icon", "command"):
        if not have.get(w): bad.append(f"about.txt has no {w}")
    for w, t in lines:
        if w == "icon" and not is_icon(t): bad.append(f"there is no sign {t[:40]}")
        if w == "needs" and not re.fullmatch(r"internet (\*\.)?[a-z0-9.-]+\.[a-z0-9-]+(:\d+)?|internet http://(localhost|127\.0\.0\.1)(:\d+)?|internet \{[a-z0-9-]+\}|folder .+|tool [\w.+-]+( locked)?|app .+|clipboard|selection|images|wallpaper|trash|speech|finder-folder|finder-selection|front-app|press [\w.-]+ [^:]{1,40}: .+|talk (wss?|tcp|tls|udp)://(\{[a-z0-9-]+\}|[a-z0-9.-]+)(:\d+)?", t): bad.append(f"what is needs {t}")
        if w in ("name", "about", "command", "hint") and t.endswith("."): bad.append(f"{w} ends with a dot")
        if w in ("about", "hint") and len(t) > 90: bad.append(f"{w} is too long: {len(t)} letters")
        if w == "hint" and len(t) > (50 if "filter" in have else 64): bad.append(f"the hint is cut off in the field: {len(t)} letters")
    if not os.path.exists(f"{HERE}/{name}/license.txt"): bad.append("there is no license.txt")
    # As Bloodcast reads it: one line that it does not take, and the whole extension is not there.
    ids, commands = [], 0
    for w, t in lines:
        if w not in ("setting", "command"): continue
        id, _, title = t.partition(" ")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", id): bad.append(f"the {w} {id[:40]} is not called as an ID: small letters, digits and hyphens")
        if not title.strip(): bad.append(f"the {w} {id} has no name")
        if (w, id) in ids: bad.append(f"the {w} {id} is there twice")
        if w == "setting" and commands: bad.append(f"the setting {id} stands behind a command, where Bloodcast does not read it")
        ids.append((w, id)); commands += w == "command"
    if len([1 for w, _ in ids if w == "command"]) == 0: bad.append("there is no command")
    for id, sites in secrets(lines).items():
        if not sites: bad.append(f"the secret {id} belongs to no site, and is sent nowhere: more than one is needed, so write `site HOST` below it, a line for each that gets it")
        for x in sites:
            if not {f"internet {x}", f"talk {x}"} & {t for w, t in lines if w == "needs"}: bad.append(f"the secret {id} belongs to {x}, which about.txt does not need in these words")
    # The marketplace has the last word, so it is asked now and not when it leaves one out.
    try: market.Extension(name)
    except (ValueError, OSError) as why: bad.append(f"the marketplace leaves it out: {why}")
    return lines, bad


def secrets(lines):
    """The secrets and accounts in the lines of about.txt, each with the sites that it belongs to."""
    out, id, all = {}, "", [t.split(" ", 1)[1] for w, t in lines if w == "needs" and t.startswith(("internet ", "talk "))]
    for w, t in lines:
        if w in ("setting", "command"): id = t.split(" ")[0] if w == "setting" else ""
        elif id and w == "kind" and t in ("secret", "account"): out[id] = []
        elif id in out and w == "site": out[id].append(t)
    return {id: sites or (all if len(all) == 1 else []) for id, sites in out.items()}


# This computer, and what can only be in the same network.
NEAR = r"localhost|127\.0\.0\.1|[a-z0-9.-]+\.local|10(\.\d{1,3}){3}|192\.168(\.\d{1,3}){2}|172\.(1[6-9]|2\d|3[01])(\.\d{1,3}){2}"


def site_of(url):
    m = re.match(r"(https?://)([a-z0-9.-]+)(:\d{1,5})?(?:[/?#]|$)", url)
    if not m or (m[1] == "http://" and not re.fullmatch(NEAR, m[2])) or (m[1] == "https://" and "." not in m[2]): return ""
    return (m[1] if m[1] == "http://" else "") + m[2] + (m[3] or "")


def typed_site(typed):
    """As Bloodcast tells a site that the user set."""
    t = typed.strip().lower()
    if t.startswith("https://"): return site_of(t)
    return site_of("http://" + t.removeprefix("http://")) or site_of("https://" + t.removeprefix("http://"))


def may_ask(needs, facts, url):
    asked = site_of(url)
    if not asked: return False
    for n in needs:
        kind, _, site = n.partition(" ")
        if kind != "internet": continue
        if site == "{typed}":
            # Bloodcast asks the user about each such site.
            return True
        if site.startswith("{"):
            if typed_site(next((f.split(" ", 2)[2] for f in facts if f.startswith(f"set {site[1:-1]} ")), "")) == asked: return True
        elif site == asked and re.match(r"(?!http://)|http://(localhost|127\.0\.0\.1)(:|$)", site): return True
        elif site.startswith("*.") and not asked.startswith("http://") and asked.endswith(site[1:]): return True
    return False


def same_site(a, b):
    """Whether what a site moved is still at the same host and port, asked in the same way."""
    named = [re.match(r"(https?)://([\w.:\[\]-]+)(?=[/?#]|$)", url, re.I | re.A) for url in (a, b)]
    if not all(named): return False
    one, other = ((m[1].lower(), re.sub(":443$" if m[1].lower() == "https" else ":80$", "", m[2].lower())) for m in named)
    return one == other


def may_save(needs, facts, folder):
    """Whether one of its folders is there for new files, as in `needs folder {folder} save`."""
    whole = lambda t: os.path.expanduser(next((f.split(" ", 2)[2] for f in facts if f.startswith(f"set {t[1:-1]} ")), "") if t.startswith("{") else t).rstrip("/")
    asked, mine = whole(folder), [whole(re.sub(" (save|write)$", "", n[7:])) for n in needs if re.match("folder .+ (save|write)$", n)]
    return asked.startswith("/") and "/../" not in f"{asked}/" and any(m.startswith("/") and f"{asked}/".startswith(f"{m}/") for m in mine)


# What a tool in the lock has beside the extension's own, as TOOL_READS in native/mac/talk.m.
TOOL = " ".join(f'(subpath "{p}")' for p in ["/usr/bin", "/bin", "/usr/sbin", "/sbin"] + [f"{a}/{b}" for a in ("/opt/homebrew", "/usr/local") for b in ("bin", "lib", "opt", "share", "Cellar")])
TOOL = f'(allow process-exec* file-read* file-map-executable {TOOL})(allow file-read-metadata (literal "/opt") (literal "/opt/homebrew") (literal "/usr") (literal "/usr/local"))(allow file-read* (subpath "/private/etc/ssl"))'


class Unanswered(Exception): pass


# Requests with a key that have no answer by hand. Each counts as a refused key.
MISSING = {}
# Answers that are there on this Mac alone.
STORED = {}


def uncommitted():
    """Each extension that is committed as it is, but for answers by hand: a new checkout would lack them."""
    try: said = subprocess.run(["git", "-C", HERE, "status", "--porcelain", "-uall", "--no-renames"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired): return {}
    out, changed = {}, set()
    for l in said.split("\n"):
        name, _, rest = l[3:].strip('"').partition("/")
        if l.startswith("??") and rest.startswith("try/"): out.setdefault(name, []).append(rest)
        elif rest: changed.add(name)
    return {n: v for n, v in out.items() if n not in changed}


# What can stand behind a value in a recipe, as in {name|upper}.
FILTERS = set("""after ago attribute base base64 before capital clip clock count cut date decimal draw encode fixed from inside iso join json last later
    length letters line lines list look lower map markdown or over pad plain plural plus raw repeat replace reverse short site size slug sum
    tally then thousands times trim unbase64 unescape unix upper without word words""".split())


def steps_of(text):
    """What stands in braces, cut into the value and its filters, as the recipe program cuts it."""
    out, depth, at = [], 0, 0
    for i, c in enumerate(text):
        if c == "{" and re.match(r"[\w.@]|=", text[i + 1:i + 2]) and (text[i + 1] != "=" or i == 0 or depth or text[i - 1] == ":"): depth += 1
        elif c == "}" and depth: depth -= 1
        elif c == "|" and not depth and text[i - 1:i] != "\\" and not (text.startswith("=") and "|" in (text[i + 1:i + 2], text[i - 1:i])): out.append(text[at:i]); at = i + 1
    return out + [text[at:]]


def in_braces(line):
    """Everything that stands in braces in a line, also inside of others."""
    at = 0
    while (at := line.find("{", at)) >= 0:
        at += 1
        if not re.match(r"[\w.@=]", line[at:at + 1]): continue
        depth = 1
        for i in range(at, len(line)):
            depth += {"{": 1, "}": -1}.get(line[i], 0)
            if not depth: yield line[at:i]; break


def fetch(name, want, fresh, kept, does=False):
    """What the site says, as bytes, or the number of an error. Nothing is ever sent with a key, and nothing is changed anywhere."""
    key = hashlib.sha256(json.dumps(want, sort_keys=True).encode()).hexdigest()[:24]
    path = f"{STORE}/{name}/{key}"
    # Nobody has a key here, so an answer to one was written by hand from what the service documents: that is kept with the recipe.
    mine = f"{HERE}/{name}/try/{key}"
    # An answer written before a question said `refusals` keeps its name.
    plain = hashlib.sha256(json.dumps({k: v for k, v in want.items() if k != "refusals"}, sort_keys=True).encode()).hexdigest()[:24]
    if not os.path.exists(mine) and os.path.exists(f"{HERE}/{name}/try/{plain}"): mine = f"{HERE}/{name}/try/{plain}"
    if not os.path.exists(path) and os.path.exists(f"{STORE}/{name}/{plain}"): path = f"{STORE}/{name}/{plain}"
    if "{secret:" in json.dumps(want) and not os.path.exists(mine) and os.path.exists(path) and open(path, "rb").read(3) == b"200":
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        os.replace(path, mine)
    # An answer for what stands at home was made up too: in the ignored folder a new checkout would not have it.
    home = re.sub(r"^https?://([^/@]*@)?|[:/?#].*$", "", want["what"], flags=re.S).lower()
    if not os.path.exists(mine) and os.path.exists(path) and re.match(r"(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)|.*(\.(local|lan|home|internal|example|test)|(^|\.)example\.(com|org|net))$", home) and open(path, "rb").read(3) == b"200":
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        os.replace(path, mine)
    if os.path.exists(mine): path, fresh = mine, False
    data = open(path, "rb").read() if not fresh and os.path.exists(path) else b""
    if not data:
        sent = "\n".join([want["what"], want["body"], *want["with"]])
        # A key that stands in the recipe as it is, such as the public search key of a documentation site, is nobody's.
        recipe = open(f"{HERE}/{name}/recipe.txt", encoding="utf-8").read() if os.path.exists(f"{HERE}/{name}/recipe.txt") else ""
        keys = [m.group(0) for m in re.finditer(r"^(?:authorization|cookie|[\w-]*(?:api-?key|token|secret)[\w-]*) *:.*$", sent, re.I | re.M)]
        if "{secret:" in sent or any(f"header {k}" not in [l.strip() for l in recipe.splitlines()] for k in keys):
            MISSING.setdefault(name, []).append(f"{want['method']} {want['what'][:90]}: {name}/try/{key}")
            return 401
        # What stands at home (a lamp, a server of one's own) is made up here, and nobody's network is asked for it.
        host = re.sub(r"^https?://([^/@]*@)?|[:/?#].*$", "", want["what"], flags=re.S).lower()
        if re.match(r"(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.|\[|0\.0\.0\.0)", host) or host.endswith((".local", ".lan", ".home", ".internal", ".example", ".test")) or re.search(r"(^|\.)example\.(com|org|net)$", host) or "." not in host:
            MISSING.setdefault(name, []).append(f"{want['method']} {want['what'][:90]}: {name}/try/{key}")
            return 1
        if want.get("files") or does and want["method"] not in ("GET", "HEAD"):
            raise Unanswered(f"nothing is sent for real: write what the service answers to {want['method']} {want['what'][:90]} into {name}/try/{key}, the number in the first line")
        args = ["curl", "-sS", "--compressed", "--max-time", "20", "--max-filesize", str((want.get("most") or 4) << 20), "-A", "Bloodcast", "-H", "Accept: application/json, */*", "-X", want["method"], "-w", "\n%{http_code}\n%{content_type}\n%{redirect_url}"]
        if want.get("most"): args[args.index("--max-time") + 1] = "300"
        for h in want["with"]: args += ["-H", h]
        if want.get("heads"): args += ["-D", f"{kept}/.heads"]
        if want["body"]: args += ["--data-raw", want["body"]]
        # What a site moved within itself is followed, as Bloodcast does it (native/same_site.h).
        url = want["what"]
        for moves in range(6):
            p = subprocess.run(args + ["--", url], capture_output=True)
            body, _, new = p.stdout.rpartition(b"\n")
            body, _, kind = body.rpartition(b"\n")
            body, _, code = body.rpartition(b"\n")
            new = new.decode("utf-8", "replace")
            if p.returncode: return 1
            if moves == 5 or want["method"] not in ("GET", "HEAD") or "location" in (want.get("heads") or []) or not new or not same_site(url, new): break
            url = new
        if not want["save"]: body = in_utf8(body, kind)
        if want.get("heads"):
            lines = [l.split(": ", 1) for l in open(f"{kept}/.heads", encoding="utf-8", errors="replace").read().replace("\r", "").strip().split("\n\n")[-1].split("\n")[1:] if ": " in l]
            os.unlink(f"{kept}/.heads")
            heads = "".join(f"{n.lower()} {v}\n" for n, v in lines if n.lower() in want["heads"]).encode()
            code, body = code + b" headers %d" % len(heads), heads + body
        data = code + b"\n" + body
        os.makedirs(os.path.dirname(path), exist_ok=True)
        half = f"{path}.{os.getpid()}"
        open(half, "wb").write(data)
        os.replace(half, path)
    # What only reads is asked again there. What changes something is sent nowhere, so its answer has to come along.
    if path != mine and (want.get("files") or does and want["method"] not in ("GET", "HEAD")): STORED.setdefault(name, set()).add(f"the answer to {want['method']} {want['what'][:80]} is only in the store, which is emptied and in no checkout: copy it, try/{name}/{key} to {name}/try/{key}")
    code, _, body = data.partition(b"\n")
    # `200 headers 31`: so many bytes of headers stand before the body, a line `name value` each.
    code, _, long = code.partition(b" headers ")
    heads, body = body[:int(long or 0)], body[int(long or 0):]
    if not 200 <= int(code) < 300: return (int(code), heads, body if want.get("refusals") else b"") if want.get("refusals") or heads else int(code)
    if not want["save"]: body = in_utf8(body)
    if want.get("into"): return f"{want['into']}/{want['save']}".encode()
    if want["save"]:
        open(f"{kept}/{want['save']}", "wb").write(body)
        return want["save"].encode()
    return (int(code), heads, body) if heads else body


def in_utf8(body, kind=b""):
    """A text as Bloodcast hands it over, when a site writes in other letters and says which in its first lines."""
    try: body.decode("utf-8"); return body
    except UnicodeDecodeError: pass
    m = re.search(rb"(?:charset|encoding)=[\"']?([\w-]+)", kind + b"\n" + body[:2048], re.I)
    if not m or b"\0" in body[:2048]: return body
    try: return body.decode({"iso-8859-1": "cp1252", "latin1": "cp1252", "us-ascii": "cp1252"}.get(m[1].decode().lower(), m[1].decode()), "replace").encode()
    except LookupError: return body


def framed(said):
    """An answer as Bloodcast hands it over."""
    if isinstance(said, int): return b"%d\n" % -said
    if isinstance(said, bytes): return b"%d\n" % len(said) + said
    code, heads, body = said
    return b"%s%s\n" % (b"%d" % len(body) if 200 <= code < 300 else b"-%d %d" % (code, len(body)), b" headers %d" % len(heads) if heads else b"") + heads + body


OURS, ONE = "", threading.Lock()


def program(name):
    """What is started for it: its own program, or the one that runs recipes. That one is copied, so that a new one in the middle of
    a run does not answer half of the questions."""
    global OURS
    if not os.path.exists(f"{HERE}/{name}/recipe.txt"): return f"{ROOT}/out/{MINE}/{name}/run"
    with ONE:
        if not OURS:
            beside = os.path.realpath(tempfile.mkdtemp(prefix="bloodcast-try-"))  # the sandbox knows no links
            atexit.register(shutil.rmtree, beside, True)
            shutil.copy2(os.environ.get("BLOODCAST_RECIPE") or "/Applications/Bloodcast.app/Contents/MacOS/recipe", f"{beside}/run")
            OURS = f"{beside}/run"
    return OURS


def lock(folder, kept, needs, run):
    q = lambda t: json.dumps(os.path.realpath(os.path.expanduser(t)), ensure_ascii=False)
    r = f"{SYSTEM}(allow process-exec* (literal {q(run)}))(allow file-read* (literal {q(run)}) (subpath {q(folder)}))(allow file-read* file-write* (subpath {q(kept)}))"
    for n in needs:
        if not n.startswith("folder ") or n.startswith("folder {") or n.endswith(" save"): continue
        path = q(n[7:].removesuffix(" write"))
        r += f"(allow file-read* {'file-write* ' if n.endswith(' write') else ''}(subpath {path}))(allow file-read-metadata (path-ancestors {path}))"
    return r


def ask(name, parts, facts, came, fresh=False, kept=None):
    """All that it says in the end, with how long its program took, or what went wrong as a text that begins with `!`."""
    folder = f"{OUT}/{name}"
    kept = kept or f"{folder}/kept"
    os.makedirs(kept, exist_ok=True)
    needs = [t for w, t in about(name)[0] if w == "needs"]
    # What try.txt says stands in place of what is always told, such as a fixed `now` for a signed request.
    given = {f.split(" ", 1)[0] for f in facts}
    facts = [f for f in (f"now {int(time.time())}", f"moment {int(time.time() * 1000)}", "zone 3600", "language en", f"home {os.path.expanduser('~')}", "system macos") if f.split(" ", 1)[0] not in given] + facts
    got, took = [], 0
    for _ in range(9):
        told = [("\n".join(facts) + "\n").encode()] + got
        data = b"".join(framed(t) for t in told)
        began = time.perf_counter()
        try: p = subprocess.run(["sandbox-exec", "-p", lock(folder, kept, needs, program(name)), program(name), *parts], input=data, capture_output=True, cwd=kept, timeout=20)
        except subprocess.TimeoutExpired: return "! it does not end", took
        took = max(took, time.perf_counter() - began)
        text = p.stdout.decode("utf-8", "replace")
        if p.returncode: return f"! exit code {p.returncode}: {p.stderr.decode('utf-8', 'replace')[:300]}", took
        wants = []
        for line in text.split("\n"):
            word, _, rest = line.partition(" ")
            if word and word not in KNOWN: return f"! nobody knows the word {word[:40]}", took
            if word == "press" and f"press {rest}" not in needs: return f"! it did not say that it presses {rest[:120]}", took
            if word == "icon" and not is_icon(rest): return f"! there is no sign {rest[:40]}", took
            if word in ("fetch", "run", "script", "image", "talk", "trash", "speak", "finder-folder", "finder-selection"): wants.append({"kind": word, "what": unwritten(rest), "method": "GET", "with": [], "body": "", "save": ""})
            elif wants and word in ("method", "save", "into"): wants[-1][word] = rest
            elif wants and word in ("header", "with"): wants[-1]["with"].append(unwritten(rest))
            elif wants and word in ("body", "input"): wants[-1]["body"] = unwritten(rest)
            elif wants and word == "most": wants[-1]["most"] = min(int(rest or 0), 64)
            elif wants and word == "good": wants[-1]["good"] = int(rest or 0)
            elif wants and word == "answer-header": wants[-1].setdefault("heads", []).append(rest.lower())
            elif wants and word in ("send", "part", "attach"):
                wants[-1].setdefault("files", []).append(f"{word} {rest}")
                if wants[-1]["method"] == "GET": wants[-1]["method"] = "POST"
        if re.search(r"(?m)^refusals *$", text):
            for w in wants:
                if w["kind"] in ("fetch", "run"): w["refusals"] = True
        if not wants: return text, took
        if len(wants) > 6: return "! it wants more than six things at once", took
        if any(w.get("most", 0) > 8 and not w["save"] for w in wants): return "! `most` goes up to 8 where nothing is saved", took
        if any(w.get("good") and (parts[0] == "do" or w["save"] or w.get("files") or w["method"] not in ("GET", "POST", "REPORT", "PROPFIND")) for w in wants): return "! `good for` is only for what makes rows and changes nothing", took
        for w in wants:
            if w["kind"] == "fetch":
                if not may_ask(needs, facts, w["what"]): return f"! it did not say that it needs {w['what'][:120]}", took
                if w.get("into") and (parts[0] != "do" or not w["save"] or not may_save(needs, facts, w["into"])): return f"! it may not save into {w['into'][:120]}: only while something is done, with `needs folder … save`", took
                for id, sites in secrets(about(name)[0]).items():
                    if "{secret:%s}" % id in "\n".join([w["what"], w["body"], *w["with"], *w.get("files", [])]) and not may_ask([f"internet {x}" for x in sites], facts, w["what"]):
                        return f"! the secret {id} does not belong to the site of {w['what'][:90]}: write `site HOST` below it in about.txt", took
                try: got.append(fetch(name, w, fresh, kept, parts[0] == "do"))
                except Unanswered as why: return f"! {why}", took
            elif w["kind"] in ("image", "talk"):
                # Pictures are not changed here, and nobody is spoken to: `@ came JSON` is what it hears.
                if not any(n == "images" if w["kind"] == "image" else re.match(re.sub(r"\\\{[^}]*\}", r"[^/:]+", re.escape(n.removeprefix("talk "))) + r"(?![\w.])", w["what"]) and n.startswith("talk ") for n in needs): return f"! it did not say that it needs {w['what'][:120]}", took
                got.append(came.pop(0).encode() if came else 1)
            elif w["kind"] in ("trash", "speak", "finder-folder", "finder-selection"):
                # Nothing is moved or spoken here: `@ came TEXT` is what comes of it.
                if {"speak": "speech"}.get(w["kind"], w["kind"]) not in needs: return f"! it did not say that it needs what `{w['kind']}` does", took
                if not w["kind"].startswith("finder-") and parts[0] != "do": return f"! `{w['kind']}` is only for what the user does", took
                got.append(came.pop(0).encode() if came else 1)
            elif w["kind"] == "script":
                if not any(n.startswith("app ") for n in needs): return "! it did not say which app it needs", took
                got.append(came.pop(0).encode() if came else 1)
            else:
                locked = f"tool {w['what']} locked" in needs
                if not locked and f"tool {w['what']}" not in needs: return f"! it did not say that it needs the tool {w['what']}", took
                # What a tool says about its mistake comes when it was asked for, the first of it.
                wrong = lambda why: (1, b"", why[:4000]) if w.get("refusals") and why else 1
                if came: got.append(wrong(came.pop(0)[7:].encode()) if came[0].startswith("failed ") else came.pop(0).encode())
                else:
                    inside = ["sandbox-exec", "-p", lock(folder, kept, needs, program(name)) + TOOL] if locked else []
                    try: t = subprocess.run([*inside, w["what"], *w["with"]], input=w["body"].encode(), capture_output=True, cwd=kept, timeout=30, env={**os.environ, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"})
                    except (OSError, subprocess.TimeoutExpired): t = None
                    got.append(1 if not t else t.stdout if t.returncode == 0 else wrong(t.stderr))
    return "! it wants something again and again", took


def style(got, typed=""):
    """What the lead saw in pictures again and again: a finding for each kind, with the line it was seen in."""
    seen = {}
    row, before, does = "", "", ""
    for l in got.split("\n") + ["row "]:
        word, _, said = l.partition(" ")
        if word == "row":
            if does and row: seen.setdefault("what Return does there has no label", row)
            row, does = said, ""
        elif word in ("do", "ask", "start") and not does and row and before != "acted": does, before = said, "acted"
        elif word == "label": does = ""
        if word == "row": before = ""
        elif word in ("copy", "copy-secret", "paste", "open", "show", "go", "page", "settings", "large", "wallpaper", "copy-picture", "remind", "press"): before = "acted"
        if word == "open" and re.match(r"https?://[^?\s]*%(23|3F)", said): seen.setdefault("a `#` or `?` of an address was encoded, so the page is not found: `|raw`", l)
        if word not in ("row", "beside", "note", "section", "nothing", "say", "label", "about"): continue
        if re.search(r"&(amp|lt|gt|quot|#\d+|#x[0-9a-f]+|nbsp);|</?(b|i|em|strong|p|br|a|span|div)\b[^>]*>", said): seen.setdefault("HTML shows: `|plain` or `|unescape`", l)
        if word in ("beside", "note") and re.search(r"^\s*·|·\s*$|·\s*·", said): seen.setdefault("a dot stands alone: an empty part before or after it", l)
        if word in ("beside", "note", "row") and re.fullmatch(r"(null|undefined|none|nan|true|false)", said.strip().lower()): seen.setdefault("a value and no word", l)
        if word == "beside" and said and said == row: seen.setdefault("the same twice: row and beside", l)
        if word in ("nothing", "label", "say", "section") and re.search(r"[^.]\.$", said): seen.setdefault("ends with a dot", l)
        if word == "note" and len(said) < 70 and re.search(r"\w[,|]\s*$", said): seen.setdefault("ends in a separator: the part behind it is empty", l)
        if word in ("beside", "note") and (m := re.search(r"(?:^|· )1 ([a-z]{2,}s)(?= ·| [a-z]+$|$)", said)) and not m[1].endswith(("ss", "us", "is", "as")): seen.setdefault(f"“{m[0]}”: write it with `plural:`", l)
        if word in ("label", "section", "beside", "note") and re.search(r"(^|· )\{[a-z][\w.]*(\|[^{}]*)?\}( ·|$)", said): seen.setdefault("braces that nobody filled", l)
    for b in re.split(r"\n(?=row )", got):
        m = re.search(r"^icon (#[0-9a-f]{6})$", b, re.M)
        if m and b.startswith("row ") and m[1] not in b.lower().replace(m[0], "", 1) and not re.search(rf"(?mi)^do \w+ {m[1][1:]}\b", b) and not re.search(r"#[0-9a-f]{3,8}\b|rgb|hsl", b.replace(m[0], ""), re.I): seen.setdefault(f"a state is a dot: `icon dot {m[1]}`", b.split("\n")[0])
        if m := re.search(r"(?m)^icon dot (#[0-9a-f]{6})$", b, re.I):
            if re.search(rf"(?mi)^(row|beside|note|copy) .*{m[1]}\b", b): seen.setdefault("a color is shown whole, not as a dot: `icon #…` without `dot`", b.split("\n")[0])
        for l in b.split("\n"):
            word, _, said = l.partition(" ")
            # What is there to be copied is meant to look like that.
            if said and f"\ncopy {said}" in b: continue
            if word in ("row", "beside", "note") and re.search(r"\*\*[^*\s/][^*/]*\*\*|\[[^\]]+\]\(https?://", said): seen.setdefault("Markdown shows in a row: `|plain`", l)
            if word in ("beside", "note", "section") and re.search(r"(?<![-\w])20\d\d-\d\d-\d\d(?![-\w])", said) and "uch as" not in said: seen.setdefault("a date as a machine writes it: `|date`", l)
    # What somebody sees of each row, and what it does.
    rows = [b for b in re.split(r"\n(?=row )", got) if b.startswith("row ")]
    # Pictures tell rows apart, and so does a section.
    reads = [] if re.search(r"(?m)^(picture|tiles|section)\b", got) else ["\n".join(l for l in b.split("\n") if l.split(" ")[0] in ("row", "beside", "note")) for b in rows]
    for b in reads:
        if reads.count(b) > 2: seen.setdefault(f"{reads.count(b)} rows read the same: add what tells them apart, or list it once", b.replace("\n", " / "))
    m = re.match(r"row ((Search (on|in|the)) .*)", rows[0]) if typed and len(rows) > 2 else None
    if m and not any(r.startswith(f"row {m[2]} ") for r in rows[1:]): seen.setdefault("something is typed, and the first row is not an answer: put it below them", m[1])
    if not typed and len(rows) > 2 and re.match(r"row (Create|Add) (?!to )", rows[0]) and not re.match(r"row (Create|Add) ", rows[1]) and (does := first_action(rows[0])) and does[0] in ("do", "ask", "go") and first_action(rows[1])[:2] != does[:2]: seen.setdefault("one comes to see the list: put the row that makes a new one below it", rows[0].split("\n")[0])
    if len(rows) == 1 and re.match(r"row (Open|Show|View|Copy|Delete)\b", rows[0]) and re.search(r"(?m)^page .", rows[0]): seen.setdefault("a page behind a row is an action of that row, so nobody sees it: put all page lines first", rows[0].split("\n")[0])
    page = re.sub(r"(?ms)^page ```.*?^page ```\s*$|`[^`\n]*`", "", "\n".join(l for l in got.split("\n") if l.startswith("page")).replace("\\n", "\npage "))
    if m := re.search(r"</?(table|td|tr|details|summary)\b[^>]*>", page): seen.setdefault("HTML shows on the page: `|markdown`", m[0])
    if len(re.findall(r"(?m)^nothing ", got)) > 1: seen["`nothing` more than once: only the last one shows"] = re.findall(r"(?m)^nothing .*", got)[0]
    return [f"{k}\n      {v[:140]}" for k, v in seen.items()]


def first_action(row):
    """What Return does on a row, as words."""
    return next((l.split() for l in row.split("\n") if l.split(" ")[0] in ("do", "go", "ask", "open", "copy", "paste", "settings")), [])


def of_recipe(name, about):
    """What was wrong in the lines of one recipe after the other, and can be seen without running it."""
    out, blocks, lists, inside = [], [], [], None
    commands, filters, last = set(), set(), ""
    for l in about:
        word, _, said = l.strip().partition(" ")
        if word == "command":
            last = said.split(" ")[0]
            commands.add(last)
        elif word == "filter" and last: filters.add(last)
    for l in open(f"{HERE}/{name}/recipe.txt", encoding="utf-8").read().split("\n"):
        m = re.match(r"\[(.+)\]$", l.strip())
        if m and l.startswith("[data "): inside = lists; lists.append((m[1], []))
        elif m and inside is not lists: inside = blocks; blocks.append((m[1], []))
        elif m and inside is lists and re.match(r"(do )?([\w-]+)", m[1]) and re.match(r"(do )?([\w-]+)", m[1])[2] in commands: out.append(f"[{m[1]}] stands behind a list and so is a part of it: put it before the first [data …]")
        elif inside is not None and (inside is lists or (l.strip() and not l.strip().startswith("#"))): inside[-1][1].append(l if inside is lists else l.strip())
    for l in about:
        # The first word is what {filter} says, the rest is what a person reads.
        if l.startswith("filter ") and (l.startswith("filter  ") or len(l.split()) < 3): out.append(f"a filter is a value and then a title, such as `filter all All`: {l}")
    # Two `page` lines in a row are one paragraph: a bare `page` stands between them.
    mark = re.compile(r"(#|[-*+] |\||>|```|\d+\. |---|!\[|\{#|<|\{(rows?|table|line|list))")
    for n, b in blocks:
        seen_page = False
        above, fence, after, split = "", False, False, False
        for l in b:
            said = l[5:] if l.startswith("page ") else ""
            # An action ends the page, and a later `page` starts it over: only the last part is shown.
            first = l.split(" ")[0]
            if first in ("when", "else", "end", "each", "row", "use", "nothing"): after, seen_page = False, False
            elif said:
                if after and not split: out.append(f"`page {said[:30]}` follows an action, so the page before it is lost: put all page lines first"); split = True
                seen_page = True
            elif first in ("copy", "open", "do", "go", "paste", "ask", "label", "settings", "copy-secret"): after = after or seen_page
            if said.startswith("```"): fence = fence != (said.count("```") == 1)
            if said and above and not fence and not mark.match(said) and not mark.match(above) and not re.search(r"then:(- |\* |\| |> )", above + said) and not above.endswith("\\n"):
                out.append(f"`page {said[:30]}` runs on after the line above it: put a bare `page` between them"); break
            if said: above = "" if said.startswith("```") else said
            elif l == "page" or l.split(" ")[0] in ("row", "label", "copy", "open", "do", "go", "paste", "fetch"): above = ""
    # Bloodcast asks only what stands behind a `do` in a row or page: in a [do …] block nobody is asked.
    askers = set()
    for n, b in blocks:
        head = n.split(" ")
        if head[0] == "do": continue
        behind = ""
        for i, l in enumerate(b):
            word, _, said = l.partition(" ")
            if word in ("do", "ask"): behind = said.split(" ")[0]
            elif word == "question" and behind: askers.add(behind)
            elif word not in ("label", "kind", "choice", "start", "about", "link", "site", "when", "end", "question"): behind = ""
    if any(re.match(r"\s*page .*!\[[^\]]*\]\(", l) for _, b in blocks for l in b): out.append("a page draws no pictures: name the link, `[See the Picture](address)`")
    for n, b in blocks:
        head = n.split(" ")
        if head[0] == "do" and len(head) > 2 and any(l.startswith("question ") for l in b) and head[2] not in askers:
            out.append(f"the questions of [{n}] are never asked: put them behind the `do {head[2]}` in the row")
    # A button that reaches no [do …] of the command it stands in answers "This does nothing yet". `*` blocks are left out:
    # who leads there is not followed.
    named = {n: b for n, b in blocks}
    def buttons(command, block, deep=0):
        for l in block:
            word, _, said = l.partition(" ")
            first = said.split(" ")[0]
            if word == "use" and deep < 8: buttons(command, named.get(f"part {said}", []), deep + 1)
            elif word in ("do", "ask") and first and "{" not in first and not any(f"do {c}{w}" in named for c in (command, "*") for w in (f" {first}", "")):
                said = f"`{l[:40]}` in {command} reaches no [do …]"
                if said not in out: out.append(said)
    for n, b in blocks:
        head = n.split(" ")
        if head[0] not in ("part", "data", "do", "*"): buttons(head[0], b)
        elif head[0] == "do" and len(head) > 1 and head[1] != "*": buttons(head[1], b)
    for n, block in blocks:
        for line in block:
            if re.fullmatch(r"copy \{[\w.]*(?:password|secret|auth_code|token|passphrase|otp|api_key)\}", line, re.I):
                out.append(f"[{n}] puts a credential in clipboard history: use copy-secret for {line[5:]}")
    # GraphQL can return HTTP 200 and still reject a change.
    for n, block in blocks:
        for body, reply in zip(block, block[1:]):
            if re.match(r'body .*"query"\s*:\s*"\s*mutation\b', body) and re.match(r"say [A-Za-z]", reply):
                out.append(f"[{n}] says `{reply[:50]}` without checking the mutation: test errors or the returned data first")
    shared = "\n".join("\n".join(b) for n, b in blocks if n.startswith(("part ", "*")))
    quiet, last = set(), ""
    for l in about:
        word, _, said = l.strip().partition(" ")
        if word == "command": last = said.split(" ")[0]
        elif word == "quiet" and last: quiet.add(last)
    for c in commands:
        want = [f"do {c}", "do *"] if c in quiet else [c, "*"]
        if not any(n in want for n, _ in blocks): out.append(f"“{c}” does nothing: there is no [{want[0]}]")
    for c in filters:
        own = "\n".join("\n".join(b) for n, b in blocks if n.split(" ")[0] == c)
        if own and "filter" not in own + shared: out.append(f"“{c}” has filters in about.txt, and nothing in [{c}] reads {{filter}} (those before the first command belong to the first one)")
    for n, b in blocks:
        for i, l in enumerate(b):
            word = l.split(" ")[0]
            if word in ("header", "method", "body") and (not i or b[i - 1].split(" ")[0] not in ("fetch", "also", "header", "method", "body", "save", "into", "most", "good", "as", "failed")): out.append(f"does not stand right behind its `fetch`, so it is not sent: {l[:80]}")
            if word == "good" and not re.fullmatch(r"good for \S+ (minute|hour|day)s?", l): out.append(f"says for how long as in `good for 1 hour`: {l[:80]}")
            if re.match(r"open \"\{", l) or re.match(r"(copy|paste) \"\{", l) and l.count('"') % 2: out.append(f"a quotation mark too much: {l[:80]}")
    whole = "\n".join("\n".join(b) for n, b in blocks)
    for n, b in lists:
        full = [l for l in b if l.strip()]
        at = re.search(rf"(?m)^data {re.escape(n[5:])}\neach lines\n((?:(?!end$|each ).*\n)*)", whole + "\n")
        if at and full and not any("\t" in l or l.lstrip().startswith(("{", "[")) for l in full) and any(" " in l.strip() for l in full) and re.search(r"\{1[|}]", at[1]) and "{2" not in at[1]: out.append(f"[{n}] has no tabs, so {{1}} is only the first word: write {{.}}")
    # A filter that is none: the value just passes. The names come from the recipe program itself.
    for n, b in blocks:
        for l in b:
            for inner in in_braces(l):
                if inner.startswith(("secret:", "base64:", "bytes64:", "encode:", "hmac-", "sha1:", "sha256:", "sha512:", "md5:")): continue
                for step in steps_of(inner)[1:]:
                    word = step.split(":")[0].strip()
                    if word not in FILTERS: out.append(f"there is no filter `{word[:30]}`, the value just passes: {l[:90]}")
    # Words as Bloodcast writes them.
    small = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "from", "by", "as", "with", "per", "vs", "is", "it", "than", "via", "into", "but", "nor", "x", "off", "out", "up", "after", "until", "without", "upon", "over", "about", "then", "below", "above", "if", "when",
             "npm", "pnpm", "yarn", "dbt", "macOS", "iOS", "tmux", "vim", "curl", "git", "brew", "bun", "pip", "cargo", "npmx", "cdnjs", "expo", "localhost", "under", "before", "one"}
    for n, b in blocks:
        for l in b:
            word, _, said = l.partition(" ")
            if word == "label" and said and "{" not in said and not said.startswith("Copy ") and ". " not in said and any(w.islower() and w not in small and w.isalpha() and w not in called(name).split() for w in said.split()[1:]): out.append(f"a {word} is written Like This: {l[:80]}")
            if word in ("row", "beside", "note", "say", "nothing", "label", "page") and (m := re.search(r"\b([Cc]olour|[Ff]avourite|[Oo]rganisation|[Ll]icence)s?\b(?!_)", re.sub(r"\{[^{}]*\}|https?://\S+", "", said))): out.append(f"American English, as in the app: “{m[0]}” in {l[:70]}")
    # The launcher already sends the command. The first word of a button selects its action.
    names = {n for n, _ in blocks}
    for n, b in blocks:
        for line in b:
            m = re.match(r"(?:do|ask) ([\w-]+) ([\w-]+)(?: |$)", line)
            if not m or m[1] not in commands: continue
            cmd, action = m.groups()
            if any(f"do {c} {action}" in names for c in (cmd, "*")) and not any(f"do {c}" in names or f"do {c} {cmd}" in names for c in (cmd, "*")):
                out.append(f"[{n}] repeats the command in `{line[:60]}`: put {action} first after the button verb")
    # A block of `do` starts afresh: what another block set is not there.
    taken = {"value", "typed", "filter", "now", "set", "answer", "secret", "new", "nr", "home", "language", "clipboard", "selection", "front-app"}
    named = set(re.findall(r"(?m)^(?:let|set) (\w+)", "\n".join("\n".join(b) for n, b in blocks)))
    for n, b in blocks:
        if not n.startswith("do "): continue
        have = set(re.findall(r"(?m)^(?:let|set) (\w+)", shared + "\n" + "\n".join(b)))
        # Behind its first request a name may be a field of the answer.
        first = next((i for i, l in enumerate(b) if l.split(" ")[0] == "fetch"), len(b))
        end = next((i for i in range(first + 1, len(b)) if b[i].split(" ")[0] not in ("method", "header", "body", "save", "into", "most", "good", "as", "failed")), len(b))
        lost = sorted(set(re.findall(r"(?<!\$)\{=?([A-Za-z_]\w*)\}", "\n".join(b[:end]))) & named - have - taken)
        if lost: out.append(f"[{n}] uses {{{lost[0]}}}, which only another block sets: set it here too")
    # `then:` says its text instead of what was there.
    for n, b in blocks:
        for l in b:
            for m in re.finditer(r"\{([^{}|]+)((?:\|[^{}|]*)*)\|then:([^{}|]+)\}", l):
                if (m[3].endswith(" ") or m[3].strip() in ("min", "minutes", "%", "°C", "°", "km", "kg", "MB", "GB")) and f"{{{m[1]}" not in l[m.end():] and f"{{{m[1]}" not in l[:m.start()]: out.append(f"`then:` leaves out what was there, so write the braces once more without it: {l[:80]}")
    for n, b in blocks:
        for l in b:
            if re.search(r"map:[^{}]*\*=\*\}\{", l): out.append(f"`*=*` in a map writes a star, not what was there; write *={{the value}}: {l[:80]}")
    return out


def habits(name):
    """What reviews found in one recipe after the other."""
    out, lines = [], open(f"{HERE}/{name}/about.txt", encoding="utf-8").read().split("\n")
    live, sites, last, inside = set(), set(), "", ""
    recipe = open(f"{HERE}/{name}/recipe.txt", encoding="utf-8").read()
    declared = {l.split()[1] for l in lines if l.startswith("setting ")}
    # A setting that about.txt does not name can never be filled in. Only the lines that ask the program, not the data.
    asked = "\n".join(l for l in recipe.split("\n") if re.match(r"\s*(when|let|set|fetch|header|body|open|also)\b", l))
    for unknown in sorted(set(re.findall(r"\{(?:set\.|secret:)([A-Za-z_][\w-]*)[|}]|\bwhen !?set\.([\w-]+)", asked))):
        unknown = unknown[0] or unknown[1]
        if unknown not in declared: out.append(f"`set.{unknown}` is read, but about.txt has no `setting {unknown}`")
    for l in recipe.split("\n"):
        if re.match(r"\s*(body|fetch|header)\b", l) and '{"' not in l and not l.strip().startswith("body {"):
            depth = 0
            for c in l:
                depth += {"{": 1, "}": -1}.get(c, 0)
                if depth < 0: break
            if depth: out.append(f"a brace has no partner, so the request is not what was meant: {l.strip()[:80]}")
    for l in lines:
        word, _, said = l.strip().partition(" ")
        if word in ("command", "setting"): last, inside = said.split(" ")[0], word
        elif word == "live" and inside == "command": live.add(last)
        elif word == "kind" and said == "site": sites.add(last)
    block = ""
    for l in open(f"{HERE}/{name}/recipe.txt", encoding="utf-8"):
        m = re.match(r"\[([^\]]+)\]", l)
        if m: block = m[1].split(" ")[0] if not m[1].startswith(("do ", "data ")) and " " not in m[1] else ""
        elif block and "{typed" in l and not l.startswith("#") and block not in live: out.append(f"“{block}” uses what is typed, but has no `live` in about.txt, so it never gets it"); block = ""
        for x in re.findall(r"https://\{set\.([\w-]+)", l) + re.findall(r"\{set\.([\w-]+)\|replace:https?://", l):
            if x in sites: out.append(f"write {{set.{x}|site}}: a server at home speaks http")
    out += of_recipe(name, lines)
    path = f"{HERE}/{name}/try.txt"
    if os.path.exists(path):
        for l in open(path, encoding="utf-8"):
            if l.startswith("do ") and l.count("|") == 2: out.append(f"a column is missing, so this passes whatever it says (do COMMAND | VALUE | TYPED | WHAT): {l.strip()[:80]}")
    return out


# `section NAME` names the rows that follow. Written under its own row it heads the next one.
PROPS = {'beside','note','words','icon','picture','open','copy','copy-secret','paste','do','ask','label','page','go','show','with','question','confirm','large','wallpaper','copy-picture','remind','settings'}

def late(lines):
    """(line of the row, line of the section) for every heading that stands under the row it is meant for."""
    out, row = [], None
    for i, raw in enumerate(lines):
        w = raw.strip().split(' ')[0]
        if w == 'row': row = i
        elif w == 'section' and row is not None:
            for x in lines[i+1:]:
                n = x.strip().split(' ')[0]
                if n in ('when', 'let', 'set', 'else', '') or n.startswith('#'): continue
                if n in PROPS: out.append((row, i))
                break
        elif w in ('each', 'when', 'else', 'end', 'nothing', 'fetch', 'data') or raw.startswith('['): row = None
    return out


# A row shows one `note`: a second one takes the place of the first.
BREAK = re.compile(r"\s*(row|when|else|end|each|use)\b|\s*\[")


def rows(lines):
    """For every row the places of its own `note` lines: those not inside a `when` of their own."""
    found, here, pad = [], [], None
    for i, l in enumerate(lines):
        if BREAK.match(l):
            if len(here) > 1: found.append(here)
            here, pad = [], None
            if re.match(r"\s*row ", l): pad = len(l) - len(l.lstrip())
        elif pad is not None and re.match(" {%d}note " % pad, l): here.append(i)
    if len(here) > 1: found.append(here)
    return found


def twice(lines):
    return [lines[p[1]].strip() for p in rows(lines)]


def called(name):
    """What `name` is called, as somebody reads it."""
    try: return re.search(r"(?m)^name (.*)$", open(f"{HERE}/{name}/about.txt", encoding="utf-8").read())[1].strip().lower()
    except (OSError, TypeError): return ""


def check(name, fresh):
    # The questions in one file share state. A previous test run must not supply it.
    folder = f"{OUT}/{name}"
    os.makedirs(folder, exist_ok=True)
    # As it is installed: what belongs to it lies beside the folder that it writes to.
    for f in os.listdir(f"{HERE}/{name}"):
        if f != "try.txt" and os.path.isfile(f"{HERE}/{name}/{f}"): shutil.copy(f"{HERE}/{name}/{f}", f"{folder}/{f}")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".try-") as kept:
        # One that is only half written says so and stops nobody else.
        try: return check_questions(name, fresh, kept)
        except (OSError, ValueError, IndexError, KeyError) as why: return name, 0, [f"it cannot be tried: {type(why).__name__} {str(why)[:160]}"], 0


def check_questions(name, fresh, kept):
    _, bad = about(name)
    if same := [d for d in NAMES if d != name and NAMES[d] == called(name) != ""]: bad.append(f"{same[0]} is called the same: say in the name what is different here")
    if os.path.exists(f"{HERE}/{name}/recipe.txt"):
        for l in open(f"{HERE}/{name}/recipe.txt", encoding="utf-8"):
            if re.match(r"\s*(row|beside|note) .*\|clip:", l): bad.append(f"Bloodcast cuts what is too long by itself, `clip` cuts too early: {l.strip()[:80]}")
            if re.match(r"\s*page .*\|\s*:?---+:?\s*\||\s*(set|let) .*\|---\|", l): bad.append(f"`page` draws no tables, put the columns into a ``` block: {l.strip()[:80]}")
        if re.search(r"(?m)^ *else\n *row (Type|Paste) [^{\n]*\n(?: *(?:beside|icon|note) .*\n)* *end\n", open(f"{HERE}/{name}/recipe.txt", encoding="utf-8").read()):
            bad.append("a row that only says what to type offers Copy: write it as `nothing …`")
        for part in re.split(r"^\[", open(f"{HERE}/{name}/recipe.txt", encoding="utf-8").read(), flags=re.M):
            if len(re.findall(r"random\([^,()]+, [^,()]+\)", part)) > 1: bad.append("two `random(a, b)` share a die and say the same: give each a third number, `random(a, b, 2)`")
        whole, under = open(f"{HERE}/{name}/recipe.txt", encoding="utf-8").read(), []
        for l in whole.split("\n") if re.search(r"\{typed, *(clipboard|selection)", whole) else []:
            word = l.strip()
            if word.startswith(("when ", "each ")): under.append(word)
            elif word == "else" and under: under[-1] = "else"
            elif word == "end" and under: under.pop()
            elif word.startswith("["): under = []
            elif re.match(r"do [a-z-]+( \d+)? \{typed[^}]*\}$", word) and "when typed" not in under:
                bad.append(f"with nothing typed this line and its label are left out, so the clipboard has no action: {word}")
    if os.path.exists(f"{HERE}/{name}/recipe.txt"): bad += habits(name)
    if os.path.exists(recipe := f"{HERE}/{name}/recipe.txt"):
        written = open(recipe, encoding="utf-8").read().split("\n")
        for row, at in late(written)[:3]: bad.append(f"`section` heads the rows that follow: put it above its row, not under it: {written[row].strip()[:50]} / {written[at].strip()[:50]}")
        for line in twice(written)[:3]: bad.append(f"a row shows one `note`, so this one hides the one above: one line with ` · ` between: {line[:60]}")
    notes = open(path, encoding="utf-8").read() if os.path.exists(path := f"{HERE}/{name}/try.txt") else ""
    looks, html, dates, marks = [], *(f"# {word} meant" in notes for word in ("html is", "dates are", "markdown is"))
    path, n, slow = f"{HERE}/{name}/try.txt", 0, 0
    if not os.path.exists(program(name)): return name, 0, bad + ["it is not built, or Bloodcast is not in Applications"], 0
    facts, came = [], []
    for line in open(path, encoding="utf-8") if os.path.exists(path) else []:
        line = line.rstrip("\n")
        if not line.strip() or line.startswith("#"): continue
        if line.startswith("@"):
            said = line[1:].strip()
            if not said: facts, came = [], []
            elif said.startswith("came "): came.append(unwritten(said[5:]))
            else: facts.append(said)
            continue
        command, value, typed, want = (t.strip() for t in (line.split("|", 3) + ["", "", ""])[:4])
        does, command = command.startswith("do "), command.strip().removeprefix("do ").strip()
        got, took = ask(name, ["do", command, unwritten(value)] if does else ["rows", command, unwritten(value), typed], list(facts), came, fresh, kept)
        n, slow, came = n + 1, max(slow, took), []
        looks += [x for x in style(got, typed) if x.split("\n")[0] not in {y.split("\n")[0] for y in looks}] if not does else []
        there = want.lstrip("!") in got
        if want.startswith("nothing ") and re.search(r"(?m)^row ", got): bad.append(f"“{command} {value} {typed}” has rows, so “{want}” never shows")
        if got.startswith("!") or there == want.startswith("!"): bad.append(f"“{command} {value} {typed}” {'must not' if want.startswith('!') else 'should'} have “{want.lstrip('!')}”:\n      " + "\n      ".join(got[:500].split("\n")[:8]) + "".join(f"\n      no answer by hand for {m}" for m in dict.fromkeys(MISSING.get(name, []))))
    bad += [x for x in looks if not (html and x.startswith("HTML")) and not (dates and x.startswith("a date as a machine")) and not (marks and x.startswith("Markdown shows"))] + sorted(STORED.get(name, ()))
    if left := UNCOMMITTED.get(name): bad.append(f"{len(left)} answers by hand are not committed, so this fails in a new checkout: {name}/{left[0]}")
    if n < 3: bad.append(f"try.txt asks only {n} questions")
    return name, n, bad, slow


NAMES = {d: called(d) for d in os.listdir(HERE)}
UNCOMMITTED = uncommitted()


def main():
    args = sys.argv[1:]
    if args[:1] == ["--show"]:
        name, command, value, typed = (args[1:] + ["", "", ""])[:4]
        os.makedirs(f"{OUT}/{name}", exist_ok=True)
        if os.path.exists(f"{HERE}/{name}/recipe.txt"): shutil.copy(f"{HERE}/{name}/recipe.txt", f"{OUT}/{name}/recipe.txt")
        got, took = ask(name, ["rows", command, value, typed], [], [])
        print(got, f"({took * 1000:.0f} ms)")
        return 0
    fresh = "--fresh" in args
    names = [a for a in args if not a.startswith("--")] or sorted(d for d in os.listdir(HERE) if os.path.exists(f"{HERE}/{d}/about.txt"))
    total = wrong = 0
    with ThreadPoolExecutor(4) as pool:
        for name, n, bad, slow in pool.map(lambda x: check(x, fresh), names):
            total += n
            wrong += len(bad)
            print(f"{'WRONG' if bad else 'ok   '} {name}: {n} questions, {slow * 1000:.0f} ms at most")
            for b in bad: print(f"   {b}")
    print(f"{len(names)} extensions, {total} questions, {wrong} wrong")
    return wrong > 0


sys.exit(main())
