# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Seed missing container data without replacing saved user configuration."""

import os
import shutil
from pathlib import Path

from tg_signer.proxy import initialize_proxy
from tg_signer.runtime_schedule import (
    DEFAULT_INTERVAL_SETTINGS,
    runtime_settings_path,
    save_interval_settings,
)

TASK = "chatuserfl_hourly"
TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "runtime-config/signs"
    / TASK
    / "config.json"
)


def initialize_data(workdir: Path) -> None:
    workdir = Path(workdir)
    initialize_proxy(workdir)
    config = workdir / "signs" / TASK / "config.json"
    if not config.exists():
        config.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEMPLATE, config)
        if not runtime_settings_path(workdir, TASK).exists():
            save_interval_settings(workdir, TASK, DEFAULT_INTERVAL_SETTINGS)


if __name__ == "__main__":
    directory = Path(os.environ.get("TG_SIGNER_WORKDIR", "/data"))
    initialize_data(directory)
    print(f"Initialized missing proxy and hourly task files in {directory}")
