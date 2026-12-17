"""The PyPI page is README.md with its images given full URLs: the README uses relative paths (docs/axes.png) so it
renders in an editor and on GitHub, but PyPI can't resolve a relative path. Everything else is in pyproject.toml."""
import re
from pathlib import Path

from setuptools import setup

RAW = "https://raw.githubusercontent.com/tarsio-official/Tarsio-SDK/main/python/"


def pypi_readme() -> str:
    text = Path(__file__).with_name("README.md").read_text(encoding="utf-8")
    return re.sub(r"(!\[[^\]]*\]\()(?!https?://)([^)\s]+\))", lambda m: m.group(1) + RAW + m.group(2), text)


setup(long_description=pypi_readme(), long_description_content_type="text/markdown")
