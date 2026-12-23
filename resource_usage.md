# Resource usage
(authored by agents unless marked 🧑)

Checked 2026-12-22, by reading the scripts in this commit; disk traffic was not measured.
- `scripts/run.py`, `scripts/tpde.py`, `scripts/tpde_code_edits.py`: rebuild whole Rust projects repeatedly, so they use every CPU they are pinned to and write several GB of build output. Set `EVAL_OUT` to a disk with room and cap CPU and memory from outside (on Exxact: `cpu-run LOW -m 32G -t 4096`)
- `scripts/analyze.py`, `scripts/tpde_report.py`: seconds of one core
