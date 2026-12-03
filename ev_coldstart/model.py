"""Station-batched GRU with a multi-output head and L2-SP fine-tuning (#139 eq. 4-8).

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

Params = dict[str, torch.Tensor]


def init_params(
    stations: int, hidden: int, head: int, generator: torch.Generator, device: str
) -> Params:
    """PyTorch default initialisation: U(-1/sqrt(fan), 1/sqrt(fan))."""

    def uniform(shape: tuple[int, ...], fan: int) -> torch.Tensor:
        bound = 1.0 / math.sqrt(fan)
        return (torch.rand(shape, generator=generator) * 2 - 1).mul_(bound).to(device)

    s, h = stations, hidden
    return {
        "w_input": uniform((s, INPUT_FEATURES, 3 * h), h),
        "w_hidden": uniform((s, h, 3 * h), h),
        "b_input": uniform((s, 3 * h), h),
        "b_hidden": uniform((s, 3 * h), h),
        "w_head1": uniform((s, h + CALENDAR_FEATURES, head), h + CALENDAR_FEATURES),
        "b_head1": uniform((s, head), h + CALENDAR_FEATURES),
        "w_head2": uniform((s, head, HORIZON), head),
        "b_head2": uniform((s, HORIZON), head),
    }


def broadcast(params: Params, stations: int) -> Params:
    """Copy a shared (S=1) parameter set to S independent trainable copies."""
    return {
        name: value.expand(stations, *value.shape[1:]).clone() for name, value in params.items()
    }


def forward(params: Params, inputs: torch.Tensor, calendar: torch.Tensor) -> torch.Tensor:
    """inputs [S, N, 24, 2], calendar [S, N, 32] -> scaled forecast [S, N, 24]."""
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
    features_out = torch.cat([state, calendar], dim=-1)
    hidden = torch.relu(torch.baddbmm(params["b_head1"][:, None], features_out, params["w_head1"]))
    return torch.baddbmm(params["b_head2"][:, None], hidden, params["w_head2"])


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
