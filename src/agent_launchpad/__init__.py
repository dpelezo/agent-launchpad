"""agent-launchpad: an eval-first agent starter."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("agent-launchpad")
except PackageNotFoundError:  # run from a checkout, not installed
    __version__ = "0.0.0+checkout"
