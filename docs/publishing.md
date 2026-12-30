# Publishing

Bloodcast reads the marketplace from `https://chloevpin.github.io/Bloodcast-extensions`, which GitHub Pages serves. It gets there in three steps.

1. **GitHub builds.** Every push to `main` starts [Build](../.github/workflows/build.yml). It builds the programs for the four systems, and writes `list.txt`: every extension, with the SHA-256 of its files.
2. **A Mac signs.** `tools/publish.sh` fetches that list, compares it with the checkout, shows what is new, and asks. Then it signs the list. The key is in the keychain of one Mac and nowhere else, so nobody can publish with GitHub alone.
3. **GitHub publishes.** [Publish](../.github/workflows/publish.yml) checks the signature, and that the list is not older than the one online. Then it puts everything online.

```sh
git pull
tools/publish.sh
```

It takes the last build of the commit that is checked out, so let that finish first.

## What is online

| File | What it is |
| --- | --- |
| `signed.txt` | The list below a line with its signature. This is what Bloodcast reads |
| `list.txt` | The list alone |
| `recipes/NAME/SHA-256/recipe.txt` | An extension without a program |
| `SYSTEM/NAME/SHA-256` | A program, for `macos-arm64`, `macos-x64`, `linux-x64` or `linux-arm64` |

A file is named after what is in it, so it never changes. The files of the list before stay for one more time, for those whose list is not fresh.

## To take an extension away

Delete its folder, run `tools/market.py index`, push, and publish. Bloodcast then no longer offers it. Those who installed it keep it.

## The key

`tools/sign.py --public` prints the public half, which is `MARKET_KEY` in Bloodcast and `PUBLIC` in `tools/sign.py`. If the secret half is lost, a new one needs a new version of Bloodcast. So keep a copy in a password manager: `tools/sign.py --copy` puts it on the clipboard for two minutes, and `tools/sign.py --restore` puts it into the keychain of another Mac. The Passwords app does not show it, Keychain Access does.

## On your own computer

```sh
tools/build.sh
tools/market.py make market
tools/market.py seal market "$(tools/sign.py market/list.txt)"
```

Started with `BLOODCAST_MARKET=/path/to/market`, Bloodcast reads this folder instead. It needs the key, too.
