#!/usr/bin/env python3
"""Signs a list with the key of the marketplace, which is in the keychain of one Mac and nowhere else.

    tools/sign.py LIST        print the signature
    tools/sign.py --public    print the public key, which is PUBLIC below and MARKET_KEY in Bloodcast
    tools/sign.py --copy      put the secret half on the clipboard for two minutes, to keep it in a password manager
    tools/sign.py --restore   ask for that copy and put it into the keychain, on a new Mac
    tools/sign.py --new       make the key, once. With another one, every Bloodcast that is out there refuses the list

Ed25519, as RFC 8032 has it. Slow, and enough for one list. `right` checks a signature, for tools/market.py.
"""
import getpass
import hashlib
import re
import secrets
import subprocess
import sys

ITEM = ("-s", "Bloodcast marketplace", "-a", "signing key")
P, L = 2**255 - 19, 2**252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, -1, P) % P
# What everybody may know of the key. Bloodcast has it as MARKET_KEY, in src/commands/market.blood.
PUBLIC = "442b527aef6ad49c5ca82a6ee8b71af55147c7e8f4ec7de340e0c89d35a4ee0e"


def add(p, q):
    a, b = (p[1] - p[0]) * (q[1] - q[0]) % P, (p[1] + p[0]) * (q[1] + q[0]) % P
    c, d = 2 * p[3] * q[3] * D % P, 2 * p[2] * q[2] % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % P, g * h % P, f * g % P, e * h % P


def times(n, p):
    out = (0, 1, 1, 0)
    while n:
        if n & 1:
            out = add(out, p)
        p, n = add(p, p), n >> 1
    return out


def packed(p):
    z = pow(p[2], -1, P)
    x, y = p[0] * z % P, p[1] * z % P
    return (y | (x & 1) << 255).to_bytes(32, "little")


def point(y, odd):
    """The point at the height `y`. There are two, and `odd` says which."""
    square = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
    x = pow(square, (P + 3) // 8, P)
    if (x * x - square) % P:
        x = x * pow(2, (P - 1) // 4, P) % P
    if (x * x - square) % P:
        raise ValueError("no point has this height")
    x = P - x if x & 1 != odd else x
    return x, y, 1, x * y % P


BASE = point(4 * pow(5, -1, P) % P, 0)


def number(*parts):
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little") % L


def signature(seed, text):
    """The public key of `seed`, and what it says to `text`."""
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little") & (1 << 254) - 8 | 1 << 254
    public = packed(times(a, BASE))
    r = number(h[32:], text)
    head = packed(times(r, BASE))
    return public, head + ((r + number(head, public, text) * a) % L).to_bytes(32, "little")


def right(said, text, public=PUBLIC):
    """Whether `said` is the signature of `text`, in 128 hex digits, by the key whose public half is `public`."""
    if not re.fullmatch("[0-9a-f]{128}", said):
        return False
    said, public = bytes.fromhex(said), bytes.fromhex(public)
    n, height = int.from_bytes(said[32:], "little"), int.from_bytes(public, "little")
    x, y, z, t = point(height & (1 << 255) - 1, height >> 255)
    # The key turned around, to take it away.
    away = times(number(said[:32], public, text), (P - x, y, z, P - t))
    return n < L and packed(add(times(n, BASE), away)) == said[:32]


def key():
    """The secret half, or nothing where it is not kept."""
    told = subprocess.run(["security", "find-generic-password", *ITEM, "-w"], capture_output=True, text=True)
    return bytes.fromhex(told.stdout.strip()) if told.returncode == 0 else b""


def keep(seed):
    # Through a pipe: what stands in a command can be seen by every program.
    line = " ".join(f'"{word}"' for word in ("add-generic-password", *ITEM, "-w", seed))
    subprocess.run(["security", "-i"], input=line + "\n", text=True, check=True, stdout=subprocess.DEVNULL)


def new():
    if key():
        sys.exit("sign.py: there is a key already, and it stays")
    keep(secrets.token_hex(32))


# Marked as a secret, so that no clipboard history keeps it, and taken away again unless something else was copied meanwhile.
COPY = """
ObjC.import("AppKit")
const text = $.NSString.alloc.initWithDataEncoding($.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile, $.NSUTF8StringEncoding)
const board = $.NSPasteboard.generalPasteboard
board.clearContents
board.setStringForType(text, "public.utf8-plain-text")
board.setStringForType("", "org.nspasteboard.ConcealedType")
const mine = board.changeCount
delay(SECONDS)
if (board.changeCount == mine) board.clearContents
"""


def copy(seed):
    print("The key is on the clipboard for two minutes. Paste it into your password manager now, and leave this open.", flush=True)
    subprocess.run(["osascript", "-l", "JavaScript", "-e", COPY.replace("SECONDS", "120")], input=seed.hex(), text=True, check=True, stdout=subprocess.DEVNULL)
    print("It is gone from the clipboard. You can close this.")


def restore():
    if key():
        sys.exit("sign.py: there is a key already, and it stays")
    seed = getpass.getpass("Paste the key, then press Return. It does not show: ").strip()
    if not re.fullmatch("[0-9a-f]{64}", seed) or signature(bytes.fromhex(seed), b"")[0].hex() != PUBLIC:
        sys.exit("sign.py: that is not the key of the marketplace")
    keep(seed)
    print("The key is back")


def main(args):
    if args == ["--new"]:
        new()
    if args == ["--restore"]:
        return restore()
    seed = key()
    if len(args) != 1:
        sys.exit(__doc__)
    if len(seed) != 32:
        sys.exit("sign.py: the key of the marketplace is not in the keychain of this computer")
    if args[0] == "--copy":
        copy(seed)
    elif args[0] in ("--new", "--public"):
        print(signature(seed, b"")[0].hex())
    else:
        print(signature(seed, open(args[0], "rb").read())[1].hex())


if __name__ == "__main__":
    main(sys.argv[1:])
