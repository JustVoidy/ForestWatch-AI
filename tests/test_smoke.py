"""Smoke tests for audio preprocessing, ResNet-18 inference, Grad-CAM, and dataset discovery."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf
import torch

from src.audio_utils import audio_to_mel_spectrogram, slice_audio_windows
from src.config import CLASSES, SAMPLE_RATE
from src.data_loader import discover_fsc22_samples
from src.model import build_resnet18, predict_tensor
from src.xai_utils import ResNetGradCAM, build_incident_report, render_xai_figure


def test_audio_pipeline_and_gradcam() -> None:
    t = np.linspace(0, 11.0, int(SAMPLE_RATE * 11.0), dtype=np.float32)
    waveform = 0.3 * np.sin(2 * np.pi * 440.0 * t)
    windows = slice_audio_windows(waveform, sr=SAMPLE_RATE, window_sec=5.0)
    assert len(windows) == 3

    s_db, tensor = audio_to_mel_spectrogram(windows[0]["audio"], sr=SAMPLE_RATE)
    assert s_db.shape[0] == 128
    assert tensor.shape == (3, 224, 224)

    device = torch.device("cpu")
    model = build_resnet18(num_classes=len(CLASSES), pretrained=False).to(device)
    model.eval()

    pred = predict_tensor(model, tensor, device, threshold=0.75)
    assert pred["raw_label"] in CLASSES
    assert abs(sum(pred["probs"].values()) - 1.0) < 1e-4

    gradcam = ResNetGradCAM(model)
    try:
        cam = gradcam.generate(tensor, pred["pred_idx"], device, output_shape=s_db.shape)
    finally:
        gradcam.close()

    assert cam.shape == s_db.shape
    assert float(cam.min()) >= 0.0 and float(cam.max()) <= 1.0

    fig = render_xai_figure(
        s_db=s_db,
        cam_map=cam,
        pred_label=pred["raw_label"],
        confidence=pred["confidence"],
        is_uncertain=pred["is_uncertain"],
    )
    png_bytes, json_bytes = build_incident_report(fig, "Zone A", "sample.wav", "0.0s - 5.0s", pred)
    plt.close(fig)
    assert len(png_bytes) > 1000
    assert b"Zone A" in json_bytes


def test_dataset_discovery_on_temp_dirs(tmp_path: Path) -> None:
    for cls in ("Chainsaw", "Fire", "Rain"):
        cls_dir = tmp_path / cls
        cls_dir.mkdir(parents=True)
        clip = np.zeros(SAMPLE_RATE * 2, dtype=np.float32)
        sf.write(cls_dir / f"{cls.lower()}_01.wav", clip, SAMPLE_RATE)

    samples = discover_fsc22_samples(tmp_path)
    assert len(samples) == 3
    assert {lbl for _, lbl in samples} == {0, 1, 2}
