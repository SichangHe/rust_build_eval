#!/usr/bin/env python3
"""Edits that change generated code. Usage: tpde_code_edits.py LANE CPURANGE lo-hi REPO,... [N_EDITS] [N_PROFILED]

The edits of tpde.py append an unused function, for which rustc generates no code. Here each edit changes one statement
near the top of a function in use, so that function changes and the functions below it move by a line.
Each repo: one cold build per arm, 1 discarded edit, N_EDITS timed edits, then N_PROFILED edits with `-Ztime-passes`.
Every arm rebuilds each edit, in shuffled order. Same env and CSV format as tpde.py; the rep column is the edit number.
`data/passes_LANE.csv`: median ms per pass, summed over the crates one edit rebuilds. Passes overlap and nest.
"""
import csv, os, random, re, shutil, statistics as st, sys
from collections import defaultdict

from run import OUT
from tpde import ARMS, HERE, TOML, Arm

# repo -> file, line after which the statement goes
SITES = {
    "agent_managers": ("src/watch.rs", "fn epoch_s() -> f64 {\n"),
    "teamtype--teamtype": ("crates/teamtype/src/daemon.rs", "    fn persist(&mut self) -> Result<()> {\n"),
    "rustls--rustls": ("rustls/src/msgs/deframer/mod.rs", "    pub(crate) fn deframe<'a>(&mut self, buf: &'a mut [u8]) -> Option<Result<Deframed<'a>, Error>> {\n"),
    "webapp": ("app/src/main.rs", "async fn main() -> std::io::Result<()> {\n"),
}
PASSES = ["total", "type_check_crate", "MIR_checking", "generate_crate_metadata", "codegen_crate", "codegen_to_LLVM_IR", "LLVM_passes", "link"]
LINE = re.compile(r"^time:\s+([\d.]+);.*\t(\S+)\s*$", re.M)


def measure(lane, repo, n_edits, n_profiled, sink, passes_csv):
    root = f"{OUT}/lanes/{lane}/{repo}"
    shutil.copytree(f"{OUT}/repos/{repo}", root, symlinks=True)
    file, anchor = SITES[repo]
    path = f"{root}/{file}"
    text = open(path).read()
    if text.count(anchor) != 1:
        sys.exit(f"{path}: anchor found {text.count(anchor)} times")
    arms = [Arm(lane, repo, name, sink) for name in ARMS]
    ms = defaultdict(lambda: defaultdict(list))  # pass -> arm -> ms per edit
    for arm in arms:
        arm.env["RUSTC_WRAPPER"] = f"{HERE}/passes_wrap.sh"
        arm.build(0, "setup")
    for i in range(1 + n_edits + n_profiled):
        kind = "warmup" if i == 0 else "code" if i <= n_edits else "profiled"
        open(path, "w").write(text.replace(anchor, f"{anchor}core::hint::black_box({i});\n"))
        for arm in random.Random(i).sample(arms, len(arms)):
            log = f"{OUT}/logs/passes.{lane}.{repo}.{arm.name}.{i}.txt"
            if kind == "profiled":
                arm.env["PASSES_LOG"] = log
            arm.build(i, f"edit_{kind}")
            if kind == "profiled":
                total = defaultdict(float)
                for seconds, name in LINE.findall(open(log).read()):
                    total[name] += float(seconds) * 1000
                for name in PASSES:
                    ms[name][arm.name].append(total[name])
    for arm in arms:
        arm.check_binary(i)
        shutil.rmtree(arm.target)
    for name in PASSES:
        passes_csv.writerow([repo, name, *(f"{st.median(ms[name][a]):.0f}" for a in ARMS)])


if __name__ == "__main__":
    lane, cpus, repos = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
    n_edits, n_profiled = (int(a) if a else d for a, d in zip((sys.argv[4:] + ["", ""])[:2], (20, 5)))
    lo, hi = map(int, cpus.split("-"))
    os.sched_setaffinity(0, set(range(lo, hi + 1)))
    os.makedirs(f"{OUT}/lanes/{lane}", exist_ok=True)
    open(f"{OUT}/cfg/tpde.toml", "w").write(TOML)
    with open(f"{HERE}/../data/raw_tpde_{lane}.csv", "a") as sink, open(f"{HERE}/../data/passes_{lane}.csv", "w") as f:
        passes_csv = csv.writer(f)
        passes_csv.writerow(["repo", "pass", *ARMS])
        for repo in repos:
            measure(lane, repo, n_edits, n_profiled, sink, passes_csv)
            f.flush()
            print("done", repo, flush=True)
