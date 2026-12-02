#!/usr/bin/env python3
"""Report bounded optimizer-materialization batches from safetensors metadata."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct


SUFFIXES = ("_weight", "_m", "_v", "_count")


def _tensor_header(path: Path) -> dict:
    with Path(path).open("rb") as stream:
        raw_length = stream.read(8)
        if len(raw_length) != 8:
            raise ValueError("SAFETENSORS_HEADER_LENGTH_MISSING")
        length = struct.unpack("<Q", raw_length)[0]
        raw_header = stream.read(length)
    if len(raw_header) != length:
        raise ValueError("SAFETENSORS_HEADER_TRUNCATED")
    header = json.loads(raw_header)
    if not isinstance(header, dict):
        raise ValueError("SAFETENSORS_HEADER_INVALID")
    return header


def optimizer_materialization_report(path: Path, *, batch_bytes: int) -> dict:
    if type(batch_bytes) is not int or batch_bytes <= 0:
        raise ValueError("OPTIMIZER_MATERIALIZATION_BATCH_INVALID")
    groups = {}
    order = []
    for key, metadata in _tensor_header(path).items():
        if key == "__metadata__":
            continue
        suffix = next((item for item in SUFFIXES if key.endswith(item)), None)
        if suffix is None:
            continue
        stem = key[:-len(suffix)]
        offsets = metadata.get("data_offsets") if isinstance(metadata, dict) else None
        if (not isinstance(offsets, list) or len(offsets) != 2
                or any(type(value) is not int for value in offsets)
                or offsets[1] < offsets[0]):
            raise ValueError("SAFETENSORS_TENSOR_OFFSETS_INVALID")
        if stem not in groups:
            groups[stem] = 0
            order.append(stem)
        groups[stem] += offsets[1] - offsets[0]
    if not groups:
        raise ValueError("OPTIMIZER_STATE_TENSORS_MISSING")

    batches = []
    current = 0
    for size in (groups[stem] for stem in order):
        if current and current + size > batch_bytes:
            batches.append(current)
            current = 0
        current += size
        if size >= batch_bytes:
            batches.append(current)
            current = 0
    if current:
        batches.append(current)
    return {
        "schema": "bilqis.bamf.optimizer-materialization-report/v1",
        "parameter_groups": len(groups),
        "successor_tree_bytes": sum(groups.values()),
        "largest_leaf_group_bytes": max(groups.values()),
        "materialization_batch_limit_bytes": batch_bytes,
        "batch_count": len(batches),
        "batch_bytes": batches,
        "largest_batch_bytes": max(batches),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("safetensors", type=Path)
    parser.add_argument("--batch-mib", type=int, default=256)
    args = parser.parse_args(argv)
    report = optimizer_materialization_report(
        args.safetensors, batch_bytes=args.batch_mib * 1024 ** 2)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
