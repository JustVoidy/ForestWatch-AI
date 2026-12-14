"""Grad-CAM explainability and incident report rendering utilities."""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import cv2
import librosa.display
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn

from src.config import HOP_LENGTH, SAMPLE_RATE

matplotlib.use("Agg")


class ResNetGradCAM:
    """Minimal, self-contained Grad-CAM for ResNet-18's final convolutional block."""

    def __init__(self, model: nn.Module, target_layer: nn.Module | None = None) -> None:
        self.model = model
        self.target_layer = target_layer or model.layer4[-1]
        self.activations: torch.Tensor | None = None
        self.gradients: torch.Tensor | None = None
        self._handles = [
            self.target_layer.register_forward_hook(self._save_activation),
            self.target_layer.register_full_backward_hook(self._save_gradient),
        ]

    def _save_activation(self, _module, _inputs, output) -> None:
        self.activations = output.detach()

    def _save_gradient(self, _module, _grad_input, grad_output) -> None:
        self.gradients = grad_output[0].detach()

    def close(self) -> None:
        for handle in self._handles:
            handle.remove()
        self._handles.clear()

    def generate(
        self,
        input_tensor: torch.Tensor,
        target_class_idx: int,
        device: torch.device,
        output_shape: tuple[int, int],
    ) -> np.ndarray:
        """Compute a normalized [0, 1] Grad-CAM heatmap aligned with `(n_mels, frames)`.

        Because `audio_to_mel_spectrogram` flips the spectrogram vertically for CNN
        image coordinates, we flip the resulting CAM vertically back so row 0
        aligns with the lowest mel frequency in `librosa.display.specshow`.
        """
        self.model.eval()
        self.model.zero_grad(set_to_none=True)

        batch = input_tensor.unsqueeze(0).to(device).requires_grad_(True)
        logits = self.model(batch)
        score = logits[0, target_class_idx]
        score.backward()

        if self.activations is None or self.gradients is None:
            raise RuntimeError("Grad-CAM hooks did not capture activations/gradients.")

        # Global average pooling of gradients across spatial dimensions -> channel weights
        weights = torch.mean(self.gradients, dim=(2, 3), keepdim=True)
        cam = torch.sum(weights * self.activations, dim=1).squeeze(0)
        cam = torch.relu(cam).cpu().numpy()

        cam_max = float(cam.max())
        if cam_max > 1e-8:
            cam = cam / cam_max
        else:
            cam = np.zeros_like(cam, dtype=np.float32)

        # Flip vertically back to mel-frequency bottom-to-top orientation, then resize
        n_mels, n_frames = output_shape
        cam_mel_order = np.flipud(cam)
        cam_resized = cv2.resize(cam_mel_order, (n_frames, n_mels), interpolation=cv2.INTER_CUBIC)
        cam_resized = np.clip(cam_resized, 0.0, 1.0).astype(np.float32)
        return cam_resized


def render_xai_figure(
    s_db: np.ndarray,
    cam_map: np.ndarray,
    pred_label: str,
    confidence: float,
    is_uncertain: bool,
    sr: int = SAMPLE_RATE,
    hop_length: int = HOP_LENGTH,
    subtitle: str = "",
) -> plt.Figure:
    """Render side-by-side Log-Mel Spectrogram and Grad-CAM overlay figure."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), dpi=140, constrained_layout=True)

    # Panel 1: Raw Log-Mel Spectrogram
    img0 = librosa.display.specshow(
        s_db,
        sr=sr,
        hop_length=hop_length,
        x_axis="time",
        y_axis="mel",
        cmap="magma",
        ax=axes[0],
    )
    axes[0].set_title("Log-Mel Spectrogram (Audio Features)", fontsize=11, fontweight="bold")
    fig.colorbar(img0, ax=axes[0], format="%+2.0f dB", fraction=0.046, pad=0.03)

    # Panel 2: Spectrogram + Grad-CAM Heatmap Overlay
    librosa.display.specshow(
        s_db,
        sr=sr,
        hop_length=hop_length,
        x_axis="time",
        y_axis="mel",
        cmap="gray",
        ax=axes[1],
    )
    times = librosa.frames_to_time(np.arange(s_db.shape[1] + 1), sr=sr, hop_length=hop_length)
    mel_freqs = librosa.mel_frequencies(n_mels=s_db.shape[0] + 1, fmin=0.0, fmax=sr / 2.0)
    cam_mesh = axes[1].pcolormesh(
        times,
        mel_freqs,
        cam_map,
        cmap="jet",
        alpha=0.55,
        vmin=0.0,
        vmax=1.0,
        shading="auto",
    )
    axes[1].set_title("Grad-CAM XAI (Where ResNet-18 Focused)", fontsize=11, fontweight="bold")
    fig.colorbar(cam_mesh, ax=axes[1], label="Importance", fraction=0.046, pad=0.03)

    status_tag = f"{pred_label} ({confidence * 100:.1f}%)"
    if is_uncertain:
        status_tag = f"Uncertain - Review ({confidence * 100:.1f}%)"
    header = f"Prediction: {status_tag}"
    if subtitle:
        header = f"{header} | {subtitle}"
    fig.suptitle(header, fontsize=12, fontweight="bold")
    return fig


def build_incident_report(
    fig: plt.Figure,
    zone: str,
    clip_name: str,
    window_label: str,
    prediction: dict,
) -> tuple[bytes, bytes]:
    """Generate downloadable PNG evidence image and JSON incident metadata."""
    png_buf = io.BytesIO()
    fig.savefig(png_buf, format="png", bbox_inches="tight", dpi=150)
    png_buf.seek(0)

    payload = {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sensor_zone": zone,
        "clip_name": clip_name,
        "window": window_label,
        "display_label": prediction["display_label"],
        "raw_predicted_class": prediction["raw_label"],
        "confidence": round(prediction["confidence"], 4),
        "is_uncertain": prediction["is_uncertain"],
        "class_probabilities": {k: round(v, 4) for k, v in prediction["probs"].items()},
        "inference_ms": prediction["inference_ms"],
    }
    json_bytes = json.dumps(payload, indent=2).encode("utf-8")
    return png_buf.read(), json_bytes
