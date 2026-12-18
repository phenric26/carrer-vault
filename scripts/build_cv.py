#!/usr/bin/env python3
"""Backwards-compatible wrapper around `cv-vault build`."""

from __future__ import annotations

import sys

from career_vault.cli import main


if __name__ == "__main__":
    raise SystemExit(main(["build", *sys.argv[1:]]))
