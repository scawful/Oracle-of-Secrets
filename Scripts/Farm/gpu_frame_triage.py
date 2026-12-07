#!/usr/bin/env python3
"""CUDA-accelerated (with NumPy & pure-Pillow CPU fallbacks) batch SNES screenshot triage.

Scores directories of 256x224 SNES PNG frames in parallel for:
  - blank_screen:    black/blank or single-color flat frames
  - hud_anomaly:     HUD band (y < 24) corruption, garbage, or tearing spikes
  - tile_glitch:     abnormal 8x8 tile-seam discontinuities, void-vs-busy tearing
                     (e.g. garbled WindBell $0147 rooms), or scrambled VRAM noise
  - stuck_duplicate: consecutive identical / near-identical frames in a sequence

Usage:
  python3 Scripts/Farm/gpu_frame_triage.py <path_or_dir> [...] [--device auto|cuda|cpu]
          [--batch-size 64] [--json-out report.json] [--only-flagged]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
import math
from pathlib import Path
import sys
import time
from typing import Iterable, Sequence

from PIL import Image

try:
    import numpy as np
except ImportError:  # pragma: no cover - bare system Python fallback
    np = None

try:
    import torch
except ImportError:  # pragma: no cover - CPU-only hosts
    torch = None


SNES_W = 256
SNES_H = 224
HUD_ROWS = 24


@dataclass
class FrameScore:
    path: str
    width: int
    height: int
    backend: str
    black_frac: float
    mean_luma: float
    luma_std: float
    seam_ratio: float
    hard_seam_excess: float
    black_busy_adj: float
    hf_energy: float
    luma_entropy: float
    hud_seam_ratio: float
    hud_hf_energy: float
    hud_black_frac: float
    hud_busy_frac: float
    prev_mae: float | None
    flags: list[str]
    glitch_score: float

    @property
    def flagged(self) -> bool:
        return bool(self.flags)


def select_backend(requested: str = "auto") -> str:
    req = (requested or "auto").lower()
    if req == "cuda":
        if torch is None or not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but torch.cuda.is_available() is False")
        return "cuda"
    if req == "auto":
        if torch is not None and torch.cuda.is_available():
            return "cuda"
        if np is not None:
            return "numpy"
        return "pillow"
    if req in ("cpu", "numpy"):
        return "numpy" if np is not None else "pillow"
    if req == "pillow":
        return "pillow"
    raise ValueError(f"Unknown backend/device: {requested!r}")


def collect_pngs(inputs: Sequence[str | Path], *, skip_contact_sheets: bool = True) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw).expanduser().resolve()
        if p.is_file() and p.suffix.lower() == ".png":
            if p not in seen:
                seen.add(p)
                found.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*.png")):
                if skip_contact_sheets and "contact_sheet" in child.name.lower():
                    continue
                rc = child.resolve()
                if rc not in seen:
                    seen.add(rc)
                    found.append(rc)
    return found


def _load_rgb_256x224(path: Path) -> tuple[Image.Image, int, int]:
    im = Image.open(path).convert("RGB")
    w, h = im.size
    if (w, h) != (SNES_W, SNES_H):
        im = im.resize((SNES_W, SNES_H), Image.Resampling.NEAREST)
    return im, w, h


def _classify_metrics(
    *,
    black_frac: float,
    mean_luma: float,
    luma_std: float,
    seam_ratio: float,
    hard_seam_excess: float,
    black_busy_adj: float,
    hf_energy: float,
    luma_entropy: float,
    hud_seam_ratio: float,
    hud_hf_energy: float,
    hud_black_frac: float,
    hud_busy_frac: float,
    prev_mae: float | None,
) -> tuple[list[str], float]:
    flags: list[str] = []
    score = 0.0

    # 1. Black / blank / flat screen
    if black_frac >= 0.92 or luma_std < 0.015:
        flags.append("blank_screen")
        score = max(score, 1.0)
    else:
        # 2. Abnormal 8x8 tile-seam / entropy / void-tearing glitch
        torn_tilemap = (
            seam_ratio >= 1.30
            and hard_seam_excess >= 0.045
            and black_busy_adj >= 0.015
            and black_frac >= 0.12
        )
        scrambled_vram = (hf_energy >= 0.19) or (hf_energy >= 0.15 and seam_ratio >= 1.45)
        if torn_tilemap or scrambled_vram:
            flags.append("tile_glitch")
            s = min(
                1.0,
                0.55
                + max(0.0, seam_ratio - 1.25) * 0.45
                + max(0.0, black_busy_adj) * 4.0
                + max(0.0, hf_energy - 0.16) * 1.5,
            )
            score = max(score, s)

        # 3. HUD band (y < 24) corruption / anomaly
        # Flag when HUD strip exhibits extreme high-frequency pixel garbage, OR
        # HUD tile-seam tearing combined with broken playfield/HUD clutter.
        hud_scrambled = hud_hf_energy >= 0.24
        hud_torn = (
            hud_seam_ratio >= 1.85
            and hud_busy_frac >= 0.55
            and (black_busy_adj >= 0.015 or hud_hf_energy >= 0.19)
        )
        hud_all_white_or_flat_noise = hud_black_frac >= 0.995 and mean_luma > 0.20 and luma_std > 0.10
        if hud_scrambled or hud_torn or hud_all_white_or_flat_noise:
            flags.append("hud_anomaly")
            s = min(1.0, 0.50 + max(0.0, hud_seam_ratio - 1.5) * 0.25 + max(0.0, hud_hf_energy - 0.18) * 2.0)
            score = max(score, s)

    # 4. Stuck / duplicate consecutive frame in the same directory
    if prev_mae is not None and prev_mae <= 0.002:
        flags.append("stuck_duplicate")
        score = max(score, 0.45)

    return flags, round(float(score), 4)


def _score_batch_torch(
    imgs: list[tuple[Path, int, int, bytes]],
    device: str,
    prev_same_dir: list[bool],
) -> list[FrameScore]:
    assert torch is not None
    dev = torch.device(device)
    n = len(imgs)
    # Build uint8 batch tensor (N, 224, 256, 3) on CPU then single H2D transfer
    raw_joined = b"".join(x[3] for x in imgs)
    buf = torch.frombuffer(bytearray(raw_joined), dtype=torch.uint8).reshape(n, SNES_H, SNES_W, 3)
    rgb = buf.to(dev, dtype=torch.float32, non_blocking=True) / 255.0

    luma = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]  # (N, 224, 256)
    black_frac = (luma < 0.03).float().mean(dim=(1, 2))
    mean_luma = luma.mean(dim=(1, 2))
    luma_std = luma.std(dim=(1, 2), unbiased=False)

    # Gradients along x and y
    dlx = (luma[:, :, 1:] - luma[:, :, :-1]).abs()  # (N, 224, 255)
    dly = (luma[:, 1:, :] - luma[:, :-1, :]).abs()  # (N, 223, 256)

    v_seam_idx = torch.arange(7, SNES_W - 1, 8, device=dev)
    v_int_mask = torch.ones(SNES_W - 1, dtype=torch.bool, device=dev)
    v_int_mask[v_seam_idx] = False
    h_seam_idx = torch.arange(7, SNES_H - 1, 8, device=dev)
    h_int_mask = torch.ones(SNES_H - 1, dtype=torch.bool, device=dev)
    h_int_mask[h_seam_idx] = False

    v_seam = dlx[:, :, v_seam_idx].mean(dim=(1, 2))
    v_int = dlx[:, :, v_int_mask].mean(dim=(1, 2))
    h_seam = dly[:, h_seam_idx, :].mean(dim=(1, 2))
    h_int = dly[:, h_int_mask, :].mean(dim=(1, 2))
    seam_ratio = (v_seam + h_seam) / torch.clamp(v_int + h_int, min=1e-6)

    # Hard seam jumps (> 0.25 luma)
    hard_v_seam = (dlx[:, :, v_seam_idx] > 0.25).float().sum(dim=(1, 2))
    hard_h_seam = (dly[:, h_seam_idx, :] > 0.25).float().sum(dim=(1, 2))
    hard_v_int = (dlx[:, :, v_int_mask] > 0.25).float().sum(dim=(1, 2))
    hard_h_int = (dly[:, h_int_mask, :] > 0.25).float().sum(dim=(1, 2))
    seam_denom = float(SNES_H * len(v_seam_idx) + len(h_seam_idx) * SNES_W)
    int_denom = float(SNES_H * int(v_int_mask.sum().item()) + int(h_int_mask.sum().item()) * SNES_W)
    hard_seam_excess = (hard_v_seam + hard_h_seam) / seam_denom - (hard_v_int + hard_h_int) / int_denom

    # High-frequency pixel energy (mean absolute Laplacian-like pixel delta)
    hf_energy = 0.5 * (dlx.mean(dim=(1, 2)) + dly.mean(dim=(1, 2)))

    # 8x8 tile grid (N, 28, 32, 8, 8)
    tiles = luma.reshape(n, 28, 8, 32, 8).permute(0, 1, 3, 2, 4)
    tile_mean = tiles.mean(dim=(3, 4))  # (N, 28, 32)
    tile_std = tiles.std(dim=(3, 4), unbiased=False)  # (N, 28, 32)

    pf_blk = tile_mean[:, 4:26, :] < 0.02
    pf_busy = tile_std[:, 4:26, :] > 0.16
    adj_h = (pf_blk[:, :, :-1] & pf_busy[:, :, 1:]) | (pf_busy[:, :, :-1] & pf_blk[:, :, 1:])
    adj_v = (pf_blk[:, :-1, :] & pf_busy[:, 1:, :]) | (pf_busy[:, :-1, :] & pf_blk[:, 1:, :])
    tot_adj = float(adj_h.shape[1] * adj_h.shape[2] + adj_v.shape[1] * adj_v.shape[2])
    black_busy_adj = (adj_h.float().sum(dim=(1, 2)) + adj_v.float().sum(dim=(1, 2))) / tot_adj

    # Quantized luma Shannon entropy (32 bins)
    q = torch.clamp((luma * 31.999).long(), 0, 31).reshape(n, -1)
    hist = torch.zeros(n, 32, device=dev, dtype=torch.float32)
    hist.scatter_add_(1, q, torch.ones_like(q, dtype=torch.float32))
    probs = hist / float(SNES_W * SNES_H)
    luma_entropy = -(probs * torch.log2(torch.clamp(probs, min=1e-12))).sum(dim=1)

    # HUD band y < 24
    hud_dlx = dlx[:, :HUD_ROWS, :]
    hud_dly = dly[:, :HUD_ROWS - 1, :]
    hud_seam_v = hud_dlx[:, :, v_seam_idx].mean(dim=(1, 2))
    hud_int_v = hud_dlx[:, :, v_int_mask].mean(dim=(1, 2))
    hud_seam_ratio = hud_seam_v / torch.clamp(hud_int_v, min=1e-6)
    hud_hf_energy = 0.5 * (hud_dlx.mean(dim=(1, 2)) + hud_dly.mean(dim=(1, 2)))
    hud_black_frac = (luma[:, :HUD_ROWS, :] < 0.03).float().mean(dim=(1, 2))
    hud_busy_frac = (tile_std[:, :3, :] > 0.14).float().mean(dim=(1, 2))

    # Consecutive MAE within batch
    if n > 1:
        consec_mae = (rgb[1:] - rgb[:-1]).abs().mean(dim=(1, 2, 3)).cpu().tolist()
    else:
        consec_mae = []

    vals = [
        t.cpu().tolist()
        for t in (
            black_frac, mean_luma, luma_std, seam_ratio, hard_seam_excess,
            black_busy_adj, hf_energy, luma_entropy,
            hud_seam_ratio, hud_hf_energy, hud_black_frac, hud_busy_frac,
        )
    ]

    results: list[FrameScore] = []
    for i, (path, w, h, _) in enumerate(imgs):
        p_mae = round(float(consec_mae[i - 1]), 6) if (i > 0 and prev_same_dir[i]) else None
        m = {
            "black_frac": round(vals[0][i], 4),
            "mean_luma": round(vals[1][i], 4),
            "luma_std": round(vals[2][i], 4),
            "seam_ratio": round(vals[3][i], 4),
            "hard_seam_excess": round(vals[4][i], 4),
            "black_busy_adj": round(vals[5][i], 4),
            "hf_energy": round(vals[6][i], 4),
            "luma_entropy": round(vals[7][i], 4),
            "hud_seam_ratio": round(vals[8][i], 4),
            "hud_hf_energy": round(vals[9][i], 4),
            "hud_black_frac": round(vals[10][i], 4),
            "hud_busy_frac": round(vals[11][i], 4),
            "prev_mae": p_mae,
        }
        flags, gscore = _classify_metrics(**m)
        results.append(FrameScore(path=str(path), width=w, height=h, backend=device, flags=flags, glitch_score=gscore, **m))
    return results


def _score_batch_numpy(
    imgs: list[tuple[Path, int, int, bytes]],
    prev_same_dir: list[bool],
) -> list[FrameScore]:
    assert np is not None
    n = len(imgs)
    raw_joined = b"".join(x[3] for x in imgs)
    rgb = np.frombuffer(raw_joined, dtype=np.uint8).reshape(n, SNES_H, SNES_W, 3).astype(np.float32) / 255.0
    luma = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    black_frac = (luma < 0.03).mean(axis=(1, 2))
    mean_luma = luma.mean(axis=(1, 2))
    luma_std = luma.std(axis=(1, 2))

    dlx = np.abs(luma[:, :, 1:] - luma[:, :, :-1])
    dly = np.abs(luma[:, 1:, :] - luma[:, :-1, :])

    v_seam_idx = np.arange(7, SNES_W - 1, 8)
    v_int_mask = np.ones(SNES_W - 1, dtype=bool)
    v_int_mask[v_seam_idx] = False
    h_seam_idx = np.arange(7, SNES_H - 1, 8)
    h_int_mask = np.ones(SNES_H - 1, dtype=bool)
    h_int_mask[h_seam_idx] = False

    v_seam = dlx[:, :, v_seam_idx].mean(axis=(1, 2))
    v_int = dlx[:, :, v_int_mask].mean(axis=(1, 2))
    h_seam = dly[:, h_seam_idx, :].mean(axis=(1, 2))
    h_int = dly[:, h_int_mask, :].mean(axis=(1, 2))
    seam_ratio = (v_seam + h_seam) / np.maximum(v_int + h_int, 1e-6)

    hard_v_seam = (dlx[:, :, v_seam_idx] > 0.25).sum(axis=(1, 2))
    hard_h_seam = (dly[:, h_seam_idx, :] > 0.25).sum(axis=(1, 2))
    hard_v_int = (dlx[:, :, v_int_mask] > 0.25).sum(axis=(1, 2))
    hard_h_int = (dly[:, h_int_mask, :] > 0.25).sum(axis=(1, 2))
    seam_denom = float(SNES_H * len(v_seam_idx) + len(h_seam_idx) * SNES_W)
    int_denom = float(SNES_H * int(v_int_mask.sum()) + int(h_int_mask.sum()) * SNES_W)
    hard_seam_excess = (hard_v_seam + hard_h_seam) / seam_denom - (hard_v_int + hard_h_int) / int_denom

    hf_energy = 0.5 * (dlx.mean(axis=(1, 2)) + dly.mean(axis=(1, 2)))

    tiles = luma.reshape(n, 28, 8, 32, 8).transpose(0, 1, 3, 2, 4)
    tile_mean = tiles.mean(axis=(3, 4))
    tile_std = tiles.std(axis=(3, 4))

    pf_blk = tile_mean[:, 4:26, :] < 0.02
    pf_busy = tile_std[:, 4:26, :] > 0.16
    adj_h = (pf_blk[:, :, :-1] & pf_busy[:, :, 1:]) | (pf_busy[:, :, :-1] & pf_blk[:, :, 1:])
    adj_v = (pf_blk[:, :-1, :] & pf_busy[:, 1:, :]) | (pf_busy[:, :-1, :] & pf_blk[:, 1:, :])
    tot_adj = float(adj_h.shape[1] * adj_h.shape[2] + adj_v.shape[1] * adj_v.shape[2])
    black_busy_adj = (adj_h.sum(axis=(1, 2)) + adj_v.sum(axis=(1, 2))) / tot_adj

    hud_dlx = dlx[:, :HUD_ROWS, :]
    hud_dly = dly[:, :HUD_ROWS - 1, :]
    hud_seam_ratio = hud_dlx[:, :, v_seam_idx].mean(axis=(1, 2)) / np.maximum(hud_dlx[:, :, v_int_mask].mean(axis=(1, 2)), 1e-6)
    hud_hf_energy = 0.5 * (hud_dlx.mean(axis=(1, 2)) + hud_dly.mean(axis=(1, 2)))
    hud_black_frac = (luma[:, :HUD_ROWS, :] < 0.03).mean(axis=(1, 2))
    hud_busy_frac = (tile_std[:, :3, :] > 0.14).mean(axis=(1, 2))

    consec_mae = np.abs(rgb[1:] - rgb[:-1]).mean(axis=(1, 2, 3)) if n > 1 else np.array([])

    results: list[FrameScore] = []
    for i, (path, w, h, _) in enumerate(imgs):
        hist, _ = np.histogram(luma[i], bins=32, range=(0.0, 1.0))
        probs = hist / float(SNES_W * SNES_H)
        nz = probs[probs > 0]
        ent = float(-(nz * np.log2(nz)).sum())
        p_mae = round(float(consec_mae[i - 1]), 6) if (i > 0 and prev_same_dir[i]) else None
        m = {
            "black_frac": round(float(black_frac[i]), 4),
            "mean_luma": round(float(mean_luma[i]), 4),
            "luma_std": round(float(luma_std[i]), 4),
            "seam_ratio": round(float(seam_ratio[i]), 4),
            "hard_seam_excess": round(float(hard_seam_excess[i]), 4),
            "black_busy_adj": round(float(black_busy_adj[i]), 4),
            "hf_energy": round(float(hf_energy[i]), 4),
            "luma_entropy": round(ent, 4),
            "hud_seam_ratio": round(float(hud_seam_ratio[i]), 4),
            "hud_hf_energy": round(float(hud_hf_energy[i]), 4),
            "hud_black_frac": round(float(hud_black_frac[i]), 4),
            "hud_busy_frac": round(float(hud_busy_frac[i]), 4),
            "prev_mae": p_mae,
        }
        flags, gscore = _classify_metrics(**m)
        results.append(FrameScore(path=str(path), width=w, height=h, backend="numpy", flags=flags, glitch_score=gscore, **m))
    return results


def _score_batch_pillow(
    imgs: list[tuple[Path, int, int, bytes]],
    prev_same_dir: list[bool],
) -> list[FrameScore]:
    results: list[FrameScore] = []
    prev_raw: bytes | None = None
    total_px = SNES_W * SNES_H
    v_seam_cnt = SNES_H * 31
    v_int_cnt = SNES_H * 224
    h_seam_cnt = 27 * SNES_W
    h_int_cnt = 196 * SNES_W
    seam_denom = float(v_seam_cnt + h_seam_cnt)
    int_denom = float(v_int_cnt + h_int_cnt)

    for i, (path, w, h, raw) in enumerate(imgs):
        luma = [0.0] * total_px
        hist = [0] * 32
        s_luma = 0.0
        s2_luma = 0.0
        blk = 0
        for idx in range(total_px):
            off = idx * 3
            v = (0.299 * raw[off] + 0.587 * raw[off + 1] + 0.114 * raw[off + 2]) / 255.0
            luma[idx] = v
            s_luma += v
            s2_luma += v * v
            if v < 0.03:
                blk += 1
            b = int(v * 31.999)
            hist[31 if b > 31 else b] += 1
        mean_l = s_luma / total_px
        std_l = math.sqrt(max(0.0, s2_luma / total_px - mean_l * mean_l))
        blk_frac = blk / total_px

        ent = 0.0
        for c in hist:
            if c:
                pr = c / total_px
                ent -= pr * math.log2(pr)

        v_seam = v_int = h_seam = h_int = 0.0
        hard_seam = hard_int = 0
        hud_seam_v = hud_int_v = hud_dlx_sum = hud_dly_sum = 0.0
        for y in range(SNES_H):
            row = y * SNES_W
            in_hud = y < HUD_ROWS
            for x in range(SNES_W - 1):
                d = abs(luma[row + x + 1] - luma[row + x])
                is_s = (x & 7) == 7
                if is_s:
                    v_seam += d
                    if d > 0.25:
                        hard_seam += 1
                    if in_hud:
                        hud_seam_v += d
                else:
                    v_int += d
                    if d > 0.25:
                        hard_int += 1
                    if in_hud:
                        hud_int_v += d
                if in_hud:
                    hud_dlx_sum += d
        for y in range(SNES_H - 1):
            r0 = y * SNES_W
            r1 = r0 + SNES_W
            is_s = (y & 7) == 7
            in_hud = y < HUD_ROWS - 1
            for x in range(SNES_W):
                d = abs(luma[r1 + x] - luma[r0 + x])
                if is_s:
                    h_seam += d
                    if d > 0.25:
                        hard_seam += 1
                else:
                    h_int += d
                    if d > 0.25:
                        hard_int += 1
                if in_hud:
                    hud_dly_sum += d

        seam_ratio = (v_seam / v_seam_cnt + h_seam / h_seam_cnt) / max(v_int / v_int_cnt + h_int / h_int_cnt, 1e-6)
        hard_seam_excess = hard_seam / seam_denom - hard_int / int_denom
        hf_energy = 0.5 * ((v_seam + v_int) / (SNES_H * (SNES_W - 1)) + (h_seam + h_int) / ((SNES_H - 1) * SNES_W))
        hud_seam_ratio = (hud_seam_v / (HUD_ROWS * 31)) / max(hud_int_v / (HUD_ROWS * 224), 1e-6)
        hud_hf_energy = 0.5 * (hud_dlx_sum / (HUD_ROWS * (SNES_W - 1)) + hud_dly_sum / ((HUD_ROWS - 1) * SNES_W))
        hud_blk = sum(1 for v in luma[:HUD_ROWS * SNES_W] if v < 0.03) / (HUD_ROWS * SNES_W)

        t_mean = [[0.0] * 32 for _ in range(28)]
        t_std = [[0.0] * 32 for _ in range(28)]
        for ty in range(28):
            for tx in range(32):
                s = s2 = 0.0
                for dy in range(8):
                    base = (ty * 8 + dy) * SNES_W + tx * 8
                    for dx in range(8):
                        v = luma[base + dx]
                        s += v
                        s2 += v * v
                m = s / 64.0
                t_mean[ty][tx] = m
                t_std[ty][tx] = math.sqrt(max(0.0, s2 / 64.0 - m * m))

        hud_busy = sum(1 for ty in range(3) for tx in range(32) if t_std[ty][tx] > 0.14) / 96.0
        bba = 0
        tot_adj = 0
        for ty in range(4, 26):
            for tx in range(32):
                if tx + 1 < 32:
                    tot_adj += 1
                    a_b, b_b = t_mean[ty][tx] < 0.02, t_mean[ty][tx + 1] < 0.02
                    a_h, b_h = t_std[ty][tx] > 0.16, t_std[ty][tx + 1] > 0.16
                    if (a_b and b_h) or (b_b and a_h):
                        bba += 1
                if ty + 1 < 26:
                    tot_adj += 1
                    a_b, b_b = t_mean[ty][tx] < 0.02, t_mean[ty + 1][tx] < 0.02
                    a_h, b_h = t_std[ty][tx] > 0.16, t_std[ty + 1][tx] > 0.16
                    if (a_b and b_h) or (b_b and a_h):
                        bba += 1
        black_busy_adj = bba / max(tot_adj, 1)

        p_mae = None
        if i > 0 and prev_same_dir[i] and prev_raw is not None:
            diff = sum(abs(a - b) for a, b in zip(raw, prev_raw))
            p_mae = round(diff / (len(raw) * 255.0), 6)
        prev_raw = raw

        m = {
            "black_frac": round(blk_frac, 4),
            "mean_luma": round(mean_l, 4),
            "luma_std": round(std_l, 4),
            "seam_ratio": round(seam_ratio, 4),
            "hard_seam_excess": round(hard_seam_excess, 4),
            "black_busy_adj": round(black_busy_adj, 4),
            "hf_energy": round(hf_energy, 4),
            "luma_entropy": round(ent, 4),
            "hud_seam_ratio": round(hud_seam_ratio, 4),
            "hud_hf_energy": round(hud_hf_energy, 4),
            "hud_black_frac": round(hud_blk, 4),
            "hud_busy_frac": round(hud_busy, 4),
            "prev_mae": p_mae,
        }
        flags, gscore = _classify_metrics(**m)
        results.append(FrameScore(path=str(path), width=w, height=h, backend="pillow", flags=flags, glitch_score=gscore, **m))
    return results


def triage_paths(
    paths: Sequence[Path],
    *,
    device: str = "auto",
    batch_size: int = 64,
) -> dict:
    backend = select_backend(device)
    t0 = time.perf_counter()
    # Load RGB buffers (preserving order for consecutive stuck_duplicate detection)
    loaded: list[tuple[Path, int, int, bytes]] = []
    for p in paths:
        im, w, h = _load_rgb_256x224(p)
        loaded.append((p, w, h, im.tobytes()))
    t_load = time.perf_counter() - t0

    t_comp0 = time.perf_counter()
    scores: list[FrameScore] = []
    if loaded:
        # Process in batches, carrying the last frame of previous batch so directory boundaries work cleanly.
        idx = 0
        while idx < len(loaded):
            end = min(idx + max(1, batch_size), len(loaded))
            if idx > 0 and loaded[idx][0].parent == loaded[idx - 1][0].parent:
                chunk = loaded[idx - 1 : end]
                drop_first = True
            else:
                chunk = loaded[idx:end]
                drop_first = False
            same_dir = [False] + [chunk[k][0].parent == chunk[k - 1][0].parent for k in range(1, len(chunk))]
            if backend == "cuda":
                batch_scores = _score_batch_torch(chunk, "cuda", same_dir)
            elif backend == "numpy":
                batch_scores = _score_batch_numpy(chunk, same_dir)
            else:
                batch_scores = _score_batch_pillow(chunk, same_dir)
            if drop_first:
                batch_scores = batch_scores[1:]
            scores.extend(batch_scores)
            idx = end
        if backend == "cuda" and torch is not None:
            torch.cuda.synchronize()
    t_comp = time.perf_counter() - t_comp0
    t_total = time.perf_counter() - t0

    flag_counts: dict[str, int] = {}
    for s in scores:
        for fl in s.flags:
            flag_counts[fl] = flag_counts.get(fl, 0) + 1

    gpu_name = None
    if backend == "cuda" and torch is not None and torch.cuda.is_available():
        gpu_name = torch.cuda.get_device_name(0)

    return {
        "backend": backend,
        "gpu_name": gpu_name,
        "frame_count": len(scores),
        "flagged_count": sum(1 for s in scores if s.flagged),
        "flag_counts": flag_counts,
        "load_seconds": round(t_load, 4),
        "compute_seconds": round(t_comp, 4),
        "total_seconds": round(t_total, 4),
        "compute_fps": round(len(scores) / max(t_comp, 1e-6), 1),
        "end_to_end_fps": round(len(scores) / max(t_total, 1e-6), 1),
        "frames": [asdict(s) for s in scores],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", nargs="+", help="PNG files or directories to scan recursively")
    ap.add_argument("--device", default="auto", choices=("auto", "cuda", "cpu", "numpy", "pillow"))
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--json-out", type=Path, help="Write full JSON report to this path")
    ap.add_argument("--only-flagged", action="store_true", help="Print only flagged frames")
    ap.add_argument("--include-contact-sheets", action="store_true")
    args = ap.parse_args(argv)

    pngs = collect_pngs(args.inputs, skip_contact_sheets=not args.include_contact_sheets)
    if not pngs:
        print("gpu_frame_triage: no PNG files found", file=sys.stderr)
        return 2
    report = triage_paths(pngs, device=args.device, batch_size=args.batch_size)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n")

    print(
        f"backend={report['backend']}"
        + (f" ({report['gpu_name']})" if report["gpu_name"] else "")
        + f" frames={report['frame_count']} flagged={report['flagged_count']}"
        + f" compute={report['compute_seconds']}s ({report['compute_fps']} fps)"
        + f" total={report['total_seconds']}s ({report['end_to_end_fps']} fps)"
        + f" counts={report['flag_counts']}"
    )
    for fr in report["frames"]:
        if args.only_flagged and not fr["flags"]:
            continue
        if fr["flags"] or not args.only_flagged:
            tag = ",".join(fr["flags"]) if fr["flags"] else "clean"
            print(
                f"  [{tag:28s}] score={fr['glitch_score']:.2f} "
                f"blk={fr['black_frac']:.2f} sr={fr['seam_ratio']:.2f} "
                f"hex={fr['hard_seam_excess']:+.3f} bba={fr['black_busy_adj']:.3f} "
                f"hudsr={fr['hud_seam_ratio']:.2f} {fr['path']}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
