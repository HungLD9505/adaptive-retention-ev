"""Station-batched GRU/LSTM/DLinear with a multi-output head and L2-SP fine-tuning (#139 eq. 4-8).

Every parameter tensor has a leading station axis S, so S independent models train in one
pass. Adam is elementwise and the loss is a sum of per-station losses, so this is exactly
equivalent to training each station separately.
"""

from __future__ import annotations

import math

import torch

INPUT_FEATURES = 2  # scaled energy, presence mask
CALENDAR_FEATURES = 32
HORIZON = 24

BACKBONES = ("gru", "lstm", "dlinear")
DLINEAR_KERNEL = 5  # moving-average kernel, see _dlinear_features

Params = dict[str, torch.Tensor]


def init_params(
    stations: int,
    hidden: int,
    head: int,
    generator: torch.Generator,
    device: str,
    backbone: str = "gru",
) -> Params:
    """PyTorch default initialisation: U(-1/sqrt(fan), 1/sqrt(fan)).

    The backbone is identified by its parameter names (GRU keeps the original names, LSTM
    uses an ``lstm_`` prefix, DLinear has ``w_trend``/``w_seasonal``), so the dict holds
    tensors only and broadcast/l2_sp/relative_distance work unchanged. For DLinear,
    ``hidden`` is unused: the head reads the 24-step DLinear output plus the 24-step mask.
    """

    def uniform(shape: tuple[int, ...], fan: int) -> torch.Tensor:
        bound = 1.0 / math.sqrt(fan)
        return (torch.rand(shape, generator=generator) * 2 - 1).mul_(bound).to(device)

    s, h = stations, hidden
    if backbone == "gru":
        params = {
            "w_input": uniform((s, INPUT_FEATURES, 3 * h), h),
            "w_hidden": uniform((s, h, 3 * h), h),
            "b_input": uniform((s, 3 * h), h),
            "b_hidden": uniform((s, 3 * h), h),
        }
        features = h
    elif backbone == "lstm":
        params = {
            "lstm_w_input": uniform((s, INPUT_FEATURES, 4 * h), h),
            "lstm_w_hidden": uniform((s, h, 4 * h), h),
            "lstm_b_input": uniform((s, 4 * h), h),
            "lstm_b_hidden": uniform((s, 4 * h), h),
        }
        features = h
    elif backbone == "dlinear":
        params = {
            "w_trend": uniform((s, HORIZON, HORIZON), HORIZON),
            "b_trend": uniform((s, HORIZON), HORIZON),
            "w_seasonal": uniform((s, HORIZON, HORIZON), HORIZON),
            "b_seasonal": uniform((s, HORIZON), HORIZON),
        }
        features = 2 * HORIZON
    else:
        raise ValueError(f"unknown backbone {backbone!r}; expected one of {BACKBONES}")
    fan = features + CALENDAR_FEATURES
    params.update(
        {
            "w_head1": uniform((s, fan, head), fan),
            "b_head1": uniform((s, head), fan),
            "w_head2": uniform((s, head, HORIZON), head),
            "b_head2": uniform((s, HORIZON), head),
        }
    )
    return params


def backbone_of(params: Params) -> str:
    """Name of the backbone a parameter dict belongs to."""
    if "lstm_w_hidden" in params:
        return "lstm"
    if "w_trend" in params:
        return "dlinear"
    return "gru"


def broadcast(params: Params, stations: int) -> Params:
    """Copy a shared (S=1) parameter set to S independent trainable copies."""
    return {
        name: value.expand(stations, *value.shape[1:]).clone() for name, value in params.items()
    }


def forward(params: Params, inputs: torch.Tensor, calendar: torch.Tensor) -> torch.Tensor:
    """inputs [S, N, 24, 2], calendar [S, N, 32] -> scaled forecast [S, N, 24]."""
    backbone = backbone_of(params)
    if backbone == "lstm":
        state = _lstm_state(params, inputs)
    elif backbone == "dlinear":
        state = _dlinear_features(params, inputs)
    else:
        state = _gru_state(params, inputs)
    return _head(params, state, calendar)


def _head(params: Params, state: torch.Tensor, calendar: torch.Tensor) -> torch.Tensor:
    """Two-layer MLP on [backbone features; calendar] shared by every backbone (#139 eq. 5)."""
    features_out = torch.cat([state, calendar], dim=-1)
    hidden = torch.relu(torch.baddbmm(params["b_head1"][:, None], features_out, params["w_head1"]))
    return torch.baddbmm(params["b_head2"][:, None], hidden, params["w_head2"])


