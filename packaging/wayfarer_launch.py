"""Entry script for the frozen build.

``wayfarer/__main__.py`` cannot be used for this: PyInstaller runs its entry script as
a top-level module, and that file reaches its code through relative imports, which
only resolve inside a package. This does the same job from the outside.
"""

from __future__ import annotations

import sys

from wayfarer.app import run

if __name__ == "__main__":
    sys.exit(run())
