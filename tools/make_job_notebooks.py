"""Generate Colab/Kaggle job notebooks for cold-start runs instead of editing them by hand (#141).

Usage: python -m tools.make_job_notebooks --config configs/coldstart/e2e-dev-v3.json \
       --datasets urbanev charged --seeds 0 1 2 --role dev --branch feat/141-final-guard \
       --out-dir notebooks/coldstart_jobs/v3 [--platform kaggle --gpus 2]

Writes one notebook per (dataset, seed group). Colab notebooks follow
notebooks/coldstart_jobs/colab_c0.ipynb: GPU check, optional Drive backup, clone of --branch and
pip install, processed-data download with SHA-256 check, the tools.coldstart_e2e command, and a
zip of the run directory that is copied to Drive and downloaded. Kaggle notebooks (T4 x2) run the
seeds of a group in parallel, one seed per GPU, and leave a zip in /kaggle/working.

--role final adds --role final and a shared Chronos cache (--chronos-cache) to the command. On
Colab the final run directory is written to the Drive folder (MyDrive/TFL-EV-runs/final-runs) so
that coldstart_e2e's repeat guard sees earlier final runs of the same account; the guard only sees
runs under its --out root, so jobs on other accounts or Kaggle must be checked for duplicate
(dataset, seed) when results are combined (tools/coldstart_analyze.py refuses duplicates).
Existing files are not replaced unless --force is given.

--k-groups 1,2 4 7 splits each job into one notebook per k group (coldstart_e2e --k-list), so a
job fits a short free GPU session. Dev k-group runs have no M9: one extra "_m9" notebook per
(dataset, seed group) takes the partial-run zips of that seed (Colab: uploaded by hand; Kaggle:
attached as input), checks out their commit and runs coldstart_e2e --m9-from. Final k-group runs
keep M9 (locked lambda*), so final roles get no M9 notebook.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

REPO_URL = "https://github.com/HungLD9505/adaptive-retention-ev.git"
RELEASE = "data/releases/DATA-v1-20261019.json"


@dataclass(frozen=True)
class Job:
    config: str
    dataset: str
    seeds: tuple[int, ...]
    role: str = "dev"
    extra_args: str = ""
    platform: str = "colab"
    ks: tuple[int, ...] = ()  # --k-list of a k-group job; empty runs the whole k_grid
    m9: bool = False  # replays M9 from the partial runs of its seeds (--m9-from)

    @property
    def name(self) -> str:
        seeds = "-".join(str(s) for s in self.seeds)
        ks = "_k" + "-".join(str(k) for k in self.ks) if self.ks else ""
        return f"{self.platform}_{Path(self.config).stem}_{self.dataset}_s{seeds}{ks}" + (
            "_m9" if self.m9 else ""
        )

    @property
    def title(self) -> str:
        if self.m9:
            return "M9 from k-group runs"
        return f"k {', '.join(str(k) for k in self.ks)}" if self.ks else "all k"


def _cell(kind: str, text: str) -> dict:
    cell = {"cell_type": kind, "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}
    if kind == "code":
        cell.update(execution_count=None, outputs=[])
    return cell


FINAL_NOTE = (
    "Final role: the run refuses unless the config matches its committed lock. Its repeat guard "
    "only sees final runs under its `--out` root, so never rerun a (dataset, seed) that already "
    "ran elsewhere; `tools/coldstart_analyze.py` refuses duplicates when results are combined."
)


def _role_args(job: Job, chronos_cache: str) -> str:
    role = f" --role final --chronos-cache {chronos_cache}" if job.role == "final" else ""
    ks = f" --k-list {' '.join(str(k) for k in job.ks)}" if job.ks else ""
    return role + ks + (f" {job.extra_args}" if job.extra_args else "")


M9_NOTE = (
    "M9 job: give it the zips of every k-group run of this (dataset, seed), each exactly once. "
    "It checks out their code commit, pretrains the same source model and replays only M9; "
    "coldstart_e2e refuses unless the runs share config and code and cover the k_grid once."
)


def _m9_sources_cell(job: Job, inputs: str, partial: str) -> dict:
    """Unzip the partial runs, pick those of each seed, check out their commit (one for all)."""
    return _cell(
        "code",
        f"""
