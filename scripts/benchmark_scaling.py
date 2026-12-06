"""Scaling benchmark for the charter's memory and runtime gate.

    uv run python scripts/benchmark_scaling.py [output.json]

Workload A: a 2,000 x 200 count assemblage through diversity, Hellinger transform, PCA, Bray-Curtis
distance and average-linkage clustering. Workload B: exact-rational CONISS on a 500 x 100 table.
The controller samples its own RSS plus the workload and every descendant in one ps snapshot about
every 10 ms. Each run must stay below the limit; the worker also reports its own OS high-water mark.
"""

import json
import os
import platform
import subprocess
import sys
import time

WORKLOADS = {
    "assemblage_2000x200": """
import json, resource, sys, time, warnings
import numpy as np
warnings.simplefilter("ignore")
rng = np.random.default_rng(20261205)
mean = rng.gamma(0.4, 12.0, size=200)
x = rng.poisson(mean * rng.lognormal(0.0, 0.6, size=(2000, 1)))
x[:, 0] += 1
timings = {}
def timed(name, call):
    start = time.perf_counter(); out = call(); timings[name] = time.perf_counter() - start; return out
start = time.perf_counter()
import palaeokit as pk
timings["import"] = time.perf_counter() - start
c = timed("counts", lambda: pk.counts(x))
timed("richness_shannon_simpson", lambda: (pk.richness(c), pk.shannon(c), pk.simpson(c)))
h = timed("hellinger", lambda: pk.hellinger(c))
timed("pca", lambda: pk.pca(h, matrix="covariance"))
d = timed("bray_curtis", lambda: pk.distance(c, "bray_curtis"))
timed("hclust_average", lambda: pk.hclust(d, method="average"))
timings["total"] = time.perf_counter() - start
print(json.dumps({"timings_s": timings, "ru_maxrss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  "modules": sorted(m for m in ("matplotlib", "pandas", "pydantic", "mcp") if m in sys.modules)}))
""",
    "coniss_500x100": """
import json, resource, time, warnings
import numpy as np
warnings.simplefilter("ignore")
rng = np.random.default_rng(20261205)
x = rng.poisson(rng.gamma(0.5, 20.0, size=100), size=(500, 100))
x[:, 0] += 1
start = time.perf_counter()
import palaeokit as pk
c = pk.counts(x, positions=np.arange(500.0))
z = pk.coniss(c, transform="hellinger")
total = time.perf_counter() - start
print(json.dumps({"timings_s": {"total": total}, "ru_maxrss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  "zones": int(z.selected_zones)}))
""",
}


def tree_rss_kib(controller, worker):
    """A simultaneous snapshot of the controller, worker, and the worker's descendants (excluding ps)."""
    snapshot = subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], check=True, capture_output=True, text=True)
    rows = [tuple(map(int, line.split())) for line in snapshot.stdout.splitlines() if line.strip()]
    rss = {pid: size for pid, _, size in rows}
    if rss.get(controller, 0) <= 0:
        raise RuntimeError("ps did not provide the benchmark controller's RSS")
    if rss.get(worker, 0) <= 0:
        return None  # The worker may have exited between poll() and ps.
    children = {}
    for pid, ppid, _ in rows:
        children.setdefault(ppid, []).append(pid)
    pending = [worker]
    total = count = 0
    while pending:
        pid = pending.pop()
        total += rss[pid]
        count += 1
        pending.extend(children.get(pid, ()))
    return rss[controller] + total, total, count + 1


def run(name, code):
    start = time.perf_counter()
    peak = worker_peak = most = samples = 0
    with subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            while process.poll() is None:
                data = tree_rss_kib(os.getpid(), process.pid)
                if data is None:
                    if process.poll() is None:
                        raise RuntimeError(f"ps did not provide the running {name} worker's RSS")
                    break
                tree, workers, count = data
                peak, worker_peak, most = max(peak, tree), max(worker_peak, workers), max(most, count)
                samples += 1
                time.sleep(0.01)
        finally:
            if process.poll() is None:
                process.terminate()
        out, err = process.communicate()
    if process.returncode:
        raise RuntimeError(f"{name} failed: {err}")
    if not samples:
        raise RuntimeError(f"No live RSS samples for {name}")
    child = json.loads(out)
    divisor = 1024 if platform.system() == "Linux" else 1024**2
    return {"wall_s": round(time.perf_counter() - start, 3), "peak_tree_rss_mib": peak / 1024,
            "peak_worker_tree_rss_mib": worker_peak / 1024, "processes_in_tree": most, "rss_samples": samples,
            "child_ru_maxrss_mib": child.pop("ru_maxrss") / divisor, **child}


def main():
    results = {"host": {"platform": platform.platform(), "machine": platform.machine(), "cpus": os.cpu_count(),
                        "python": platform.python_version()},
               "method": "summed RSS of benchmark controller + workload + descendants in each ps snapshot, 10 ms between samples",
               "target_peak_tree_rss_mib": 500}
    try:
        for name, code in WORKLOADS.items():
            runs = [run(name, code) for _ in range(3)]
            best = min(runs, key=lambda item: item["wall_s"])
            results[name] = {**best, "wall_s_all_runs": [r["wall_s"] for r in runs],
                             "peak_tree_rss_mib_max_of_runs": max(r["peak_tree_rss_mib"] for r in runs),
                             "runs": runs}
        results["gate_passed"] = all(max(r["peak_tree_rss_mib"], r["child_ru_maxrss_mib"]) < 500
                                     for name in WORKLOADS for r in results[name]["runs"])
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError) as error:
        results.update(gate_passed=False, error=str(error))
    text = json.dumps(results, indent=1)
    print(text)
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return 0 if results["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
