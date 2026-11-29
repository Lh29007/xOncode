"""Launcher: runs the package from the repository it lives in, without install.

Called as `python3 bin/xoncode.py ...` by the wrappers, so no shebang and no
/usr/bin/env is needed (Termux does not always provide them).
"""

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, HERE)

from xoncode.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
