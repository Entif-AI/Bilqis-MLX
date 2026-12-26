# Combined foundation pedagogy diagnostic (#1749)

Run from the Bilqis checkout on macOS after stopping the normal trainer:

```sh
set -o pipefail
PYTHONPATH=. python3 -B scripts/experiments/combined_pedagogy.py \
  --rounds 8 --steps-per-visit 8 --seed 5101 \
  2>&1 | tee "$HOME/Code/bilqis-combined-pedagogy-$(date +%Y%m%d-%H%M%S).jsonl"
```

Control uses the original Grade B sources and interleaved visits. Treatment
stages the same eight capabilities, uses depth-zero AND with the tagged
outer-role landmarks, and landmarks only width-two COMPOSITE. IMPLIES and
IDBOOLOPS remain native. Each round contains two 12-specimen visits per
capability, followed by three matched two-update Grade A mini-lessons.
Both arms start from the exact same stopped checkpoint. No admission,
scheduler, source-authority, retention, or graduation state is published.
The diagnostic is **not** a production retention-rate test.

Options: `--source PATH` (default `~/Code/bilqis-mlx-runs/aspirant`),
`--rounds 1..24` (default 4), `--steps-per-visit 1..16` (default 8),
`--seed INT` (default 5101). Start with 1 round / 1 step for a smoke check.
The launcher rejects an active trainer, uses disposable APFS clones beside the stopped learner (not the OS temporary directory) and private
data planes, enforces a 12 GiB memory governor at 500 ms, requires 105 GiB of
disk headroom, and deletes clones on exit. Do not run the normal trainer
concurrently. For cancellation press Ctrl-C once and allow cleanup.
A log is the durable output; disposable model branches are not retained.

Each `round` JSON record reports exact taught immediate/delayed scores
(per visit, out of 12), first-round recall, fixed native scores (per B
capability, out of 12), protected Grade A scores (per capability, out of 6),
step counts, elapsed time, and peak MLX memory. Compare control and treatment
at equal round counts. The AND treatment has different source ASTs with
identical truth-cell counts, so also compare the shared native panels. These
measurements never gate learning. Later production adoption requires a proper
source-presentation revision and a lawful scheduler change.
