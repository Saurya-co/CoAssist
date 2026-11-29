"""Digital signal processing via scipy.

FFT/spectrum, FIR/IIR filter design and sampling analysis. scipy is already a
runtime dependency of this environment; the import is still guarded so the tool
degrades cleanly on machines without it.
"""

from __future__ import annotations

try:  # scipy is optional here
    import numpy as np
    from scipy import signal as _signal
except ImportError:  # pragma: no cover - tested with a stub
    np = None
    _signal = None


def _require() -> None:
    if np is None or _signal is None:
        raise RuntimeError(
            "scipy/numpy is not installed — `pip install scipy numpy` to use signals_tool"
        )


def fft(samples: list[float], fs: float = 1.0) -> dict:
    """One-sided spectrum of a real signal."""
    _require()
    x = np.asarray(samples, dtype=float)
    n = len(x)
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    mag = np.abs(spectrum) * 2 / n
    mag[0] /= 2  # DC not doubled
    if n % 2 == 0:
        mag[-1] /= 2  # Nyquist not doubled
    return {
        "sample_rate": float(fs),
        "n_samples": int(n),
        "frequencies": [float(f) for f in freqs],
        "magnitude": [float(m) for m in mag],
    }


def design_fir(numtaps: int, cutoff: float, fs: float, window: str = "hann") -> dict:
    """Design a low-pass FIR filter (firwin). cutoff in Hz."""
    _require()
    taps = _signal.firwin(numtaps, cutoff, fs=fs, window=window)
    return {
        "type": "fir",
        "numtaps": int(numtaps),
        "cutoff_hz": float(cutoff),
        "fs": float(fs),
        "window": window,
        "coefficients": [float(c) for c in taps],
    }


def design_iir(
    ftype: str, order: int, wn: float, fs: float, btype: str = "lowpass"
) -> dict:
    """Design an IIR filter (butter/cheby1/cheby2/ellip). wn in Hz."""
    _require()
    ftype = ftype.lower()
    if ftype == "butter":
        b, a = _signal.butter(order, wn, btype=btype, fs=fs, output="ba")
    elif ftype == "cheby1":
        b, a = _signal.cheby1(order, 5, wn, btype=btype, fs=fs, output="ba")
    elif ftype == "cheby2":
        b, a = _signal.cheby2(order, 40, wn, btype=btype, fs=fs, output="ba")
    elif ftype == "ellip":
        b, a = _signal.ellip(order, 1, 40, wn, btype=btype, fs=fs, output="ba")
    else:
        raise ValueError(f"unknown iir type {ftype!r}")
    return {
        "type": "iir",
        "filter": ftype,
        "order": int(order),
        "cutoff_hz": float(wn),
        "fs": float(fs),
        "b": [float(c) for c in b],
        "a": [float(c) for c in a],
    }


def apply_filter(samples: list[float], b: list[float], a: list[float] | None = None) -> dict:
    """Apply a FIR (a=[1]) or IIR filter to a signal."""
    _require()
    x = np.asarray(samples, dtype=float)
    if a is None:
        a = [1.0]
    y = _signal.lfilter(b, a, x)
    return {
        "input": [float(v) for v in samples],
        "output": [float(v) for v in y],
        "b": [float(c) for c in b],
        "a": [float(c) for c in a],
    }


def nyquist_check(signal_max_freq: float, fs: float) -> dict:
    """Check the Nyquist-Shannon sampling criterion for a signal."""
    _require()
    nyquist = fs / 2.0
    ok = signal_max_freq <= nyquist
    return {
        "signal_max_freq_hz": float(signal_max_freq),
        "sampling_rate_hz": float(fs),
        "nyquist_freq_hz": float(nyquist),
        "satisfied": bool(ok),
        "oversampling_ratio": float(fs / (2 * signal_max_freq)) if signal_max_freq else None,
        "note": (
            "sampling is sufficient"
            if ok
            else "undersampled — aliasing will occur; raise fs or lower signal bandwidth"
        ),
    }
