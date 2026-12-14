"""Dataset discovery and PyTorch Dataset for FSC22 / folder-based forest audio."""

from __future__ import annotations

import csv
from pathlib import Path

import torch
from torch.utils.data import Dataset

from src.audio_utils import audio_to_mel_spectrogram, load_audio
from src.config import CLASSES, CLASS_TO_IDX, RAW_LABEL_MAP


def _map_raw_label(raw_label: str) -> str | None:
    """Map a fine-grained FSC22/ESC-50 label to one of the 3 target classes."""
    cleaned = raw_label.strip().lower().replace("-", " ")
    if cleaned in RAW_LABEL_MAP:
        return RAW_LABEL_MAP[cleaned]
    for target in CLASSES:
        if cleaned == target.lower():
            return target
    return None


def discover_fsc22_samples(data_dir: str | Path) -> list[tuple[Path, int]]:
    """Discover labeled `.wav` files from either FSC22 CSV+Audio layout or folders.

    Supported layouts inside `data_dir`:
      1) Pre-grouped or fine-grained subfolders: `<data_dir>/<class_name>/*.wav`
      2) FSC22 Kaggle layout: a `.csv` metadata file + `.wav` files anywhere under `data_dir`
    """
    root = Path(data_dir)
    if not root.exists():
        raise FileNotFoundError(f"Dataset directory not found: {root}")

    samples: list[tuple[Path, int]] = []

    # Case 1: Subfolder-based layout
    for subdir in sorted(p for p in root.iterdir() if p.is_dir()):
        mapped = _map_raw_label(subdir.name)
        if mapped is not None:
            label_idx = CLASS_TO_IDX[mapped]
            for wav_path in sorted(subdir.rglob("*.wav")):
                samples.append((wav_path, label_idx))

    if samples:
        return samples

    # Case 2: FSC22 metadata CSV + audio directory layout
    csv_files = list(root.rglob("*.csv"))
    wav_lookup = {p.name.lower(): p for p in root.rglob("*.wav")}

    for csv_path in csv_files:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                continue
            fields_lower = {f.lower().strip(): f for f in reader.fieldnames}

            file_col = next(
                (fields_lower[k] for k in ("dataset file name", "filename", "file_name", "audio_id", "slice_file_name") if k in fields_lower),
                None,
            )
            label_col = next(
                (fields_lower[k] for k in ("class name", "class_name", "category", "label") if k in fields_lower),
                None,
            )
            if not file_col or not label_col:
                continue

            for row in reader:
                fname = row[file_col].strip()
                if not fname.lower().endswith(".wav"):
                    fname = f"{fname}.wav"
                wav_path = wav_lookup.get(fname.lower())
                mapped = _map_raw_label(row[label_col])
                if wav_path is not None and mapped is not None:
                    samples.append((wav_path, CLASS_TO_IDX[mapped]))

        if samples:
            return samples

    raise RuntimeError(
        f"No matching audio clips found in '{root}'. Place FSC22 files (Audio + Metadata CSV) "
        f"or class folders ({', '.join(CLASSES)}) inside {root}."
    )


class ForestAudioDataset(Dataset):
    """PyTorch Dataset converting 5-second forest audio clips to (3, 224, 224) spectrograms."""

    def __init__(self, samples: list[tuple[Path, int]]) -> None:
        self.samples = samples

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, int]:
        wav_path, label_idx = self.samples[idx]
        y, sr = load_audio(wav_path)
        _, tensor = audio_to_mel_spectrogram(y, sr=sr)
        return tensor, label_idx
