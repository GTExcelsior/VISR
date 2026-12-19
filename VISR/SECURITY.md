# Security policy

VISR runs on players' PCs next to their game, so security problems matter. Examples:
- something that lets a web page, a build guide, an item or an update file make VISR read or write files it shouldn't,
- leak data,
- or act in the game without a key press.

**Please report privately**, not in a public issue. Use GitHub's **Report a vulnerability** button on this repository's *Security* tab (private vulnerability reporting). Include:
- what an attacker controls (a guide page, an item text, a PoB save, an update zip, …),
- the steps to reproduce,
- what happens,
- your VISR build (tray tooltip or `build_info.json`) and OS.

The maintainer aims to reply within a week. Fixes ship as a new build, and the changelog credits the reporter unless you'd rather stay anonymous.

For how VISR is designed to limit what it can do, see [docs/privacy-and-security.md](docs/privacy-and-security.md).
