"""sift: explore JSON and logfmt logs in your terminal."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("sift-logs")  # the one source of truth is pyproject.toml
except PackageNotFoundError:  # pragma: no cover - running from a source tree that isn't installed
    __version__ = "0+unknown"
