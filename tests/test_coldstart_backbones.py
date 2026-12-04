"""Unit and smoke tests for the station-batched LSTM and DLinear backbones (CPU only)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_coldstart_e2e import HAS_TORCH, write_fixture


def _reference_head(params, station: int, features, calendar):
    import torch

    hidden = torch.relu(
        torch.cat([features, calendar], dim=-1) @ params["w_head1"][station]
        + params["b_head1"][station]
    )
    return hidden @ params["w_head2"][station] + params["b_head2"][station]


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class BackboneTests(unittest.TestCase):
    def setUp(self) -> None:
        import torch

        generator = torch.Generator().manual_seed(3)
        self.inputs = torch.randn(3, 5, 24, 2, generator=generator, dtype=torch.float64)
        self.inputs[..., 1] = (self.inputs[..., 1] > 0).double()
        self.calendar = torch.rand(3, 5, 32, generator=generator, dtype=torch.float64)

    def _params(self, backbone: str, hidden: int = 6):
        import torch

        from ev_coldstart.model import init_params

        generator = torch.Generator().manual_seed(0)
        params = init_params(3, hidden, 7, generator, "cpu", backbone=backbone)
        return {k: v.double() for k, v in params.items()}

    def test_lstm_matches_torch(self) -> None:
        import torch

        from ev_coldstart.model import backbone_of, forward

        params = self._params("lstm")
        self.assertEqual(backbone_of(params), "lstm")
        lstm = torch.nn.LSTM(2, 6, batch_first=True).double()
        with torch.no_grad():
            lstm.weight_ih_l0.copy_(params["lstm_w_input"][0].T)
            lstm.weight_hh_l0.copy_(params["lstm_w_hidden"][0].T)
            lstm.bias_ih_l0.copy_(params["lstm_b_input"][0])
            lstm.bias_hh_l0.copy_(params["lstm_b_hidden"][0])
            _, (h_n, _) = lstm(self.inputs[0])
            expected = _reference_head(params, 0, h_n[0], self.calendar[0])
            actual = forward(params, self.inputs, self.calendar)
        self.assertEqual(tuple(actual.shape), (3, 5, 24))
        self.assertLess(float((actual[0] - expected).abs().max()), 1e-6)

    def test_lstm_init_bound(self) -> None:
        params = self._params("lstm", hidden=16)
        for name in ("lstm_w_input", "lstm_w_hidden", "lstm_b_input", "lstm_b_hidden"):
            self.assertLessEqual(float(params[name].abs().max()), 0.25)

    def test_moving_average_by_hand(self) -> None:
        import torch

        from ev_coldstart.model import moving_average

        series = torch.tensor([[0.0, 5.0, 10.0, 0.0, 5.0, 20.0]])
        # replicate padding of 2 on each side, kernel 5
        padded = [0.0, 0.0, 0.0, 5.0, 10.0, 0.0, 5.0, 20.0, 20.0, 20.0]
        expected = [sum(padded[i : i + 5]) / 5 for i in range(6)]
        torch.testing.assert_close(moving_average(series)[0], torch.tensor(expected))

    def test_dlinear_decomposition_by_hand(self) -> None:
        import torch

        from ev_coldstart.model import backbone_of, forward, moving_average

        params = self._params("dlinear")
        self.assertEqual(backbone_of(params), "dlinear")
        energy, mask = self.inputs[1, ..., 0], self.inputs[1, ..., 1]
        padded = torch.cat([energy[:, :1].repeat(1, 2), energy, energy[:, -1:].repeat(1, 2)], 1)
        trend = torch.stack([padded[:, t : t + 5].mean(dim=1) for t in range(24)], dim=1)
        torch.testing.assert_close(moving_average(energy), trend)
        linear = (
            trend @ params["w_trend"][1]
            + params["b_trend"][1]
            + (energy - trend) @ params["w_seasonal"][1]
            + params["b_seasonal"][1]
        )
        expected = _reference_head(params, 1, torch.cat([linear, mask], -1), self.calendar[1])
        actual = forward(params, self.inputs, self.calendar)
        self.assertEqual(tuple(actual.shape), (3, 5, 24))
        torch.testing.assert_close(actual[1], expected)

    def test_helpers_work_for_every_backbone(self) -> None:
        import torch

        from ev_coldstart.model import broadcast, l2_sp, relative_distance

        for backbone in ("gru", "lstm", "dlinear"):
            params = self._params(backbone)
            shared = {k: v[:1] for k, v in params.items()}
            copies = broadcast(shared, 3)
            self.assertEqual(set(copies), set(params))
            torch.testing.assert_close(l2_sp(copies, copies), torch.zeros(3, dtype=torch.float64))
            self.assertEqual(tuple(relative_distance(params, copies).shape), (3,))

    def test_unknown_backbone_rejected(self) -> None:
        from ev_coldstart.replay import TrainSettings

        with self.assertRaises(ValueError):
            TrainSettings(8, 8, 0.01, 8, 1, 1, 4, backbone="tcn")

    def test_replay_uses_the_same_windows_across_variant_batches(self) -> None:
        import numpy as np

        from ev_coldstart import replay

        settings = replay.TrainSettings(
            6, 7, 0.01, 6, 3, 2, 4, backbone="dlinear", window_sampling=replay.WINDOW_SAMPLING
        )
        k, days = 3, 2
        series = np.repeat(np.arange(1, 6, dtype=np.float32)[:, None], (k + days) * 24, 1)
        calendar = np.zeros((5, (k + days) * 24, 32), dtype=np.float32)
        scale = np.ones(5, dtype=np.float32)
        source = {name: value[:1].float() for name, value in self._params("dlinear").items()}
        gather = replay._windows

        def recorded_windows(variants: list[replay.Variant]) -> dict:
            recorded: dict = {}

            def capture(values, calendar_slice, starts):
                for row, window_starts in zip(values, starts):
                    station = int(row[0])
                    recorded.setdefault(station, []).append(window_starts.tolist())
                return gather(values, calendar_slice, starts)

            with patch.object(replay, "_windows", side_effect=capture):
                replay.replay_neural(
                    variants, series, calendar, scale, k, days, source, settings, 3, "cpu"
                )
            return recorded

        free = replay.Variant("M7", "source")
        retention = replay.Variant("M8", "source", 0.2)
        alone = recorded_windows([free])
        grouped = recorded_windows([free, retention])
        self.assertEqual(len(alone), 5)
        self.assertNotEqual(alone[1], alone[2])
        for station, starts in alone.items():
            self.assertEqual(grouped[station], [start for start in starts for _ in range(2)])


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class BackboneSmoke(unittest.TestCase):
    def test_tiny_run_per_backbone(self) -> None:
        import pandas as pd

        from tools import coldstart_e2e

        for backbone in ("lstm", "dlinear"):
            with self.subTest(backbone=backbone), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                csv = root / "hourly.csv"
                write_fixture(csv, stations=12)
                forced = root / "forced.json"
                forced.write_text(json.dumps({"stations": []}))
                cfg = {
                    "salt": "test",
                    "forced_source_file": str(forced),
                    "dev_subset": 3,
                    "seeds": [0],
                    "k_grid": [1, 7],
                    "lambda_grid": [0.01, 1],
                    "train": {
                        "hidden": 8,
                        "head": 8,
                        "lr": 0.01,
                        "batch_windows": 8,
                        "initial_steps": 2,
                        "daily_steps": 1,
                        "chunk_size": 4,
                        "backbone": backbone,
                    },
                    "pretrain": {"steps": 3, "batch": 16},
                    "datasets": {"urbanev": {"files": [str(csv)]}},
                }
                config = root / "cfg.json"
                config.write_text(json.dumps(cfg))
                code = coldstart_e2e.main(
                    [
                        "--config",
                        str(config),
                        "--out",
                        str(root / "runs"),
                        "--data-root",
                        "/",
                        "--device",
                        "cpu",
                    ]
                )
                self.assertEqual(code, 0)
                run = next((root / "runs").iterdir())
                table = pd.read_csv(run / "station_mae.csv")
                self.assertTrue({"M3", "M5", "M7", "M8", "M9"} <= set(table.method))
                self.assertTrue(table.mae.notna().any())


if __name__ == "__main__":
    unittest.main()
