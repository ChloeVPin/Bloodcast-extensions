<img src="assets/icon.png" alt="Bloodcast" width="80">

# Extensions for Bloodcast

The marketplace of [Bloodcast](https://github.com/ChloeVPin/Bloodcast), a launcher for macOS and Linux. Each extension is a folder here with a few lines of text that say what it does and what it may use. A few are small programs written in [Blood](https://github.com/anomalyco/blood).

## Install

You need Bloodcast 0.1.5 or later. Type `marketplace` in it, choose an extension and press Return. Before one with permissions is installed, you see what it wants to use.

## Usage

This is all that [Lobsters](extensions/lobsters) does, besides its name and the one site it may reach:

```
[search]
fetch https://lobste.rs/{filter|or:hottest}.json
each .
  row {title}
  beside {url|after://|before:/|replace:www.=|or:text}
  note {score|plural:point/points} · {comment_count|plural:comment/comments}
  words {tags|list} {submitter_user}
  open {url, comments_url}
  label Read
  open {comments_url}
  label Open Comments
  copy {url, comments_url}
  label Copy Link
end
```

## Documentation

[All extensions](docs/extensions.md) · [Make your own](https://github.com/ChloeVPin/Bloodcast/blob/main/docs/extensions.md) · [Publishing](docs/publishing.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## License

[MIT](LICENSE) for the tools and the kit. Each extension has its own license beside it, in `license.txt`. Names and brands of services belong to their owners, who have nothing to do with this.
