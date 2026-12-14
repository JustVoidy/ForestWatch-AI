"""ResNet-18 model builder, loader, and inference helpers."""

from __future__ import annotations

import time
from pathlib import Path

import torch
import torch.nn as nn
from torchvision import models

from src.config import CLASSES, DEFAULT_MODEL_PATH, UNCERTAIN_THRESHOLD


def get_device() -> torch.device:
    """Return CUDA device when available, otherwise CPU."""
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def build_resnet18(num_classes: int = len(CLASSES), pretrained: bool = True) -> nn.Module:
    """Build a ResNet-18 classifier adapted for 3-class forest acoustic monitoring."""
    weights = models.ResNet18_Weights.DEFAULT if pretrained else None
    model = models.resnet18(weights=weights)
    in_features = model.fc.in_features
    model.fc = nn.Sequential(
        nn.Dropout(p=0.3),
        nn.Linear(in_features, num_classes),
    )
    return model


def load_trained_model(
    checkpoint_path: str | Path = DEFAULT_MODEL_PATH,
    device: torch.device | None = None,
) -> tuple[nn.Module, dict, torch.device]:
    """Load a trained ResNet-18 checkpoint for inference and Grad-CAM."""
    target_device = device or get_device()
    checkpoint = torch.load(str(checkpoint_path), map_location=target_device, weights_only=False)
    classes = checkpoint.get("classes", CLASSES)
    model = build_resnet18(num_classes=len(classes), pretrained=False)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.to(target_device)
    model.eval()
    return model, checkpoint, target_device


def predict_tensor(
    model: nn.Module,
    tensor: torch.Tensor,
    device: torch.device,
    classes: list[str] = CLASSES,
    threshold: float = UNCERTAIN_THRESHOLD,
) -> dict:
    """Run single-window inference and apply the uncertainty confidence gate."""
    batch = tensor.unsqueeze(0).to(device)
    start = time.perf_counter()
    with torch.no_grad():
        logits = model(batch)
        probs_tensor = torch.softmax(logits, dim=1)[0]
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    probs_np = probs_tensor.cpu().numpy()
    top_idx = int(probs_np.argmax())
    confidence = float(probs_np[top_idx])
    raw_label = classes[top_idx]
    is_uncertain = confidence < threshold
    display_label = "Uncertain - Manual Review" if is_uncertain else raw_label

    return {
        "pred_idx": top_idx,
        "raw_label": raw_label,
        "display_label": display_label,
        "confidence": confidence,
        "is_uncertain": is_uncertain,
        "probs": {cls: float(probs_np[i]) for i, cls in enumerate(classes)},
        "inference_ms": round(elapsed_ms, 2),
    }


def get_model_size_mb(checkpoint_path: str | Path = DEFAULT_MODEL_PATH) -> float:
    """Return checkpoint file size in megabytes."""
    path = Path(checkpoint_path)
    if not path.exists():
        return 0.0
    return round(path.stat().st_size / (1024 * 1024), 2)
