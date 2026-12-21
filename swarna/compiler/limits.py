"""Read resource limits from the environment.

Limits are reliability controls, not a security sandbox. They stop runaway
programs early enough to produce a diagnostic instead of exhausting the host.
"""

import os

# Default ceiling for eagerly allocated `range(...)` lists. Callers can raise or
# lower it per engine or through `SWARNA_MAX_RANGE_SIZE` / `--max-range-size`.
DEFAULT_MAX_RANGE_SIZE = 1_000_000


def limit_from_env(name: str) -> int | None:
    """Return a positive integer from ``name``, or ``None`` when unset."""

    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(
            f"{name} must be a whole number, got {raw!r}"
        ) from None
    if value < 1:
        raise ValueError(f"{name} must be at least 1, got {value}")
    return value
