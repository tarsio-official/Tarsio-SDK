# Tarsio SDK

Read live hand tracking from a Tarsio device, such as the Tarsio TS1, in your own code: where each fingertip is, how
it is turned, how the whole hand is turned, and a status for every finger. The device computes every pose itself and
sends the results over USB-C.

| Folder | What it holds |
|---|---|
| [`python/`](python/) | The Python SDK, `tarsio-sdk`: live poses, re-zero, sleep, recording to files and two hands at once. Python 3.9+ on Windows, macOS and Linux. Start with its [README](python/README.md). |

```bash
pip install tarsio-sdk
```

The package is `tarsio-sdk`; your code imports it as `tarsio`. Don't `pip install tarsio`: that name belongs to an
unrelated project. The [Python README](python/README.md#install) installs it into its own environment, step by step.

**Documentation:** <https://tarsio-official.github.io/Tarsio-SDK/> (guides and the full API reference).

## License

The SDK is released under the [MIT license](LICENSE).

## Contributing

Bug fixes, documentation, examples and integrations are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: every
contribution needs a signed [Contributor License Agreement](CLA.md).

## Citing

GitHub's **"Cite this repository"** button (from [CITATION.cff](CITATION.cff)) gives APA and BibTeX.
