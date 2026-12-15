# Pre-CI Kaggle

This package is the isolated, policy-gated Kaggle pre-CI path. The full
canonical battery remains under `scripts/kaggle/`.

The generic `conftest_snippet.py` from the source archive is intentionally not
installed. This repository's `tests/conftest.py` already isolates temporary
files and SQLite databases, and installs the SQLite audit boundary before test
collection. The Kaggle runner must use that project fixture unchanged.

See [SETUP.md](SETUP.md) for prerequisites, PowerShell/Linux commands, upload
privacy, and the separation between Kaggle execution and GitHub push/merge.
