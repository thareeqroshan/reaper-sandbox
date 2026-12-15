"""Audio for tests and agents: read/write WAV, test signals, analysis (loudness, peaks, clipping, silence, DC),
null tests, and waveform/spectrogram pictures. numpy only; pictures use ffmpeg when it is installed.
"""

from __future__ import annotations

import math
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np


# ---------- WAV I/O (PCM 16/24/32-bit and float 32/64; the stdlib wave module reads no float or 24-bit) ----------

def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Returns (samples as float64 shaped [frames, channels] in -1..1, sample rate)."""
    data = Path(path).read_bytes()
    if data[:4] not in (b"RIFF", b"RF64") or data[8:12] != b"WAVE":
        raise ValueError(f"{path}: not a WAV file")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            tag, ch, sr, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if tag == 0xFFFE and len(body) >= 26:  # WAVE_FORMAT_EXTENSIBLE: the real tag is in the subformat GUID
                tag = struct.unpack("<H", body[24:26])[0]
            fmt = (tag, ch, sr, bits)
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError(f"{path}: missing fmt or data chunk")
    tag, ch, sr, bits = fmt
    width = bits // 8
    raw = raw[: len(raw) - len(raw) % (width * ch)]
    if tag == 3:
        x = np.frombuffer(raw, dtype="<f4" if bits == 32 else "<f8").astype(np.float64)
    elif tag == 1 and bits == 24:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = np.where(v >= 1 << 23, v - (1 << 24), v) / float(1 << 23)
    elif tag == 1 and bits in (8, 16, 32):
        if bits == 8:
            x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128) / 128.0
        else:
            x = np.frombuffer(raw, dtype=f"<i{width}").astype(np.float64) / float(1 << (bits - 1))
    else:
        raise ValueError(f"{path}: unsupported WAV format {tag}/{bits}-bit")
    return x.reshape(-1, ch), sr


def write_wav(path: str | Path, x: np.ndarray, sr: int, bits: int = 24) -> Path:
    """Write float samples ([frames] or [frames, channels]) as PCM 16/24-bit or float 32-bit (bits=32)."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    ch = x.shape[1]
    if bits == 32:
        raw, tag = x.astype("<f4").tobytes(), 3
    else:
        q = np.clip(np.round(x * ((1 << (bits - 1)) - 1)), -(1 << (bits - 1)), (1 << (bits - 1)) - 1).astype(np.int32)
        if bits == 16:
            raw = q.astype("<i2").tobytes()
        else:
            u = (q & 0xFFFFFF).astype(np.uint32)
            raw = np.stack([u & 0xFF, (u >> 8) & 0xFF, (u >> 16) & 0xFF], axis=-1).astype(np.uint8).tobytes()
        tag = 1
    width = bits // 8
    fmt = struct.pack("<HHIIHH", tag, ch, sr, sr * ch * width, ch * width, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(raw)) + raw
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return p


# ---------- test signals ----------

def signal(kind: str, seconds: float = 2.0, sr: int = 48000, level_db: float = -6.0, freq: float = 1000.0,
           channels: int = 1, seed: int = 0) -> np.ndarray:
    """sine | sweep (20 Hz to 20 kHz, log) | impulse | noise (white) | pink | silence."""
    n = int(round(seconds * sr))
    t = np.arange(n) / sr
    amp = 10 ** (level_db / 20)
    if kind == "sine":
        x = np.sin(2 * np.pi * freq * t)
    elif kind == "sweep":
        f0, f1 = 20.0, min(20000.0, sr / 2 * 0.95)
        k = math.log(f1 / f0)
        x = np.sin(2 * np.pi * f0 * seconds / k * (np.exp(t / seconds * k) - 1))
    elif kind == "impulse":
        x = np.zeros(n)
        x[0] = 1.0
    elif kind in ("noise", "pink"):
        x = np.random.default_rng(seed).standard_normal(n)
        if kind == "pink":
            spec = np.fft.rfft(x)
            f = np.fft.rfftfreq(n, 1 / sr)
            spec[1:] /= np.sqrt(f[1:])
            spec[0] = 0
            x = np.fft.irfft(spec, n)
        x /= np.max(np.abs(x)) or 1.0
    elif kind == "silence":
        x = np.zeros(n)
    else:
        raise ValueError(f"unknown signal: {kind}")
    x = x * amp
    return np.repeat(x[:, None], channels, axis=1)


