"""The ``cm`` command-line interface for CallModal (specs/26 §4), built on the ``callmodal`` SDK."""

from importlib.metadata import version

__version__ = version("callmodal-cli")

__all__ = ["__version__"]