import glob, json, os, subprocess, zipfile
os.makedirs('{partial}', exist_ok=True)
for archive in glob.glob('{inputs}/**/*.zip', recursive=True):
    zipfile.ZipFile(archive).extractall('{partial}/' + os.path.basename(archive)[:-4])
found = {{}}
for path in sorted(glob.glob('{partial}/**/manifest.json', recursive=True)
                   + glob.glob('{inputs}/**/manifest.json', recursive=True)):
    m = json.load(open(path))
    if m.get('partial_k') and list(m['config']['datasets']) == ['{job.dataset}']:
        found.setdefault(m['run_id'], (m['config']['seeds'][0], os.path.dirname(path), m))
SOURCES = {{s: ' '.join(d for seed, d, _ in found.values() if seed == s) for s in {list(job.seeds)}}}
for s, dirs in SOURCES.items():
    print('seed', s, sorted(m['cli_overrides']['k_list'] for seed, _, m in found.values() if seed == s))
    open(f'{partial}/sources_{{s}}.txt', 'w').write(dirs)
# coldstart_e2e checks that every source run has the same ev_coldstart/ and tools/ code.
commit = sorted(m['code_version']['commit'] for seed, _, m in found.values() if seed in SOURCES)[0]
subprocess.run(f'git fetch -q --depth 1 origin {{commit}} && git checkout -q {{commit}}',
               shell=True, check=True)
""",
    )


def _clone_cell(workdir: str, branch: str, extra_pip: str = "") -> dict:
    return _cell(
        "code",
        f"""
%cd {workdir}
!rm -rf TFL-EV && git clone -q --depth 1 -b {branch} {REPO_URL} TFL-EV
%cd {workdir}/TFL-EV
!git log --oneline -1
!pip -q install 'chronos-forecasting>=2.0' holidays optuna{extra_pip}
""",
    )


def _data_cell() -> dict:
    return _cell(
        "code",
        f"""
import json, hashlib, subprocess, zipfile
rel = json.load(open('{RELEASE}'))
for p in rel['packages']:
    if p['kind'] != 'processed':
        continue
    path = f"/tmp/{{p['name']}}"
    subprocess.run(['gdown', '-q', p['drive_file_id'], '-O', path], check=True)
    digest = hashlib.sha256(open(path, 'rb').read()).hexdigest()
    assert digest == p['sha256'], (p['name'], digest)
    zipfile.ZipFile(path).extractall('.')
    print('ok', p['name'])
""",
    )


def notebook(job: Job, branch: str) -> dict:
    """A Colab notebook; final runs write to the Drive folder so later jobs see them."""
    seeds = " ".join(str(s) for s in job.seeds)
    final = job.role == "final"
    runs = "{RUNS}" if final else "/content/runs"
    select = f"--seeds {seeds} --datasets {job.dataset}{_role_args(job, '{OUT}/chronos-cache')}"
    if job.m9:
        select = f"--m9-from {{SOURCES[{job.seeds[0]}]}}{_role_args(job, '{OUT}/chronos-cache')}"
    command = (
        f"!python -m tools.coldstart_e2e --config {job.config} --out {runs} "
        f"--data-root /content/TFL-EV --device cuda {select} 2>&1 | tee /content/e2e.log"
    )
    drive_cell = """
import os
from google.colab import drive
try:
    drive.mount('/content/drive')
    OUT = '/content/drive/MyDrive/TFL-EV-runs'
except Exception as error:  # Drive is only a backup; the zip is also downloaded.
    print('Drive not mounted, continuing without it:', error)
    OUT = '/content/out'
os.makedirs(OUT, exist_ok=True)
"""
    if final:
        drive_cell += """RUNS = OUT + '/final-runs'  # shared root: the repeat guard sees earlier final runs
if not OUT.startswith('/content/drive'):
    print('WARNING: final runs are not shared; check (dataset, seed) duplicates when combining')
"""
    zip_cell = """
import glob, os, shutil
runs = [p for p in glob.glob('/content/runs/*') if os.path.isdir(p)]
run = max(runs, key=os.path.getmtime)
"""
    if final:
        zip_cell = """