def _gru_state(params: Params, inputs: torch.Tensor) -> torch.Tensor:
    """Final GRU hidden state [S, N, H]."""
    s, n, steps, features = inputs.shape
    hidden_size = params["w_hidden"].shape[1]
    gates_x = torch.baddbmm(
        params["b_input"][:, None], inputs.reshape(s, n * steps, features), params["w_input"]
    ).reshape(s, n, steps, -1)
    state = inputs.new_zeros(s, n, hidden_size)
    # unbind (not gates_x[:, :, t]) so the backward pass stacks once instead of
    # materialising a full-size zero tensor per time step.
    for gx in gates_x.unbind(dim=2):
        gh = torch.baddbmm(params["b_hidden"][:, None], state, params["w_hidden"])
        rx, zx, nx = gx.chunk(3, dim=-1)
        rh, zh, nh = gh.chunk(3, dim=-1)
        reset = torch.sigmoid(rx + rh)
        update = torch.sigmoid(zx + zh)
        candidate = torch.tanh(nx + reset * nh)
        state = candidate + update * (state - candidate)
    return state


def _lstm_state(params: Params, inputs: torch.Tensor) -> torch.Tensor:
    """Final LSTM hidden state [S, N, H]; PyTorch gate order i, f, g, o with two biases."""
    s, n, steps, features = inputs.shape
    hidden_size = params["lstm_w_hidden"].shape[1]
    gates_x = torch.baddbmm(
        params["lstm_b_input"][:, None],
        inputs.reshape(s, n * steps, features),
        params["lstm_w_input"],
    ).reshape(s, n, steps, -1)
    state = inputs.new_zeros(s, n, hidden_size)
    cell = inputs.new_zeros(s, n, hidden_size)
    for gx in gates_x.unbind(dim=2):  # unbind: see _gru_state
        gates = gx + torch.baddbmm(params["lstm_b_hidden"][:, None], state, params["lstm_w_hidden"])
        i, f, g, o = gates.chunk(4, dim=-1)
        cell = torch.sigmoid(f) * cell + torch.sigmoid(i) * torch.tanh(g)
        state = torch.sigmoid(o) * torch.tanh(cell)
    return state


def moving_average(series: torch.Tensor, kernel: int = DLINEAR_KERNEL) -> torch.Tensor:
    """Centred moving average over the last axis with replicate padding (same length)."""
    pad = (kernel - 1) // 2
    padded = torch.cat(
        [series[..., :1].expand(*series.shape[:-1], pad), series]
        + [series[..., -1:].expand(*series.shape[:-1], kernel - 1 - pad)],
        dim=-1,
    )
    return padded.unfold(-1, kernel, 1).mean(dim=-1)


def _dlinear_features(params: Params, inputs: torch.Tensor) -> torch.Tensor:
    """DLinear (Zeng et al. 2023) output on the energy channel, plus the mask: [S, N, 48].

    The series is split into trend = moving average and seasonal = series - trend, and each
    component goes through its own linear map 24 -> 24; the two are summed. Zeng et al. use
    kernel 25, which is longer than the 24-step input, so kernel 5 with replicate padding is
    used here. The mask channel and the calendar enter through the shared MLP head.
    """
    energy, mask = inputs[..., 0], inputs[..., 1]
    trend = moving_average(energy)
    seasonal = energy - trend
    linear = torch.baddbmm(params["b_trend"][:, None], trend, params["w_trend"])
    linear = torch.baddbmm(params["b_seasonal"][:, None], seasonal, params["w_seasonal"]) + linear
    return torch.cat([linear, mask], dim=-1)


def l1_per_station(
    prediction: torch.Tensor, target: torch.Tensor, mask: torch.Tensor
) -> torch.Tensor:
    """Mean absolute error over valid target cells, one value per station."""
    error = (prediction - target).abs() * mask
    return error.sum(dim=(1, 2)) / mask.sum(dim=(1, 2)).clamp_min(1.0)


def l2_sp(params: Params, anchor: Params) -> torch.Tensor:
    """||theta - theta_src||^2 per station (Li, Grandvalet & Davoine 2018)."""
    total = 0.0
    for name, value in params.items():
        total = total + (value - anchor[name]).pow(2).flatten(1).sum(dim=1)
    return total


def relative_distance(params: Params, anchor: Params) -> torch.Tensor:
    """r = ||theta - theta_src|| / ||theta_src|| per station (#139 eq. 13)."""
    num = l2_sp(params, anchor)
    den = sum(v.pow(2).flatten(1).sum(dim=1) for v in anchor.values())
    return (num / den).sqrt()
