"""Audio snapshots: a small, readable fingerprint of a render, and a comparison that says how far a new render
drifted from it and where.

A snapshot is JSON meant to be committed next to your tests: overall loudness and peaks, a hash of the samples,
and one line per second of audio with its loudness, left/right balance and the level in six frequency bands.
It stays a few kilobytes for a whole song, so a change shows up as a readable diff in a pull request, and no
audio files need to be committed.

    fp = fingerprint(samples, sample_rate)
    result = compare(old_fp, fp, tolerance_db=0.5)
    result["ok"], result["summary"]   # False, "0:32-0:45 low (60-250 Hz) +3.1 dB"
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from . import audio

SCHEMA = "reaper-sandbox/audio-snapshot/v1"
BANDS = [("sub", 0, 60), ("low", 60, 250), ("low-mid", 250, 1000), ("mid", 1000, 4000), ("high", 4000, 10000),
         ("air", 10000, None)]
COLUMNS = ["loudness", "balance"] + [b[0] for b in BANDS]
FLOOR_DB = -100.0  # levels below this are stored as the floor, so silence is stable


def _label(column: str) -> str:
    for name, lo, hi in BANDS:
        if name == column:
            return f"{name} ({lo}-{hi} Hz)" if hi else f"{name} (above {lo // 1000} kHz)"
    return {"loudness": "loudness", "balance": "left/right balance"}[column]


def _db(ms: np.ndarray) -> np.ndarray:
    return np.maximum(10 * np.log10(np.maximum(ms, 1e-30)), FLOOR_DB)


def fingerprint(x: np.ndarray, sr: int, window_s: float = 1.0) -> dict:
    """Fingerprint samples ([frames] or [frames, channels], -1..1) at sample rate sr. See the module docstring."""
    if x.ndim == 1:
        x = x[:, None]
    n, ch = x.shape
    win = max(1, int(round(window_s * sr)))
    count = max(1, -(-n // win))
    pad = np.zeros((count * win - n, ch))
    xs = np.vstack([x, pad]).reshape(count, win, ch)
    # loudness per window: K-weighted mean square of the whole signal, summed over channels (BS.1770 weights 1.0)
    kx = audio._k_filter(x, sr) if n else x
    k = np.vstack([kx, pad]).reshape(count, win, ch)
    loud = np.round(-0.691 + _db((k ** 2).mean(axis=1).sum(axis=1)), 1)
    loud = np.maximum(loud, FLOOR_DB)
    if ch >= 2:
        e = (xs[:, :, :2] ** 2).mean(axis=1)
        balance = np.clip(np.round(_db(e[:, 0]) - _db(e[:, 1]), 1), -60, 60)
    else:
        balance = np.zeros(count)
    mono = xs.mean(axis=2)
    spec = np.abs(np.fft.rfft(mono, axis=1)) ** 2 * 2 / (win * win)
    freqs = np.fft.rfftfreq(win, 1 / sr)
    bands = []
    for _, lo, hi in BANDS:
        sel = (freqs >= lo) & (freqs < (hi or sr))
        bands.append(np.round(_db(spec[:, sel].sum(axis=1)), 1))
    rows = np.column_stack([loud, balance, *bands])
    q = np.clip(np.round(x * 8388607), -8388608, 8388607).astype("<i4")  # hash at 24-bit, as WAV renders are
    return {
        "schema": SCHEMA,
        "sample_rate": sr,
        "channels": ch,
        "duration_s": round(n / sr, 4),
        "samples_sha256": hashlib.sha256(q.tobytes()).hexdigest(),
        "integrated_lufs": round(audio.gated_loudness(kx, sr), 2),
        "true_peak_dbtp": round(audio._db(audio.true_peak(x)), 2),
        "peak_dbfs": round(audio._db(float(np.max(np.abs(x))) if n else 0.0), 2),
        "clipped_samples": int(np.sum(np.abs(x) >= 0.9999)),
        "window_s": window_s,
        "columns": COLUMNS,
        "windows": [[float(v) for v in r] for r in rows],
    }


def fingerprint_file(path: str | Path, window_s: float = 1.0) -> dict:
    x, sr = audio.read_wav(path)
    return fingerprint(x, sr, window_s)


def dumps(fp: dict) -> str:
    """JSON with one line per window, so a change in the audio is a small, readable diff."""
    head = {k: v for k, v in fp.items() if k not in ("columns", "windows")}
    text = json.dumps(head, indent=2)[:-2] + ',\n  "columns": ' + json.dumps(fp.get("columns", COLUMNS))
    rows = ",\n".join("    " + json.dumps(r) for r in fp.get("windows", []))
    return text + ',\n  "windows": [\n' + rows + "\n  ]\n}\n"


def load(path: str | Path) -> dict:
    fp = json.loads(Path(path).read_text(encoding="utf-8"))
    if fp.get("schema") != SCHEMA:
        raise ValueError(f"{path}: not an audio snapshot (schema {fp.get('schema')!r})")
    return fp


def save(fp: dict, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dumps(fp), encoding="utf-8")
    return p


def _clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def compare(old: dict, new: dict, tolerance_db: float = 0.5, floor_db: float = -60.0,
            length_tolerance_s: float = 0.05) -> dict:
    """How `new` differs from `old`. A window differs when its loudness, balance or a band level moved by more than
    tolerance_db (levels below floor_db in both are ignored as noise). Neighbouring windows that differ are
    reported as one change, with the biggest move in it.

    Returns {"ok", "status" (identical | within_tolerance | changed), "summary", "changes", "max_delta_db",
    "before"/"after" (overall levels), "series" (loudness per window, before and after)}."""
    keys = ("duration_s", "integrated_lufs", "true_peak_dbtp", "peak_dbfs", "clipped_samples")
    res: dict = {"before": {k: old.get(k) for k in keys}, "after": {k: new.get(k) for k in keys},
                 "tolerance_db": tolerance_db, "changes": [],
                 "series": {"window_s": new.get("window_s", 1.0),
                            "before": [r[0] for r in old.get("windows", [])],
                            "after": [r[0] for r in new.get("windows", [])]}}
    problems: list[str] = []
    for k in ("sample_rate", "channels"):
        if old.get(k) != new.get(k):
            problems.append(f"{k.replace('_', ' ')} {old.get(k)} -> {new.get(k)}")
    d_len = (new.get("duration_s") or 0) - (old.get("duration_s") or 0)
    if abs(d_len) > length_tolerance_s:
        problems.append(f"length {old.get('duration_s')} s -> {new.get('duration_s')} s")
    if not problems and old.get("samples_sha256") == new.get("samples_sha256"):
        return {**res, "ok": True, "status": "identical", "summary": "identical", "max_delta_db": 0.0}

    cols = new.get("columns", COLUMNS)
    a = np.array(old.get("windows") or [[FLOOR_DB] * len(cols)], dtype=float)
    b = np.array(new.get("windows") or [[FLOOR_DB] * len(cols)], dtype=float)
    m = min(len(a), len(b))
    a, b = a[:m], b[:m]
    delta = b - a
    quiet = (a < floor_db) & (b < floor_db)
    bal = cols.index("balance") if "balance" in cols else None
    if bal is not None:  # balance only means something where there is sound
        quiet[:, bal] = (a[:, 0] < floor_db) & (b[:, 0] < floor_db)
    delta[quiet] = 0.0
    big = np.abs(delta) > tolerance_db
    max_delta = float(np.max(np.abs(delta))) if delta.size else 0.0
    win = float(new.get("window_s", 1.0))
    rows = np.nonzero(big.any(axis=1))[0]
    groups: list[list[int]] = []
    for r in rows:
        if groups and r == groups[-1][-1] + 1:
            groups[-1].append(int(r))
        else:
            groups.append([int(r)])
    for g in groups:
        part = delta[g[0]:g[-1] + 1]
        i, j = np.unravel_index(int(np.argmax(np.abs(part))), part.shape)
        if np.max(np.abs(part[:, 0])) >= 0.8 * abs(part[i, j]):  # everything moved together: say loudness
            i, j = int(np.argmax(np.abs(part[:, 0]))), 0
        res["changes"].append({"start_s": round(g[0] * win, 3), "end_s": round((g[-1] + 1) * win, 3),
                               "what": cols[j], "delta_db": round(float(part[i, j]), 1),
                               "loudness_delta_db": round(float(part[:, 0][np.argmax(np.abs(part[:, 0]))]), 1)})
    for c in res["changes"][:3]:
        if c["what"] == "balance":
            move = f"{abs(c['delta_db']):.1f} dB toward the {'left' if c['delta_db'] > 0 else 'right'}"
        else:
            move = f"{c['delta_db']:+.1f} dB"
        line = f"{_clock(c['start_s'])}-{_clock(c['end_s'])} {_label(c['what'])} {move}"
        problems.append(line)
    if len(res["changes"]) > 3:
        problems.append(f"and {len(res['changes']) - 3} more")
    ok = not problems
    lufs_a, lufs_b = old.get("integrated_lufs"), new.get("integrated_lufs")
    tail = ""
    if isinstance(lufs_a, (int, float)) and isinstance(lufs_b, (int, float)) and round(lufs_b - lufs_a, 1):
        tail = f" (integrated {lufs_a} -> {lufs_b} LUFS)"
    summary = "; ".join(problems) + tail if problems else f"within {tolerance_db} dB (largest move {max_delta:.1f} dB)"
    return {**res, "ok": ok, "status": "within_tolerance" if ok else "changed", "summary": summary,
            "max_delta_db": round(max_delta, 2)}


SPARKS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[float], lo: float, hi: float, width: int = 60) -> str:
    """A row of block characters for values between lo and hi, squeezed to at most `width` columns."""
    if not values:
        return ""
    v = np.array(values, dtype=float)
    if len(v) > width:
        idx = np.linspace(0, len(v), width + 1).astype(int)
        v = np.array([v[idx[i]:max(idx[i] + 1, idx[i + 1])].max() for i in range(width)])
    span = max(hi - lo, 1e-9)
    return "".join(SPARKS[int(np.clip((x - lo) / span * (len(SPARKS) - 1), 0, len(SPARKS) - 1))] for x in v)