import shutil
log = open('/content/e2e.log').read().splitlines()
run = [line.split(': ', 1)[1] for line in log if line.startswith('run directory: ')][-1]
"""
    zip_cell += """shutil.copy('/content/e2e.log', run)
archive = shutil.make_archive(run, 'zip', run)
shutil.copy(archive, OUT)
print(archive)
from google.colab import files
files.download(archive)
"""
    note = f"\n{FINAL_NOTE}" if final else ""
    upload = []
    if job.m9:
        note = f"\n{M9_NOTE} Upload the zips when the upload cell asks."
        upload = [
            _cell(
                "code",
                """
import os
from google.colab import files
os.makedirs('/content/uploads', exist_ok=True)
os.chdir('/content/uploads')
files.upload()  # the k-group run zips of this (dataset, seed)
os.chdir('/content/TFL-EV')
""",
            ),
            _m9_sources_cell(job, "/content/uploads", "/content/partial"),
        ]
    cells = [
        _cell(
            "markdown",
            f"# Cold-start {job.role} job: {job.dataset}, seeds {seeds}, {job.title} "
            "(#139, #141)\n"
            f"Generated by `tools/make_job_notebooks.py` from `{job.config}`; do not edit by hand.\n"
            "Runtime → T4 GPU, then Run all. Allow Drive access when asked. The result zip is "
            f"saved to `MyDrive/TFL-EV-runs/` and downloaded to this computer.{note}",
        ),
        _cell("code", "!nvidia-smi --query-gpu=name,memory.total --format=csv"),
        _cell("code", drive_cell),
        _clone_cell("/content", branch),
        _data_cell(),
        *upload,
        _cell("code", command),
        _cell("code", zip_cell),
    ]
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
            "accelerator": "GPU",
            "colab": {"provenance": []},
        },
        "nbformat": 4,
        "nbformat_minor": 0,
    }


def kaggle_notebook(job: Job, branch: str) -> dict:
    """A Kaggle notebook (GPU T4 x2): the seeds of the job run in parallel, one per GPU."""
    seeds = " ".join(str(s) for s in job.seeds)
    work = "/kaggle/working"
    pairs = " ".join(f'"{s} cuda:{i}"' for i, s in enumerate(job.seeds))
    tag = "".join(str(s) for s in job.seeds)
    archive = f"runs_{job.dataset}_{Path(job.config).stem}_s{tag}.zip"
    role_args = _role_args(job, f"{work}/chronos-cache")
    role = f" --seeds $1 --datasets {job.dataset}{role_args}"
    if job.m9:
        role = f" --m9-from $(cat {work}/partial/sources_$1.txt){role_args}"
    ks = "_k" + "-".join(str(k) for k in job.ks) if job.ks else ""
    archive = archive[: -len(".zip")] + ks + ("_m9" if job.m9 else "") + ".zip"
    command = f"""
%%bash
set -eu
cd {work}/TFL-EV
mkdir -p {work}/runs
pids=()
for pair in {pairs}; do
  set -- $pair
  python -m tools.coldstart_e2e --config {job.config} --out {work}/runs \\
    --data-root {work}/TFL-EV --device $2{role} \\
    > {work}/e2e_seed$1.log 2>&1 &
  pids+=("$!")
done
failed=0
for pid in "${{pids[@]}}"; do
  wait "$pid" || failed=1
