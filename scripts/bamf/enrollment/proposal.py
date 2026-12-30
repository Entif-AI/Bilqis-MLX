"""Read-only accepted Atlas enrollment proposal; this command never trains or signs."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from bilqis_mlx.errors import BilqisError

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True, help='Existing accepted BAMF run')
    parser.add_argument('--data-plane', type=Path, required=True, help='Existing quiescent data-plane database')
    parser.add_argument('--approval-id', required=True, help='Prospective external source approval ID')
    args = parser.parse_args(argv)
    from bilqis_mlx.runtime.atlas_enrollment_proposal.inspection import build_accepted_atlas_enrollment_proposal
    try:
        record = build_accepted_atlas_enrollment_proposal(args.run_dir, args.data_plane, args.approval_id)
    except BilqisError as error:
        print(json.dumps({'status': 'ACTION_REQUIRED', 'error_code': error.code,
                          'reason': error.context.get('reason', error.code)}), file=sys.stderr)
        return 1
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({'status': 'ACTION_REQUIRED', 'reason': str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(record, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
