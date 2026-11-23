"""Utilities for safely archiving files after invoice processing succeeds."""

from __future__ import annotations

import shutil
from pathlib import Path


def archive_processed_file(file_path: str | Path, processed_dir: str | Path) -> Path:
    """Move a processed invoice (and its optional metadata sidecar) to processed_dir.

    Existing files are never overwritten. If the same filename is already in
    the destination, a numeric suffix is added to the archived filename.
    A sidecar named ``<invoice-stem>.meta.json`` is moved alongside the invoice.
    """
    source = Path(file_path)
    destination_dir = Path(processed_dir)

    if not source.is_file():
        raise FileNotFoundError(f"Cannot archive missing input file: {source}")

    destination_dir.mkdir(parents=True, exist_ok=True)

    sidecar = source.with_name(f"{source.stem}.meta.json")
    has_sidecar = sidecar.is_file()

    candidate = destination_dir / source.name
    suffix = 1
    while candidate.exists() or (
        has_sidecar and (destination_dir / f"{candidate.stem}.meta.json").exists()
    ):
        candidate = destination_dir / f"{source.stem}_{suffix}{source.suffix}"
        suffix += 1

    sidecar_destination = destination_dir / f"{candidate.stem}.meta.json"

    # Move the sidecar first. If moving the invoice fails, put the sidecar
    # back so the source pair remains together in incoming/ for a retry.
    if has_sidecar:
        shutil.move(str(sidecar), str(sidecar_destination))

    try:
        shutil.move(str(source), str(candidate))
    except Exception:
        if has_sidecar and sidecar_destination.exists() and not sidecar.exists():
            shutil.move(str(sidecar_destination), str(sidecar))
        raise

    return candidate