done
tail -n 20 {work}/e2e_seed*.log
cp {work}/e2e_seed*.log {work}/runs/
cd {work}
zip -qr {archive} runs
exit "$failed"
"""
    note = f"\n{FINAL_NOTE}" if job.role == "final" else ""
    sources = []
    if job.m9:
        note = f"\n{M9_NOTE} Add the k-group outputs (zips) under Input."
        sources = [_m9_sources_cell(job, "/kaggle/input", f"{work}/partial")]
    cells = [
        _cell(
            "markdown",
            f"# Cold-start {job.role} job on Kaggle: {job.dataset}, seeds {seeds} in parallel, "
            f"{job.title} (#139, #141)\n"
            f"Generated by `tools/make_job_notebooks.py` from `{job.config}`; do not edit by hand.\n"
            f"Accelerator GPU T4 x2, Internet on, Save Version. Output zip in `{work}/`.{note}",
        ),
        _cell("code", "!nvidia-smi --query-gpu=name,memory.total --format=csv"),
        _clone_cell(work, branch, " gdown"),
        _data_cell(),
        *sources,
        _cell("code", command),
    ]
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
            "kaggle": {
                "accelerator": "nvidiaTeslaT4",
                "isInternetEnabled": True,
                "isGpuEnabled": True,
            },
        },
        "nbformat": 4,
        "nbformat_minor": 4,
    }


def jobs_for(
    config: str,
    datasets: list[str],
    seeds: list[int],
    role: str,
    seeds_per_job: int = 1,
    extra_args: str = "",
    platform: str = "colab",
    k_groups: list[tuple[int, ...]] | None = None,
) -> list[Job]:
    """One job per (dataset, seed group[, k group]); dev k groups add one M9 job per seed group."""
    groups = [tuple(seeds[i : i + seeds_per_job]) for i in range(0, len(seeds), seeds_per_job)]
    jobs = []
    for d in datasets:
        for g in groups:
            for ks in k_groups or [()]:
                jobs.append(Job(config, d, g, role, extra_args, platform, ks))
            if k_groups and role == "dev":  # Colab runs one seed per notebook
                m9_groups = [(s,) for s in g] if platform == "colab" else [g]
                jobs += [Job(config, d, m, role, extra_args, platform, m9=True) for m in m9_groups]
    return jobs


def parse_k_groups(groups: list[str], k_grid: list[int]) -> list[tuple[int, ...]]:
    """ "1,2" "4" ... -> [(1, 2), (4,), ...]; together they must cover k_grid exactly once."""
    parsed = [tuple(int(k) for k in group.split(",")) for group in groups]
    flat = [k for group in parsed for k in group]
    if sorted(flat) != sorted(k_grid):
        raise ValueError(f"--k-groups {groups} must cover the k_grid {k_grid} exactly once")
    return parsed


def write_notebooks(jobs: list[Job], out_dir: Path, branch: str, force: bool = False) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for job in jobs:
        path = out_dir / f"{job.name}.ipynb"
        if path.exists() and not force:
            raise FileExistsError(f"{path} exists; pass --force to regenerate")
        build = kaggle_notebook if job.platform == "kaggle" else notebook
        path.write_text(json.dumps(build(job, branch), indent=1) + "\n")
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--datasets", nargs="+", required=True)
    parser.add_argument("--seeds", type=int, nargs="+", required=True)
    parser.add_argument("--role", choices=("dev", "final"), default="dev")
    parser.add_argument("--platform", choices=("colab", "kaggle"), default="colab")
    parser.add_argument("--gpus", type=int, default=2, help="Kaggle: GPUs, one seed per GPU")
    parser.add_argument("--seeds-per-job", type=int, help="Default 1 on Colab, --gpus on Kaggle")
    parser.add_argument("--extra-args", default="", help="Appended to the coldstart_e2e command")
    parser.add_argument(
        "--k-groups", nargs="+", help="One job per k group, e.g. 1,2 4 7 (cover the k_grid once)"
    )
    parser.add_argument("--branch", required=True, help="Branch the notebook clones")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    kaggle = args.platform == "kaggle"
    per_job = args.seeds_per_job or (args.gpus if kaggle else 1)
    if kaggle and per_job > args.gpus:
        parser.error(f"--seeds-per-job {per_job} exceeds --gpus {args.gpus} on Kaggle")
    k_groups = None
    if args.k_groups:
        try:
            k_grid = json.loads(Path(args.config).read_text())["k_grid"]
            k_groups = parse_k_groups(args.k_groups, k_grid)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    jobs = jobs_for(
        args.config,
        args.datasets,
        args.seeds,
        args.role,
        per_job,
        args.extra_args,
        args.platform,
        k_groups,
    )
    try:
        paths = write_notebooks(jobs, Path(args.out_dir), args.branch, args.force)
    except FileExistsError as error:
        print(f"refused: {error}")
        return 1
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
