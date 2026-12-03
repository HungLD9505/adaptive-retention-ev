"""Generated Colab job notebooks (no torch, no network)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class JobNotebookTests(unittest.TestCase):
    def test_one_notebook_per_dataset_and_seed(self) -> None:
        from tools import make_job_notebooks as M

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            argv = ["--config", "configs/coldstart/e2e-final-v1.json", "--role", "final"]
            argv += ["--datasets", "urbanev", "charged", "--seeds", "0", "1"]
            argv += ["--branch", "feat/x", "--out-dir", str(out)]
            self.assertEqual(M.main(argv), 0)
            names = sorted(p.name for p in out.iterdir())
            self.assertEqual(len(names), 4)
            self.assertIn("colab_e2e-final-v1_urbanev_s1.ipynb", names)
            nb = json.loads((out / "colab_e2e-final-v1_charged_s0.ipynb").read_text())
            self.assertEqual(nb["nbformat"], 4)
            code = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
            self.assertEqual(len(code), 6)
            self.assertIn("pip -q install 'chronos-forecasting>=2.0' holidays optuna", code[2])
            self.assertIn("-b feat/x", code[2])
            self.assertIn("drive.mount", code[1])
            self.assertIn("--seeds 0 --datasets charged --role final", code[4])
            self.assertIn("files.download(archive)", code[5])
            self.assertEqual(M.main(argv), 1)  # existing notebooks are not replaced

    def test_repository_v3_notebooks(self) -> None:
        folder = Path(__file__).resolve().parents[1] / "notebooks/coldstart_jobs/v3"
        files = sorted(folder.glob("*.ipynb"))
        self.assertEqual(len(files), 6)
        for path in files:
            nb = json.loads(path.read_text())
            command = "".join(nb["cells"][5]["source"])
            self.assertIn("--config configs/coldstart/e2e-dev-v3.json", command)
            self.assertNotIn("--role final", command)


if __name__ == "__main__":
    unittest.main()
