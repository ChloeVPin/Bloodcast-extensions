# Security

Please report vulnerabilities privately, through [GitHub's advisory page](https://github.com/ChloeVPin/Bloodcast-extensions/security/advisories/new), not in a public issue. That is also the place for an extension that does something it should not.

Something wrong in Bloodcast itself belongs on [its own page](https://github.com/ChloeVPin/Bloodcast/security/advisories/new).

## What protects you

- An extension is locked in. It reaches the sites, folders, apps and tools that its `about.txt` names, and Bloodcast shows them before it is installed. A tool or an app named there without `locked` can do what you can, and the marketplace says so.
- The list of extensions is signed with a key that is not on GitHub. Bloodcast takes no other list, and no older one than it has seen.
- Every download is checked against the SHA-256 in that list.

How that works is in [Publishing](docs/publishing.md).
