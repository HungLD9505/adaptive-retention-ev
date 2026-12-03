"""Time one station-batched training step on the GPU under a few settings (#141 speed check)."""

from __future__ import annotations

import time

import torch

from ev_coldstart.model import forward, init_params, l1_per_station, l2_sp
from ev_coldstart.replay import WINDOW, _windows


def time_step(stations: int, batch: int, amp: bool, steps: int = 20) -> float:
    device = "cuda"
    params = init_params(stations, 64, 64, torch.Generator().manual_seed(0), device)
    for value in params.values():
        value.requires_grad_(True)
    anchor = {k: v.detach().clone() for k, v in params.items()}
    optimizer = torch.optim.Adam(params.values(), lr=1e-3, fused=True)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    length = 24 * 100
    series = torch.randn(stations, length, device=device)
    calendar = torch.rand(stations, length, 32, device=device)
    lam = torch.full((stations,), 0.1, device=device)

    def step() -> None:
        starts = torch.randint(0, length - WINDOW + 1, (stations, batch), device=device)
        inputs, z, target, mask = _windows(series, calendar, starts)
        with torch.autocast("cuda", dtype=torch.float16, enabled=amp):
            loss = l1_per_station(forward(params, inputs, z), target, mask)
        loss = loss.float() + lam * l2_sp(params, anchor)
        optimizer.zero_grad()
        scaler.scale(loss.sum()).backward()
        scaler.step(optimizer)
        scaler.update()

    for _ in range(3):
        step()
    torch.cuda.synchronize()
    started = time.time()
    for _ in range(steps):
        step()
    torch.cuda.synchronize()
    return (time.time() - started) / steps


def main() -> None:
    print(torch.cuda.get_device_name(0))
    for stations, batch, amp in [
        (396, 128, False),
        (396, 128, True),
        (396, 64, False),
        (396, 64, True),
        (1100, 64, True),
    ]:
        print(
            f"S={stations} B={batch} amp={amp}: {time_step(stations, batch, amp) * 1000:.0f} ms/step"
        )
    from torch.profiler import ProfilerActivity, profile

    with profile(activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA]) as prof:
        time_step(396, 128, False, steps=3)
    print(prof.key_averages().table(sort_by="cuda_time_total", row_limit=12))


if __name__ == "__main__":
    main()
