# Contributing to the Tarsio SDK

Thank you for helping improve the SDK. Bug fixes, documentation, examples and integrations are all welcome. This page
covers the one form you sign first, what fits the SDK, and how to make a change.

## Sign the Contributor License Agreement first

Every contribution needs a signed
[Contributor License Agreement](https://github.com/tarsio-official/Tarsio-SDK/blob/main/CLA.md) (CLA). The first time
you open a pull request, a bot asks for your full name, country and email, and for you to sign with your GitHub
account. It takes a minute and covers all your later pull requests. We can't accept a contribution until it's signed.

What it means for you:

- **You keep the copyright** in your work, and can use it however you like.
- **Principle Semiconductor Hong Kong Limited may use, change and license your contribution:** under the SDK's MIT No
  Claude license (MITNC-1.0) today, and under a different license if we change it later.
- **Released versions keep their license.** Versions before 0.2.0 were released under the MIT license and stay under it for everyone who has a copy. A later license change would also apply only to later versions.

**If you write code for an employer or a university,** they may own what you write (many employment contracts and
university policies say so). Check with them before you sign. If they need to sign for you, email
tarsio.tech@outlook.com for our Corporate CLA.

## What fits the SDK

The SDK reads what the device sends: fingertip poses, the hand's orientation and per-finger status, plus the controls
the README documents, such as re-zero and idle. The device computes the poses itself.

Welcome:

- Bug fixes, ideally with a test that fails before the fix.
- Clearer documentation, docstrings and examples.
- Integrations built on the public API: game engines, robotics frameworks, analysis and plotting tools.
- Better support for an operating system or a Python version.

Out of scope (we'll close these):

- Anything the device doesn't send, such as raw sensor data, calibration data, or how the device computes its poses.
  The SDK can't get at these.
- New device commands or changes to the wire format. The SDK follows what the device supports.

Before a large change, open an issue or email us to agree on the approach, so your time isn't wasted.

## Making a change

1. Fork the repository and branch from `main`.
2. Work in the `python/` folder. Install the SDK in editable mode: `python -m pip install -e .`
3. Run the tests (no device needed): `python -m unittest discover -s tests`. They run against a scripted device, so
   you can test most changes without hardware. Add a test for what you change.
4. If you change the public API, update its docstrings (they generate the
   [API reference](https://tarsio-official.github.io/Tarsio-SDK/api/)) and the README.
5. Keep it working on Python 3.9 and later, on Windows, macOS and Linux. The only dependency is `pyserial`; ask before
   adding another.
6. If you tried the change on a device, say so in the pull request, along with your operating system.

Match the style of the code around your change: type hints, docstrings on public functions and classes, and American
English in documentation and messages.

## Pull requests

- Keep each pull request to one change, and explain what it does and why.
- A maintainer reviews every pull request. We may ask for changes, or decline one that doesn't fit the SDK.
- We may apply your change as our own commit, crediting you with a `Co-authored-by:` line, instead of merging the pull
  request directly. Either way, you're credited.

## Reporting a bug

Please include:

- the SDK version (`pip show tarsio-sdk`), your Python version and operating system;
- the device's firmware and build, from `tarsio info` (you can leave the serial number out of a public issue);
- the code you ran and the full error message.

## Reporting a security problem

Don't open a public issue. Email tarsio.tech@outlook.com with "Security" in the subject, and we'll reply there.

## License

The SDK is released under the [MIT No Claude license (MITNC-1.0)](LICENSE). By contributing, you license your contribution to Principle Semiconductor Hong Kong Limited under the [CLA](https://github.com/tarsio-official/Tarsio-SDK/blob/main/CLA.md).
