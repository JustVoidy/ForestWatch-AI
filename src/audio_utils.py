"""Audio loading, window slicing, and Log-Mel Spectrogram utilities."""

from __future__ import annotations

import io
from pathlib import Path
from typing import BinaryIO

import cv2
import librosa
import numpy as np
import soundfile as sf
import torch

from src.config import (
    CLIP_SAMPLES,
    CLIP_SECONDS,
    HOP_LENGTH,
    IMG_SIZE,
    N_FFT,
    N_MELS,
    SAMPLE_RATE,
)


def load_audio(source: str | Path | BinaryIO, sr: int = SAMPLE_RATE) -> tuple[np.ndarray, int]:
    """Load mono audio from a file path or binary stream, resampled to `sr`."""
    if isinstance(source, (str, Path)):
        y, orig_sr = librosa.load(str(source), sr=sr, mono=True)
        return y.astype(np.float32), orig_sr

    raw_bytes = source.read()
    if hasattr(source, "seek"):
        source.seek(0)
    buffer = io.BytesIO(raw_bytes)
    try:
        y, orig_sr = sf.read(buffer, dtype="float32", always_2d=False)
        if y.ndim > 1:
            y = np.mean(y, axis=1)
        if orig_sr != sr:
            y = librosa.resample(y, orig_sr=orig_sr, target_sr=sr)
        return y.astype(np.float32), sr
    except Exception:
        buffer.seek(0)
        y, orig_sr = librosa.load(buffer, sr=sr, mono=True)
        return y.astype(np.float32), orig_sr


def pad_or_trim(y: np.ndarray, target_length: int = CLIP_SAMPLES) -> np.ndarray:
    """Zero-pad or truncate a 1D waveform to an exact sample length."""
    if len(y) == target_length:
        return y
    if len(y) > target_length:
        return y[:target_length]
    pad_width = target_length - len(y)
    return np.pad(y, (0, pad_width), mode="constant")


def slice_audio_windows(
    y: np.ndarray,
    sr: int = SAMPLE_RATE,
    window_sec: float = CLIP_SECONDS,
) -> list[dict]:
    """Split audio into consecutive fixed-length windows with start/end timestamps."""
    window_samples = int(sr * window_sec)
    if len(y) <= window_samples:
        return [
            {
                "index": 0,
                "start_sec": 0.0,
                "end_sec": min(window_sec, len(y) / sr) if len(y) > 0 else window_sec,
                "audio": pad_or_trim(y, window_samples),
            }
        ]

    windows = []
    idx = 0
    for start in range(0, len(y), window_samples):
        chunk = y[start : start + window_samples]
        # Skip tiny trailing remnants (< 1 second) unless it is the only chunk
        if len(chunk) < sr and idx > 0:
            break
        start_sec = start / sr
        end_sec = min((start + window_samples) / sr, len(y) / sr)
        windows.append(
            {
                "index": idx,
                "start_sec": round(start_sec, 2),
                "end_sec": round(end_sec, 2),
                "audio": pad_or_trim(chunk, window_samples),
            }
        )
        idx += 1
    return windows


def audio_to_mel_spectrogram(
    y: np.ndarray,
    sr: int = SAMPLE_RATE,
    n_mels: int = N_MELS,
    n_fft: int = N_FFT,
    hop_length: int = HOP_LENGTH,
    img_size: int = IMG_SIZE,
) -> tuple[np.ndarray, torch.Tensor]:
    """Convert a 5s waveform to a Log-Mel Spectrogram and a (3, H, W) tensor.

    Returns:
        s_db: Raw 2D float32 array in decibels of shape (n_mels, frames) for plotting.
        tensor: Normalized 3-channel float32 tensor of shape (3, img_size, img_size).
    """
    y_fixed = pad_or_trim(y, int(sr * CLIP_SECONDS))
    mel = librosa.feature.melspectrogram(
        y=y_fixed,
        sr=sr,
        n_mels=n_mels,
        n_fft=n_fft,
        hop_length=hop_length,
        power=2.0,
    )
    s_db = librosa.power_to_db(mel, ref=np.max).astype(np.float32)

    # Min-max normalize to [0, 1] per clip
    s_min, s_max = float(s_db.min()), float(s_db.max())
    if s_max - s_min > 1e-6:
        norm = (s_db - s_min) / (s_max - s_min)
    else:
        norm = np.zeros_like(s_db, dtype=np.float32)

    # Flip vertically so low frequencies sit at the bottom in image coordinates
    norm_flipped = np.flipud(norm)
    resized = cv2.resize(norm_flipped, (img_size, img_size), interpolation=cv2.INTER_LINEAR)
    stacked = np.stack([resized, resized, resized], axis=0).astype(np.float32)
    tensor = torch.from_numpy(stacked)
    return s_db, tensor


def audio_to_wav_bytes(y: np.ndarray, sr: int = SAMPLE_RATE) -> bytes:
    """Serialize a 1D audio array into in-memory WAV bytes for Streamlit playback."""
    buf = io.BytesIO()
    sf.write(buf, y, sr, format="WAV")
    buf.seek(0)
    return buf.read()
