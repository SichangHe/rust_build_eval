#!/usr/bin/env python3
"""TPDE vs LLVM code generation. Usage: tpde.py LANE CPURANGE lo-hi REPO,REPO,... [REPS]

One trial of one repo = cold build of every arm in shuffled order, run each binary, 1 discarded warm-up edit, then
4x(leaf edit, wide edit). Each edit is written once, then every arm rebuilds it in a fresh shuffled order,
so arms see identical sources and are compared within about a minute.
All arms share one cargo, the wild linker, `line-tables-only` without split debuginfo, and the frontend thread count.
CSV `data/raw_tpde_LANE.csv`: lane,repo,config,rep,metric,value,load1. Edit metrics carry the edit number: `edit_leaf_1_ms`.
Env: `EVAL_OUT` as for run.py (`repos/`, `wildbin/`, `cargo_home/`), `TC_DIR` holding sysroots `main/` and `pr/`,
`NIGHTLY` sysroot, `N_THREADS` (default 8), `ARMS=a,b` and `REP0=n` to limit arms and offset reps,
`TPDE_AUDIT=1` to run every rustc with `-Zllvm-tpde=only` first and log fallbacks instead of timing.
"""
import os, random, shutil, subprocess, sys, time

from run import N_EDIT_PAIRS, NOLLD, OUT, REPOS, load1

HERE = os.path.dirname(os.path.abspath(__file__))
TOML = '[profile.dev]\ndebug = "line-tables-only"\nsplit-debuginfo = "off"\n[profile.dev.package."*"]\ndebug = false\n'
FLAGS = f"{NOLLD} -Clink-arg=-B{OUT}/wildbin -Zthreads={os.environ.get('N_THREADS', 8)}"
TC_DIR, NIGHTLY = os.environ["TC_DIR"], os.environ["NIGHTLY"]
AUDIT = os.environ.get("TPDE_AUDIT")
# arm -> sysroot, extra rustflags
ARMS = {
    "nightly_llvm": (NIGHTLY, ""),
    "main_llvm": (f"{TC_DIR}/main", ""),
    "main_tpde": (f"{TC_DIR}/main", " -Zllvm-tpde"),
    "pr_llvm": (f"{TC_DIR}/pr", ""),
    "pr_tpde": (f"{TC_DIR}/pr", " -Zllvm-tpde"),
}


class Arm:
    def __init__(self, lane, repo, name, csv):
        self.lane, self.repo, self.name, self.csv = lane, repo, name, csv
        sysroot, extra = ARMS[name]
        self.cargo_args, self.bin, self.run_args, _, _ = REPOS[repo]
        self.src, self.target = f"{OUT}/lanes/{lane}/{repo}", f"{OUT}/t/{lane}.{repo}.{name}"
        self.env = {
            "PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "TMPDIR": f"{OUT}/tmp",
            "CARGO_HOME": f"{OUT}/cargo_home", "RUSTC": f"{sysroot}/bin/rustc", "CARGO_TARGET_DIR": self.target,
            "CARGO_TERM_COLOR": "never", "RUSTFLAGS": FLAGS + extra,
        }
        if AUDIT:
            self.env.update(RUSTC_WRAPPER=f"{HERE}/tpde_audit.sh", TPDE_LOG=f"{OUT}/logs/audit.{repo}.{name}.txt")

    def rec(self, rep, metric, value):
        self.csv.write(f"{self.lane},{self.repo},{self.name},{rep},{metric},{value},{load1()}\n")
        self.csv.flush()

    def build(self, rep, metric):
        cmd = [f"{NIGHTLY}/bin/cargo", "build", *self.cargo_args, "--offline", "--locked", "--config", f"{OUT}/cfg/tpde.toml"]
        log = f"{OUT}/logs/{self.lane}.{self.repo}.{self.name}.{rep}.{metric}.txt"
        with open(log, "w") as f:
            t0 = time.perf_counter()
            p = subprocess.Popen(cmd, cwd=self.src, env=self.env, stdout=f, stderr=f)
            _, status, usage = os.wait4(p.pid, 0)
            ms = (time.perf_counter() - t0) * 1000
        p.returncode = os.waitstatus_to_exitcode(status)
        self.rec(rep, f"{metric}_rc", p.returncode)
        if p.returncode:
            sys.exit(f"FAIL {self.repo} {self.name} {metric}: see {log}")
        self.rec(rep, f"{metric}_ms", f"{ms:.0f}")
        self.rec(rep, f"{metric}_cpu_s", f"{usage.ru_utime + usage.ru_stime:.2f}")
        self.rec(rep, f"{metric}_maxrss_mb", usage.ru_maxrss // 1024)  # largest single process

    def check_binary(self, rep):
        path = f"{self.target}/debug/{self.bin}"
        self.rec(rep, "bin_bytes", os.path.getsize(path))
        p = subprocess.run([path, *self.run_args], cwd=self.src, env={"PATH": "/usr/bin:/bin"}, capture_output=True, timeout=60)
        self.rec(rep, "run_rc", p.returncode)


def edit(path, i):
    with open(path, "a") as f:
        f.write(f"\n#[allow(dead_code)]\nfn __bench_{i}() -> u32 {{ {i} }}\n")


def trial(arms, rep, rng):
    src, (_, _, _, leaf, wide) = arms[0].src, REPOS[arms[0].repo]
    kinds = [(k, f"{src}/{f}") for k, f in (("leaf", leaf), ("wide", wide)) if f]
    original = {path: open(path).read() for _, path in kinds}
    each_shuffled = lambda: rng.sample(arms, len(arms))
    try:
        for arm in each_shuffled():
            shutil.rmtree(arm.target, ignore_errors=True)
            arm.build(rep, "cold")
            arm.check_binary(rep)
        if AUDIT:
            return
        edits = [("warmup", kinds[0][1])] + kinds * N_EDIT_PAIRS
        for i, (kind, path) in enumerate(edits):
            edit(path, i)
            for arm in each_shuffled():
                arm.build(rep, f"edit_{kind}_{i}")
        for arm in arms:
            arm.check_binary(rep)
    finally:
        for path, text in original.items():
            open(path, "w").write(text)
        for arm in arms:
            shutil.rmtree(arm.target, ignore_errors=True)


if __name__ == "__main__":
    lane, cpus, repos = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
    reps, rep0 = int(sys.argv[4]) if len(sys.argv) > 4 else 5, int(os.environ.get("REP0", 0))
    lo, hi = map(int, cpus.split("-"))
    os.sched_setaffinity(0, set(range(lo, hi + 1)))
    for d in ("cfg", "logs", "tmp", f"lanes/{lane}"):
        os.makedirs(f"{OUT}/{d}", exist_ok=True)
    open(f"{OUT}/cfg/tpde.toml", "w").write(TOML)
    names = os.environ["ARMS"].split(",") if os.environ.get("ARMS") else list(ARMS)
    rng = random.Random(f"{lane}{rep0}")
    csv_path = f"{OUT}/logs/audit.csv" if AUDIT else f"{HERE}/../data/raw_tpde_{lane}.csv"
    with open(csv_path, "a") as csv:
        for repo in repos:
            if not os.path.exists(f"{OUT}/lanes/{lane}/{repo}"):
                shutil.copytree(f"{OUT}/repos/{repo}", f"{OUT}/lanes/{lane}/{repo}", symlinks=True)
        for rep in range(rep0, rep0 + reps):
            for repo in rng.sample(repos, len(repos)):
                print(time.strftime("%H:%M:%S"), repo, rep, f"load={load1()}", flush=True)
                trial([Arm(lane, repo, n, csv) for n in names], rep, rng)
