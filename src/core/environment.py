"""Plain language:
    Read optional local settings for naming and narrative generation.

Technical role:
    Load simple key-value lines relative to the repository, keeping existing
    environment values.
"""

import os

from src.core.paths import REPOSITORY_ROOT


def load_local_env_file(filename=".env.local"):
    """Loads simple KEY=VALUE pairs from a local-only env file."""
    env_path = REPOSITORY_ROOT / filename
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
