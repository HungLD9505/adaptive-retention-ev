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

    @property
    def name(self) -> str:
        seeds = "-".join(str(s) for s in self.seeds)
        return f"{self.platform}_{Path(self.config).stem}_{self.dataset}_s{seeds}"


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
    return role + (f" {job.extra_args}" if job.extra_args else "")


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
    command = (
        f"!python -m tools.coldstart_e2e --config {job.config} --out {runs} "
        f"--data-root /content/TFL-EV --device cuda --seeds {seeds} --datasets {job.dataset}"
        f"{_role_args(job, '{OUT}/chronos-cache')} 2>&1 | tee /content/e2e.log"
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
    cells = [
        _cell(
            "markdown",
            f"# Cold-start {job.role} job: {job.dataset}, seeds {seeds} (#139, #141)\n"
            f"Generated by `tools/make_job_notebooks.py` from `{job.config}`; do not edit by hand.\n"
            "Runtime → T4 GPU, then Run all. Allow Drive access when asked. The result zip is "
            f"saved to `MyDrive/TFL-EV-runs/` and downloaded to this computer.{note}",
        ),
        _cell("code", "!nvidia-smi --query-gpu=name,memory.total --format=csv"),
        _cell("code", drive_cell),
        _clone_cell("/content", branch),
        _data_cell(),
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
    role = _role_args(job, f"{work}/chronos-cache")
    command = f"""
%%bash
cd {work}/TFL-EV
for pair in {pairs}; do
  set -- $pair
  python -m tools.coldstart_e2e --config {job.config} --out {work}/runs \\
    --data-root {work}/TFL-EV --device $2 --seeds $1 --datasets {job.dataset}{role} \\
    > {work}/e2e_seed$1.log 2>&1 &
done
wait
tail -n 20 {work}/e2e_seed*.log
cp {work}/e2e_seed*.log {work}/runs/
cd {work} && zip -qr {archive} runs && rm -rf {work}/TFL-EV/data
"""
    note = f"\n{FINAL_NOTE}" if job.role == "final" else ""
    cells = [
        _cell(
            "markdown",
            f"# Cold-start {job.role} job on Kaggle: {job.dataset}, seeds {seeds} in parallel "
            "(#139, #141)\n"
            f"Generated by `tools/make_job_notebooks.py` from `{job.config}`; do not edit by hand.\n"
            f"Accelerator GPU T4 x2, Internet on, Save Version. Output zip in `{work}/`.{note}",
        ),
        _cell("code", "!nvidia-smi --query-gpu=name,memory.total --format=csv"),
        _clone_cell(work, branch, " gdown"),
        _data_cell(),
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
) -> list[Job]:
    groups = [tuple(seeds[i : i + seeds_per_job]) for i in range(0, len(seeds), seeds_per_job)]
    return [Job(config, d, g, role, extra_args, platform) for d in datasets for g in groups]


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
    parser.add_argument("--branch", required=True, help="Branch the notebook clones")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    kaggle = args.platform == "kaggle"
    per_job = args.seeds_per_job or (args.gpus if kaggle else 1)
    if kaggle and per_job > args.gpus:
        parser.error(f"--seeds-per-job {per_job} exceeds --gpus {args.gpus} on Kaggle")
    jobs = jobs_for(
        args.config, args.datasets, args.seeds, args.role, per_job, args.extra_args, args.platform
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
