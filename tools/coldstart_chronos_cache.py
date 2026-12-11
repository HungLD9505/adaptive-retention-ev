"""Optional on-disk cache of Chronos-2 zero-shot forecasts (M11) shared by cold-start jobs (#141).

M11 does not depend on the seed: ev_coldstart.replay.replay_chronos takes the quantile head's
median from Chronos2Pipeline.predict_quantiles, which is a direct quantile forecast with no
sampling. Jobs that run different seeds of the same (dataset, k) can therefore reuse one forecast.
The key hashes everything replay_chronos reads (the scored stations' values, t0, k, the number of
eval days, the model name and the predict batch size), so a cache entry is never used for other
inputs. Entries are written atomically (temporary file, then rename) and never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np


def chronos_key(values: np.ndarray, t0: int, k: int, eval_days: int, model: str, batch: int) -> str:
    """SHA-256 over the forecast inputs; values are hashed with dtype and shape."""
    data = np.ascontiguousarray(values)
    digest = hashlib.sha256()
    header = {
        "dtype": str(data.dtype),
        "shape": list(data.shape),
        "t0": int(t0),
        "k": int(k),
        "eval_days": int(eval_days),
        "model": model,
        "batch": int(batch),
    }
    digest.update(json.dumps(header, sort_keys=True).encode())
    digest.update(data.tobytes())
    return digest.hexdigest()


def cached_forecast(
    cache_dir: Path | None,
    dataset: str,
    key: str,
    expected_shape: tuple[int, ...],
    compute: Callable[[], np.ndarray],
) -> tuple[np.ndarray, dict]:
    """Load the forecast for key from cache_dir, or compute it (and store it when caching).

    Returns the forecast and a record for the manifest: key, cache status ("off", "hit" or
    "stored") and the file used.
    """
    if cache_dir is None:
        return compute(), {"key": key, "cache": "off"}
    path = Path(cache_dir) / f"{dataset}_{key}.npy"
    if path.exists():
        forecast = np.load(path)
        if forecast.shape != expected_shape:
            raise ValueError(f"{path} has shape {forecast.shape}, expected {expected_shape}")
        return forecast, {"key": key, "cache": "hit", "file": str(path)}
    forecast = compute()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=path.parent, suffix=".npy.tmp")
    with os.fdopen(handle, "wb") as out:
        np.save(out, forecast)
    if path.exists():  # another job stored it meanwhile; keep the first entry
        os.unlink(tmp)
    else:
        os.replace(tmp, path)
    return forecast, {"key": key, "cache": "stored", "file": str(path)}
