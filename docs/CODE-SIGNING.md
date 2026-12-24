# Code signing policy

**Status: releases are not signed for Windows yet.** The build is being prepared for an application to [SignPath Foundation](https://signpath.org/), which signs open source projects free of charge. Until a release says otherwise, SmartScreen may warn about an unknown publisher.

## What protects a download today

Every release has `SHA256SUMS.txt` with the hashes of its files, and `SHA256SUMS.txt.sig`, an Ed25519 signature of that list. Rainy Studio checks both before it uses an update. To check a file yourself, run this and compare the result with the line in `SHA256SUMS.txt`:

```powershell
Get-FileHash .\RainyStudio-VERSION-setup.exe
```

## What will be signed

- `RainyStudio.exe`, both the installed and the portable one, and the installer. Nothing else gets our signature: the Python and Qt libraries inside keep those of their authors, if they have any.
- Only files that [the release workflow](../.github/workflows/release.yml) built on GitHub from a version tag in this repository. Files built on a personal computer are never sent for signing.
- Every signing request is approved by hand.

The keyboard firmware add-on is part of the source code. Wobkey's factory firmware is neither in this repository nor in the signed files.

## Team

- Author, reviewer and approver: [GODIS00](https://github.com/GODIS00)

Changes proposed by anybody else are reviewed by the author before they are merged.

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

It goes online in these cases only:

- **Update check.** Asks GitHub for the list of releases when you press the button, or once a day if you switch that on. It is off by default. [GitHub's privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) applies.
- **Links and macros.** A link you click or a macro you made can open a website in your browser.

## Report a problem

If a file claims to be Rainy Studio and looks wrong, open an [issue](https://github.com/GODIS00/RainyStudio/issues) with its name, its hash and where you got it.
