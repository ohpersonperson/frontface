#!/usr/bin/env python3
"""Thin wrapper over the installed memdate CLI (``memdate.__main__``).

Kept so the repo's worked examples still run from a checkout::

    PYTHONPATH=src python3 examples/run_local.py --root /tmp/memo init

Strangers with a PyPI install should use the ``memdate`` command
directly — same flags, no PYTHONPATH needed.
"""

from __future__ import annotations

from memdate.__main__ import main

if __name__ == "__main__":
    main()
