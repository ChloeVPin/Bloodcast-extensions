# Contributing

New extensions and repairs are welcome. If an extension does not work, please [open an issue](https://github.com/ChloeVPin/Bloodcast-extensions/issues/new/choose).

## An extension

Make a folder in `extensions/`, named in small letters, digits and `-`. It holds:

| File | What it is |
| --- | --- |
| `about.txt` | Its name, its commands, and what it may use. [All lines](https://github.com/ChloeVPin/Bloodcast/blob/main/docs/extensions.md) |
| `recipe.txt` | What it does, in [a few lines](https://github.com/ChloeVPin/Bloodcast/blob/main/docs/recipes.md). Take this if you can |
| `package.blood` and `src/` | A program instead, for what a recipe can't do. `kit/` helps with it |
| `license.txt` | The terms, with your name |
| `try.txt` | Questions to it, and what has to come back |
| `try/` | Answers of the service for `try.txt`, so that a test needs no key |

Behind `by` in `about.txt` stands your own name, and `kind` is one of these:

| Kind | For |
| --- | --- |
| `apps` | The computer, and apps on it |
| `work` | Tasks, notes, calendars, mail and people |
| `web` | Sites, links, bookmarks, searching, domains |
| `ai` | Asking a model, and models themselves |
| `text` | Writing, translating, dictionaries |
| `design` | Colors, icons, fonts, pictures |
| `media` | Music, films, videos, books |
| `files` | Files and where they are kept |
| `news` | What is new, and feeds |
| `money` | Banks, prices, companies |
| `travel` | Trains, flights, maps, weather |
| `everyday` | Home, health, food, shopping, parcels |
| `fun` | Games and sports |
| `knowledge` | To look up and to learn |
| `tools` | Numbers, times, units, made-up data |
| `code` | For developers |

- **Ask for little.** Name the one site it needs, not every site. An extension that wants more than it uses is not taken.
- **No keys, no names of real people, no private addresses,** also not in `try/`.
- **Only what you may share.** Don't copy code, texts or pictures whose license doesn't allow it.
- **A change needs a higher `version`,** or nobody who has the extension gets the new one.

## Before you send it

```sh
tools/market.py check my-extension
tools/market.py index
```

The first says what is missing, the second puts it on the list in `docs/extensions.md`. On a Mac with Bloodcast in Applications, this asks what is in `try.txt`:

```sh
tools/try.py my-extension
```

A program needs [Blood](https://github.com/anomalyco/blood) 0.0.23. This builds it into `out/`, and runs its tests:

```sh
tools/build.sh my-extension
tools/build.sh test my-extension
```

To see it in Bloodcast, copy the folder to `~/.bloodcast/extensions/`, with the program in it as `run` if it has one.

## After you sent it

GitHub runs the same checks. Then a person reads the extension: what it asks for, where it sends something, and whether it does what it says. Once it is merged it comes with the next [publishing](docs/publishing.md).