# ---------- analysis ----------

def _biquad(x: np.ndarray, b, a) -> np.ndarray:
    """Direct form I biquad over [frames, channels] (loop over samples, vectorised over channels)."""
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = np.zeros(x.shape[1])
    b0, b1, b2 = b
    _, a1, a2 = a
    for i in range(x.shape[0]):
        xi = x[i]
        yi = b0 * xi + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        y[i] = yi
        x2, x1, y2, y1 = x1, xi, y1, yi
    return y


def _k_weighting(sr: int):
    """BS.1770 K-weighting (shelf + high-pass) coefficients for any sample rate."""
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = math.tan(math.pi * f0 / sr)
    vh = 10 ** (g / 20)
    vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = ((vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0), \
        (1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0)
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / sr)
    a0 = 1 + k / q + k * k
    hp = (1.0, -2.0, 1.0), (1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0)
    return shelf, hp


def _fft_filter(x: np.ndarray, *sections) -> np.ndarray:
    """Biquads (b, a) applied in the frequency domain: the same result as _biquad after the first few
    milliseconds, and fast in plain numpy."""
    n = x.shape[0]
    size = 1 << max(1, (n + 4096 - 1).bit_length())  # zero-pad so the filter's ring-out falls in the padding
    z = np.exp(-1j * np.pi * np.arange(size // 2 + 1) / (size // 2))
    h = np.ones_like(z)
    for b, a in sections:
        h *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return np.fft.irfft(np.fft.rfft(x, size, axis=0) * h[:, None], size, axis=0)[:n]


def _k_filter(x: np.ndarray, sr: int) -> np.ndarray:
    shelf, hp = _k_weighting(sr)
    try:  # scipy is optional and exact
        from scipy.signal import lfilter
        return lfilter(*hp, lfilter(*shelf, x, axis=0), axis=0)
    except ImportError:
        return _fft_filter(x, shelf, hp)


def loudness_lufs(x: np.ndarray, sr: int) -> float:
    """Integrated loudness (BS.1770-4: 400 ms blocks, 75 % overlap, -70 LUFS absolute and -10 LU relative gates)."""
    return gated_loudness(_k_filter(x, sr), sr)


def gated_loudness(y: np.ndarray, sr: int) -> float:
    """Integrated loudness of an already K-weighted signal (see loudness_lufs)."""
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    if y.shape[0] < blk:
        return float("-inf")
    weights = np.array([1.0, 1.0, 1.0, 1.41, 1.41][: y.shape[1]] + [1.0] * max(0, y.shape[1] - 5))
    sq = y ** 2
    csum = np.vstack([np.zeros((1, y.shape[1])), np.cumsum(sq, axis=0)])
    starts = np.arange(0, y.shape[0] - blk + 1, hop)
    z = (csum[starts + blk] - csum[starts]) / blk
    lk = -0.691 + 10 * np.log10(np.maximum((z * weights).sum(axis=1), 1e-20))
    gated = z[lk > -70]
    if not len(gated):
        return float("-inf")
    rel = -0.691 + 10 * np.log10((gated.mean(axis=0) * weights).sum()) - 10
    gated = z[(lk > -70) & (lk > rel)]
    if not len(gated):
        return float("-inf")
    return float(-0.691 + 10 * np.log10((gated.mean(axis=0) * weights).sum()))


def _db(v: float) -> float:
    return float(20 * math.log10(v)) if v > 0 else float("-inf")


def true_peak(x: np.ndarray, oversample: int = 4) -> float:
    """Inter-sample peak estimate by FFT oversampling (linear)."""
    if x.ndim == 1:
        x = x[:, None]
    n = x.shape[0]
    if n == 0:
        return 0.0
    block, pad = 1 << 16, 256  # in overlapping blocks, so a long mix needs little memory
    peak = 0.0
    for start in range(0, n, block):
        lo, hi = max(0, start - pad), min(n, start + block + pad)
        seg = x[lo:hi]
        up = np.fft.irfft(np.fft.rfft(seg, axis=0), seg.shape[0] * oversample, axis=0) * oversample
        keep = up[(start - lo) * oversample:(min(n, start + block) - lo) * oversample]
        peak = max(peak, float(np.max(np.abs(keep))))
    return peak


def analyze(x: np.ndarray, sr: int, silence_db: float = -60.0) -> dict:
    """Machine-readable summary of a signal: duration, loudness, peaks, RMS, clipping, silence (and the longest
    silence between the first and last sound), DC offset, and the frequency with the most energy."""
    if x.ndim == 1:
        x = x[:, None]
    n, ch = x.shape
    peak = float(np.max(np.abs(x))) if n else 0.0
    rms = float(np.sqrt(np.mean(x ** 2))) if n else 0.0
    clipped = int(np.sum(np.abs(x) >= 0.9999))
    frame = max(1, int(0.01 * sr))
    env = np.sqrt(np.mean(x[: n - n % frame].reshape(-1, frame, ch) ** 2, axis=(1, 2))) if n >= frame else np.array([rms])
    loud = np.nonzero(env > 10 ** (silence_db / 20))[0]
    mono = x.mean(axis=1)
    dominant = None
    if n >= 64 and rms > 0:
        spec = np.abs(np.fft.rfft(mono * np.hanning(n)))
        dominant = float(np.fft.rfftfreq(n, 1 / sr)[int(np.argmax(spec[1:]) + 1)])
    return {
        "sample_rate": sr,
        "channels": ch,
        "duration_s": round(n / sr, 4),
        "integrated_lufs": round(loudness_lufs(x, sr), 2),
        "peak_dbfs": round(_db(peak), 2),
        "true_peak_dbtp": round(_db(true_peak(x)), 2),
        "rms_dbfs": round(_db(rms), 2),
        "crest_db": round(_db(peak) - _db(rms), 2) if rms > 0 else None,
        "clipped_samples": clipped,
        "dc_offset": [round(float(v), 6) for v in x.mean(axis=0)],
        "silent": bool(len(loud) == 0),
        "sound_start_s": round(float(loud[0] * frame / sr), 3) if len(loud) else None,
        "sound_end_s": round(float((loud[-1] + 1) * frame / sr), 3) if len(loud) else None,
        "dominant_hz": round(dominant, 1) if dominant else None,
        "longest_silence_s": round(_longest_gap(env > 10 ** (silence_db / 20)) * frame / sr, 3),
    }


def _longest_gap(loud: np.ndarray) -> int:
    """The longest run of quiet frames between the first and the last loud one."""
    idx = np.nonzero(loud)[0]
    return int(np.max(np.diff(idx)) - 1) if len(idx) > 1 else 0


def analyze_file(path: str | Path) -> dict:
    x, sr = read_wav(path)
    return {"file": str(path), **analyze(x, sr)}


def null_test(a: np.ndarray, b: np.ndarray, threshold_db: float = -90.0) -> dict:
    """Subtract b from a (trimmed to the shorter one). Passes when the residual peak is below threshold_db."""
    a = a if a.ndim == 2 else a[:, None]
    b = b if b.ndim == 2 else b[:, None]
    n = min(a.shape[0], b.shape[0])
    ch = min(a.shape[1], b.shape[1])
    d = a[:n, :ch] - b[:n, :ch]
    peak = _db(float(np.max(np.abs(d)))) if n else float("-inf")
    rms = _db(float(np.sqrt(np.mean(d ** 2)))) if n else float("-inf")
    return {"residual_peak_dbfs": round(peak, 2), "residual_rms_dbfs": round(rms, 2), "threshold_db": threshold_db,
            "length_mismatch_frames": int(abs(a.shape[0] - b.shape[0])), "passed": bool(peak <= threshold_db)}


# ---------- pictures ----------

def picture(wav: str | Path, dest: str | Path, kind: str = "spectrogram", size: str = "1200x400") -> str:
    """Waveform or spectrogram PNG through ffmpeg. Returns "ok" or why it was skipped."""
    if shutil.which("ffmpeg") is None:
        return "skipped: needs ffmpeg"
    if kind == "waveform":
        filt = f"showwavespic=s={size}:split_channels=1:colors=0x6fc28b"
    else:
        filt = f"showspectrumpic=s={size}:legend=1:scale=log:fscale=log"
    res = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-lavfi", filt, "-frames:v", "1", str(dest)],
                         capture_output=True, text=True, timeout=120)
    return "ok" if res.returncode == 0 else f"ffmpeg failed: {res.stderr.strip()[-200:]}"
