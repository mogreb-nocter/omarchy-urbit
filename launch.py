#!/usr/bin/env python3
"""Open a ship app with Chromium's GPU rendering off.

Works around scrambled tiles on Intel Panther Lake (Arc B390, xe driver).
Kept outside the files Omabit pins, so the saved sign-in is unaffected.
To undo: point launch() in UrbitApps.qml back at root.script.
"""
import os
import subprocess
import sys

FLAG = '--disable-gpu'
_spawn, _Popen = os.posix_spawn, subprocess.Popen


def software(argv):
    """Add FLAG to a Chromium app-window command; leave anything else alone."""
    if (isinstance(argv, (list, tuple)) and FLAG not in argv
            and any(str(arg).startswith('--app=') for arg in argv)):
        return [*argv, FLAG]
    return argv


def spawn(path, argv, env, **kwargs):
    return _spawn(path, software(argv), env, **kwargs)


class Popen(_Popen):
    def __init__(self, args, *rest, **kwargs):
        super().__init__(software(args), *rest, **kwargs)


if __name__ == '__main__':
    os.posix_spawn, subprocess.Popen = spawn, Popen
    import urbit_layer
    sys.exit(urbit_layer.main())
