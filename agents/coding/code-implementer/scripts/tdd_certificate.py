#!/usr/bin/env python3
"""Seal a red-then-green TDD cycle into an in-toto Statement v1 certificate.

`certify --phase red` runs the test command in `--cwd`, records the base
commit, the sorted subject rows and the assertion block rooted at the
repository with its SHA-256. `certify --phase green` keeps the red observation
and the base commit, recomputes the subject rows and fills the green counts
from the closed summary table of the four runner families. `verify` rebuilds
the base tree in a temporary directory and replays the red and the green
observations and every subject digest.

The limit: the certificate is process evidence and not a quality predictor. It
computes no score, carries no timestamp and no host, and signs nothing; the
ESEM study behind the distinction is at
https://dl.acm.org/doi/10.1145/2652524.2652526.

Exit codes: 0 ok, 1 an evidence refusal or the first mismatch, 2 an input or
environment error (a repository or path the caller must fix, a certificate
that cannot be read, a command that cannot be spawned).

Usage:
  agents/coding/code-implementer/scripts/tdd_certificate.py certify --phase red|green --repo DIR --command CMD --test-file PATH --test-id NAME --certificate FILE [--cwd PATH]
  agents/coding/code-implementer/scripts/tdd_certificate.py verify --certificate FILE --repo DIR
"""

import argparse
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
