"""Source pretraining and the prequential cold-start replay for every method row (#139 §4-5).

Causality: at evaluation day tau the model has the k prefix days plus days 0..tau-1, it trains
on exactly that, then forecasts day tau. Day tau's labels are only used from day tau+1 on.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass

import numpy as np
import torch

from ev_coldstart.model import (
    BACKBONES,
    Params,
    broadcast,
    forward,
    init_params,
    l1_per_station,
    l2_sp,
    relative_distance,
)

HOURS = 24
WINDOW = 2 * HOURS
LEGACY_WINDOW_SAMPLING = "chunk-v1"
WINDOW_SAMPLING = "station-seed-k-v1"
# "dataset": one source model on all source stations (CHARGED pools its cities; dev-v1..v3).
# "city": one source model per city, so targets transfer from same-city stations (#139 RQ1).
SOURCE_SCOPES = ("dataset", "city")
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrainSettings:
    hidden: int
    head: int
    lr: float
    batch_windows: int
    initial_steps: int
    daily_steps: int
    chunk_size: int
    amp: bool = False  # fp16 autocast for the forward pass on CUDA (declared in the config)
    backbone: str = "gru"  # "gru", "lstm" or "dlinear" (#139 eq. 4, chosen on dev)
    window_sampling: str = LEGACY_WINDOW_SAMPLING

    def __post_init__(self) -> None:
        if self.backbone not in BACKBONES:
            raise ValueError(f"unknown backbone {self.backbone!r}; expected one of {BACKBONES}")
        if self.window_sampling not in (LEGACY_WINDOW_SAMPLING, WINDOW_SAMPLING):
            raise ValueError(f"unknown window sampling scheme {self.window_sampling!r}")


@dataclass(frozen=True)
class Variant:
    """One neural row: initialisation and the lambda rule."""

    name: str
    init: str  # "random" (M3) or "source"
    lam: float = 0.0
    schedule: tuple[tuple[float, float], ...] | None = None  # M9: (log n_i, log lambda_i)
    trains: bool = True

    def lam_at(self, days: int) -> float:
        if self.schedule is None:
            return self.lam
        xs = [p[0] for p in self.schedule]
        ys = [p[1] for p in self.schedule]
        return float(np.exp(np.interp(np.log(days), xs, ys)))  # clamps beyond the last k


def mean_abs_scale(values: np.ndarray) -> np.ndarray:
    """c_s = mean |y| over valid hours, 1 if zero or empty (#139 eq. 2)."""
    flat = values.reshape(len(values), -1)
    with np.errstate(all="ignore"):
        scale = np.nanmean(np.abs(flat), axis=1)
    scale[~(scale > 0)] = 1.0
    return scale.astype(np.float32)


def _windows(series: torch.Tensor, calendar: torch.Tensor, starts: torch.Tensor):
    """Gather input/target windows: series [S, L], calendar [S, L, 32], starts [S, B]."""
    offsets = starts[..., None] + torch.arange(WINDOW, device=series.device)
    s = series.shape[0]
    window = series.gather(1, offsets.reshape(s, -1)).reshape(*starts.shape, WINDOW)
    present = torch.isfinite(window)
    filled = torch.nan_to_num(window, nan=0.0)
    inputs = torch.stack([filled[..., :HOURS], present[..., :HOURS].float()], dim=-1)
    cal_index = (starts + HOURS)[..., None].expand(-1, -1, calendar.shape[-1])
    cal = calendar.gather(1, cal_index)
    return inputs, cal, filled[..., HOURS:], present[..., HOURS:].float()


def pretrain_source(
    series: np.ndarray,
    calendar: np.ndarray,
    settings: TrainSettings,
    steps: int,
    batch: int,
    seed: int,
    device: str,
) -> tuple[Params, list[float]]:
    """One shared model on all source stations, pre-T0 only. series [N, L] scaled, calendar [N, L, 32]."""
    generator = torch.Generator().manual_seed(seed)
    params = init_params(
        1, settings.hidden, settings.head, generator, device, backbone=settings.backbone
    )
    for value in params.values():
        value.requires_grad_(True)
    optimizer = _adam(params, settings.lr, device)
    amp = _amp_on(settings, device)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    data = torch.tensor(series, device=device)
    cal = torch.tensor(calendar, device=device)
    n, length = data.shape
    losses = []
    rng = torch.Generator(device="cpu").manual_seed(seed + 1)
    for step in range(steps):
        rows = torch.randint(0, n, (batch,), generator=rng).to(device)
        starts = torch.randint(0, length - WINDOW + 1, (batch,), generator=rng).to(device)
        offsets = starts[:, None] + torch.arange(WINDOW, device=device)
        window = data[rows[:, None], offsets]
        present = torch.isfinite(window)
        filled = torch.nan_to_num(window, nan=0.0)
        inputs = torch.stack([filled[:, :HOURS], present[:, :HOURS].float()], dim=-1)
        target, mask = filled[:, HOURS:], present[:, HOURS:].float()
        z = cal[rows, starts + HOURS]
        with torch.autocast("cuda", dtype=torch.float16, enabled=amp):
            prediction = forward(
                params, inputs.reshape(1, batch, HOURS, 2), z.reshape(1, batch, -1)
            )
        loss = l1_per_station(
            prediction.float(), target.reshape(1, batch, HOURS), mask.reshape(1, batch, HOURS)
        ).sum()
        _backward_step(loss, optimizer, scaler)
        if step % 100 == 0 or step == steps - 1:
            losses.append(float(loss))
            LOGGER.info("pretrain step %d loss %.4f", step, float(loss))
    return {k: v.detach() for k, v in params.items()}, losses


def source_groups(cities: np.ndarray, scope: str) -> np.ndarray:
    """Source group of each station: its city, or one group "*" for the whole dataset."""
    if scope == "city":
        return np.asarray(cities, dtype=str)
    if scope == "dataset":
        return np.full(len(cities), "*")
    raise ValueError(f"unknown source scope {scope!r}; expected one of {SOURCE_SCOPES}")


def pretrain_steps(stations: int, length: int, epochs: float, batch: int) -> int:
    """Steps for `epochs` passes over the pre-T0 training windows of one source group."""
    windows = stations * max(length - WINDOW + 1, 0)
    return max(1, math.ceil(epochs * windows / batch))


def check_pretrain(pretrain: dict) -> None:
    """A per-city source needs its length in epochs; a fixed step count ignores pool size."""
    scope = pretrain.get("source_scope", "dataset")
    if scope not in SOURCE_SCOPES:
        raise ValueError(f"unknown source scope {scope!r}; expected one of {SOURCE_SCOPES}")
    if ("steps" in pretrain) == ("epochs" in pretrain):
        raise ValueError("pretrain needs exactly one of 'steps' and 'epochs'")
    if scope == "city" and "steps" in pretrain:
        raise ValueError("a per-city source sets its length in 'epochs', not a fixed 'steps'")


def pretrain_sources(
    series: np.ndarray,
    calendar: np.ndarray,
    groups: np.ndarray,
    settings: TrainSettings,
    pretrain: dict,
    seed: int,
    device: str,
) -> tuple[Params, list[str], dict[str, dict]]:
    """Pretrain one source model per group and stack them on the station axis.

    Returns the stacked parameters [G, ...], the group names in stack order and a log with each
    group's station count, steps and losses. Each group trains only on its own pre-T0 stations.
    """
    check_pretrain(pretrain)
    names = sorted(set(groups.tolist()))
    stacked: list[Params] = []
    log: dict[str, dict] = {}
    for name in names:
        rows = groups == name
        stations, length = int(rows.sum()), series.shape[1]
        if "steps" in pretrain:
            steps = pretrain["steps"]
        else:
            steps = pretrain_steps(stations, length, pretrain["epochs"], pretrain["batch"])
        params, losses = pretrain_source(
            series[rows], calendar[rows], settings, steps, pretrain["batch"], seed, device
        )
        stacked.append(params)
        log[name] = {"stations": stations, "steps": int(steps), "loss": losses}
    params = {key: torch.cat([p[key] for p in stacked]) for key in stacked[0]}
    return params, names, log


def source_rows(groups: np.ndarray, names: list[str]) -> np.ndarray:
    """Index into the stacked sources for each target station ("*" maps every station to 0)."""
    if names == ["*"]:
        return np.zeros(len(groups), dtype=np.int64)
    position = {name: i for i, name in enumerate(names)}
    missing = sorted(set(groups.tolist()) - set(position))
    if missing:
        raise ValueError(f"no source model for target groups {missing}")
    return np.array([position[g] for g in groups], dtype=np.int64)


def _amp_on(settings: TrainSettings, device: str) -> bool:
    return settings.amp and str(device).startswith("cuda")


def _backward_step(loss, optimizer, scaler) -> None:
    optimizer.zero_grad()
    scaler.scale(loss).backward()
    scaler.step(optimizer)
    scaler.update()


def _adam(params: Params, lr: float, device: str) -> torch.optim.Adam:
    fused = str(device).startswith("cuda")
    return torch.optim.Adam(params.values(), lr=lr, fused=fused)


def _train(
    params,
    anchor,
    lam,
    series,
    calendar,
    available,
    steps,
    settings,
    optimizer,
    rng,
    local,
    scaler,
):
    """local[row] = index of the row's station inside the chunk; its variants share windows."""
    pairs = available - WINDOW + 1
    if pairs <= 0 or steps <= 0:
        return
    if isinstance(rng, torch.Generator):
        shape = (int(local.max()) + 1, settings.batch_windows)
        draws = (torch.randint(0, pairs, shape, generator=rng) for _ in range(steps))
    else:
        draws = np.stack(
            [stream.integers(pairs, size=(steps, settings.batch_windows)) for stream in rng],
            axis=1,
        )
    for draw in draws:
        starts = torch.as_tensor(draw, device=series.device)[local]
        inputs, z, target, mask = _windows(series[:, :available], calendar[:, :available], starts)
        with torch.autocast("cuda", dtype=torch.float16, enabled=scaler.is_enabled()):
            prediction = forward(params, inputs, z)
        loss = l1_per_station(prediction.float(), target, mask)
        if anchor is not None:
            loss = loss + lam * l2_sp(params, anchor)
        _backward_step(loss.sum(), optimizer, scaler)


def replay_neural(
    variants: list[Variant],
    series: np.ndarray,
    calendar: np.ndarray,
    scale: np.ndarray,
    k: int,
    eval_days: int,
    source: Params,
    settings: TrainSettings,
    seed: int,
    device: str,
    distances: dict[str, np.ndarray] | None = None,
    source_index: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Replay every variant on S stations. series [S, (k+E)*24] scaled from T0-k; returns kWh [S, E, 24].

    If a dict is passed as distances, it receives each variant's per-station retention distance
    r (#139 eq. 13) of the final parameters against the source model.

    source holds one model ([1, ...]) shared by every station, or G stacked models with
    source_index[s] naming the model of station s; that model is both its start and its L2-SP
    anchor, so a station only ever transfers from its own source group.
    """
    s = series.shape[0]
    groups = next(iter(source.values())).shape[0]
    if source_index is None and groups != 1:
        raise ValueError(f"{groups} stacked source models need a source_index per station")
    if source_index is not None and (
        len(source_index) != s or source_index.min() < 0 or source_index.max() >= groups
    ):
        raise ValueError("source_index must give a valid source model for every station")
    index = None if source_index is None else torch.as_tensor(source_index, device=device)
    jobs = [(v, i) for i in range(s) for v in variants]
    out = {v.name: np.zeros((s, eval_days, HOURS), dtype=np.float32) for v in variants}
    if distances is not None:
        distances.update({v.name: np.zeros(s) for v in variants})
    chunk_size = max(1, settings.chunk_size // len(variants)) * len(variants)
    for start in range(0, len(jobs), chunk_size):
        chunk = jobs[start : start + chunk_size]
        rows = torch.tensor([i for _, i in chunk], device=device)
        local = rows - rows.min()
        data = torch.tensor(series, device=device)[rows]
        cal = torch.tensor(calendar, device=device)[rows]
        c = torch.tensor(scale, device=device)[rows]
        generator = torch.Generator().manual_seed(seed * 1009 + k)
        random_init = init_params(
            len(chunk), settings.hidden, settings.head, generator, device, settings.backbone
        )
        if index is None:
            from_source = broadcast(source, len(chunk))
        else:
            from_source = {name: value[index[rows]].clone() for name, value in source.items()}
        is_random = torch.tensor([v.init == "random" for v, _ in chunk], device=device)
        params = {}
        for name in from_source:
            pick = is_random.view(-1, *[1] * (from_source[name].dim() - 1))
            params[name] = (
                torch.where(pick, random_init[name], from_source[name]).clone().requires_grad_(True)
            )
        anchor = {name: value.detach() for name, value in from_source.items()}
        trains = torch.tensor([v.trains for v, _ in chunk], device=device, dtype=torch.float32)
        optimizer = _adam(params, settings.lr, device)
        scaler = torch.amp.GradScaler("cuda", enabled=_amp_on(settings, device))
        # Replay groups have different variant counts. Give each station its own stream so
        # batching cannot change its windows across free, constant-lambda and scheduled runs.
        if settings.window_sampling == WINDOW_SAMPLING:
            rng = [
                np.random.default_rng([seed, k, station])
                for station in range(chunk[0][1], chunk[-1][1] + 1)
            ]
        else:
            rng = torch.Generator().manual_seed(seed * 7919 + k * 101 + start)
        frozen_rows = not bool(trains.all())
        adapted = False
        chunk_started = time.time()
        for day in range(eval_days):
            if day % 30 == 0:
                LOGGER.info(
                    "k=%d chunk %d day %d/%d %.0fs",
                    k,
                    start // chunk_size + 1,
                    day,
                    eval_days,
                    time.time() - chunk_started,
                )
            available = (k + day) * HOURS
            lam = torch.tensor([v.lam_at(k + day) for v, _ in chunk], device=device)
            has_pairs = available - WINDOW + 1 > 0
            # The first day with training pairs gets the initial fit (k=1 has none on day 0).
            steps = settings.daily_steps if adapted else settings.initial_steps
            if bool(trains.any()) and has_pairs:
                before = {n: p.detach().clone() for n, p in params.items()} if frozen_rows else None
                _train(
                    params,
                    anchor,
                    lam,
                    data,
                    cal,
                    available,
                    steps,
                    settings,
                    optimizer,
                    rng,
                    local,
                    scaler,
                )
                adapted = True
                if before is not None:
                    with torch.no_grad():  # rows that never train (M5) keep their weights
                        for n, p in params.items():
                            keep = trains.view(-1, *[1] * (p.dim() - 1))
                            p.copy_(keep * p + (1 - keep) * before[n])
            with torch.no_grad():
                last = data[:, available - HOURS : available]
                inputs = torch.stack(
                    [torch.nan_to_num(last, nan=0.0), torch.isfinite(last).float()], dim=-1
                )
                z = cal[:, available]
                pred = forward(params, inputs[:, None], z[:, None])[:, 0]
                kwh = (pred * c[:, None]).clamp_min(0.0).cpu().numpy()
            for row, (variant, station) in enumerate(chunk):
                out[variant.name][station, day] = kwh[row]
        if distances is not None:
            with torch.no_grad():
                r = relative_distance(params, anchor).cpu().numpy()
            for row, (variant, station) in enumerate(chunk):
                distances[variant.name][station] = r[row]
        LOGGER.info(
            "k=%d chunk %d/%d done",
            k,
            start // chunk_size + 1,
            -(-len(jobs) // chunk_size),
        )
    return out


def replay_naive(values: np.ndarray, t0: int, k: int, eval_days: int) -> dict[str, np.ndarray]:
    """M1 (lag 24 h) and M2 (lag 168 h, lag 24 h before day 7 or when lag 168 h is missing)."""
    m1 = values[:, t0 - 1 : t0 - 1 + eval_days]
    m2 = np.empty_like(m1)
    for day in range(eval_days):
        week = values[:, t0 + day - 7] if day - 7 >= -k else np.full_like(m1[:, day], np.nan)
        m2[:, day] = np.where(np.isfinite(week), week, m1[:, day])
    return {"M1": m1, "M2": m2}


def replay_chronos(
    pipeline, values: np.ndarray, t0: int, k: int, eval_days: int, batch: int
) -> np.ndarray:
    """M11: Chronos-2 zero-shot median with all labels known so far as context.

    All (station, day) contexts go to one predict call; Chronos batches them internally.
    """
    flat = values.reshape(len(values), -1)
    contexts = [
        torch.tensor(row[(t0 - k) * HOURS : (t0 + day) * HOURS])
        for row in flat
        for day in range(eval_days)
    ]
    _, median = pipeline.predict_quantiles(
        contexts, prediction_length=HOURS, quantile_levels=[0.5], batch_size=batch
    )
    forecast = np.stack([m.reshape(-1).float().cpu().numpy() for m in median])
    return np.clip(forecast, 0, None).reshape(len(values), eval_days, HOURS)
