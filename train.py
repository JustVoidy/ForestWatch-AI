"""Train and evaluate ResNet-18 on forest audio spectrograms with Grad-CAM reporting."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight
from torch.utils.data import DataLoader
from tqdm import tqdm

from src.audio_utils import audio_to_mel_spectrogram, load_audio
from src.config import (
    CLASSES,
    DEFAULT_MODEL_PATH,
    MODELS_DIR,
    RAW_FSC22_DIR,
    REPORTS_DIR,
    UNCERTAIN_THRESHOLD,
)
from src.data_loader import ForestAudioDataset, discover_fsc22_samples
from src.model import build_resnet18, get_device, get_model_size_mb
from src.xai_utils import ResNetGradCAM, render_xai_figure

matplotlib.use("Agg")


def evaluate_loader(model: nn.Module, loader: DataLoader, criterion: nn.Module, device: torch.device) -> tuple[float, float, np.ndarray, np.ndarray]:
    """Run evaluation over a DataLoader and return (loss, macro_f1, y_true, y_pred)."""
    model.eval()
    total_loss = 0.0
    all_true: list[int] = []
    all_pred: list[int] = []

    with torch.no_grad():
        for inputs, targets in loader:
            inputs = inputs.to(device)
            targets = targets.to(device)
            logits = model(inputs)
            loss = criterion(logits, targets)
            total_loss += loss.item() * inputs.size(0)
            preds = logits.argmax(dim=1)
            all_true.extend(targets.cpu().tolist())
            all_pred.extend(preds.cpu().tolist())

    avg_loss = total_loss / max(len(loader.dataset), 1)
    y_true = np.array(all_true)
    y_pred = np.array(all_pred)
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    return avg_loss, macro_f1, y_true, y_pred


def save_training_curves(history: dict, output_path: Path) -> None:
    """Plot and save training loss and validation Macro-F1 curves."""
    epochs = range(1, len(history["train_loss"]) + 1)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), dpi=140)

    axes[0].plot(epochs, history["train_loss"], marker="o", label="Train Loss")
    axes[0].plot(epochs, history["val_loss"], marker="s", label="Val Loss")
    axes[0].set_title("Loss Curve")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Cross-Entropy Loss")
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    axes[1].plot(epochs, history["val_f1"], marker="o", color="green", label="Val Macro-F1")
    axes[1].set_title("Validation Macro-F1")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Macro-F1")
    axes[1].set_ylim(0.0, 1.05)
    axes[1].legend()
    axes[1].grid(alpha=0.3)

    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def save_confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray, output_path: Path) -> None:
    """Plot and save a clean 3x3 confusion matrix."""
    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(CLASSES))))
    fig, ax = plt.subplots(figsize=(5.5, 4.5), dpi=140)
    im = ax.imshow(cm, cmap="Blues")
    fig.colorbar(im, ax=ax)

    ax.set_xticks(range(len(CLASSES)))
    ax.set_yticks(range(len(CLASSES)))
    ax.set_xticklabels(CLASSES, rotation=20, ha="right")
    ax.set_yticklabels(CLASSES)
    ax.set_xlabel("Predicted Label")
    ax.set_ylabel("True Label")
    ax.set_title("Test Set Confusion Matrix")

    thresh = cm.max() / 2.0 if cm.max() > 0 else 0.5
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j,
                i,
                str(cm[i, j]),
                ha="center",
                va="center",
                color="white" if cm[i, j] > thresh else "black",
                fontweight="bold",
            )

    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def benchmark_cpu_latency(model: nn.Module, sample_tensor: torch.Tensor, runs: int = 20) -> float:
    """Measure average single-clip inference time (ms) on CPU to simulate edge deployment."""
    cpu_model = build_resnet18(num_classes=len(CLASSES), pretrained=False)
    cpu_model.load_state_dict({k: v.cpu() for k, v in model.state_dict().items()})
    cpu_model.eval()
    batch = sample_tensor.unsqueeze(0).cpu()

    with torch.no_grad():
        for _ in range(3):
            cpu_model(batch)
        start = time.perf_counter()
        for _ in range(runs):
            cpu_model(batch)
        elapsed_ms = ((time.perf_counter() - start) / runs) * 1000.0
    return round(elapsed_ms, 2)


def export_sample_gradcams(
    model: nn.Module,
    test_samples: list[tuple[Path, int]],
    y_true: np.ndarray,
    y_pred: np.ndarray,
    device: torch.device,
    reports_dir: Path,
) -> None:
    """Save Grad-CAM visualizations for correctly classified classes and one failure case."""
    gradcam = ResNetGradCAM(model)
    saved_classes: set[int] = set()
    saved_failure = False

    try:
        for idx, (wav_path, true_idx) in enumerate(test_samples):
            pred_idx = int(y_pred[idx])
            need_correct = pred_idx == true_idx and true_idx not in saved_classes
            need_failure = pred_idx != true_idx and not saved_failure
            if not (need_correct or need_failure):
                continue

            y, sr = load_audio(wav_path)
            s_db, tensor = audio_to_mel_spectrogram(y, sr=sr)
            with torch.no_grad():
                probs = torch.softmax(model(tensor.unsqueeze(0).to(device)), dim=1)[0].cpu().numpy()
            confidence = float(probs[pred_idx])
            cam_map = gradcam.generate(tensor, pred_idx, device, output_shape=s_db.shape)

            subtitle = f"True: {CLASSES[true_idx]} | File: {wav_path.name}"
            fig = render_xai_figure(
                s_db=s_db,
                cam_map=cam_map,
                pred_label=CLASSES[pred_idx],
                confidence=confidence,
                is_uncertain=confidence < UNCERTAIN_THRESHOLD,
                subtitle=subtitle,
            )

            if need_correct:
                out_file = reports_dir / f"gradcam_{CLASSES[true_idx].lower()}.png"
                fig.savefig(out_file, bbox_inches="tight")
                saved_classes.add(true_idx)
            elif need_failure:
                out_file = reports_dir / "failure_case_gradcam.png"
                fig.savefig(out_file, bbox_inches="tight")
                saved_failure = True

            plt.close(fig)
            if len(saved_classes) == len(CLASSES) and saved_failure:
                break
    finally:
        gradcam.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train ResNet-18 on forest acoustic data.")
    parser.add_argument("--data-dir", type=Path, default=RAW_FSC22_DIR, help="Path to FSC22 dataset root.")
    parser.add_argument("--epochs", type=int, default=15, help="Number of training epochs.")
    parser.add_argument("--batch-size", type=int, default=16, help="Mini-batch size.")
    parser.add_argument("--lr", type=float, default=1e-4, help="Adam learning rate.")
    parser.add_argument("--output-model", type=Path, default=DEFAULT_MODEL_PATH, help="Checkpoint save path.")
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_DIR, help="Directory for evaluation plots.")
    parser.add_argument("--no-pretrained", action="store_true", help="Train ResNet-18 from random init.")
    args = parser.parse_args()

    args.output_model.parent.mkdir(parents=True, exist_ok=True)
    args.reports_dir.mkdir(parents=True, exist_ok=True)

    samples = discover_fsc22_samples(args.data_dir)
    labels = [lbl for _, lbl in samples]

    print(f"Discovered {len(samples)} clips across {len(CLASSES)} classes:")
    for idx, cls_name in enumerate(CLASSES):
        print(f"  - {cls_name}: {sum(1 for l in labels if l == idx)} clips")

    # Stratified 70% train / 15% val / 15% test split
    train_samples, temp_samples, train_labels, temp_labels = train_test_split(
        samples, labels, test_size=0.30, stratify=labels, random_state=42
    )
    val_samples, test_samples, _, _ = train_test_split(
        temp_samples, temp_labels, test_size=0.50, stratify=temp_labels, random_state=42
    )

    train_loader = DataLoader(ForestAudioDataset(train_samples), batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(ForestAudioDataset(val_samples), batch_size=args.batch_size, shuffle=False)
    test_loader = DataLoader(ForestAudioDataset(test_samples), batch_size=args.batch_size, shuffle=False)

    device = get_device()
    print(f"Using device: {device}")

    class_weights = compute_class_weight(
        class_weight="balanced",
        classes=np.arange(len(CLASSES)),
        y=np.array(train_labels),
    )
    weight_tensor = torch.tensor(class_weights, dtype=torch.float32, device=device)
    criterion = nn.CrossEntropyLoss(weight=weight_tensor)

    model = build_resnet18(num_classes=len(CLASSES), pretrained=not args.no_pretrained).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)

    history = {"train_loss": [], "val_loss": [], "val_f1": []}
    best_val_f1 = -1.0

    for epoch in range(1, args.epochs + 1):
        model.train()
        running_loss = 0.0
        for inputs, targets in tqdm(train_loader, desc=f"Epoch {epoch}/{args.epochs}", leave=False):
            inputs = inputs.to(device)
            targets = targets.to(device)
            optimizer.zero_grad()
            logits = model(inputs)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * inputs.size(0)

        train_loss = running_loss / max(len(train_loader.dataset), 1)
        val_loss, val_f1, _, _ = evaluate_loader(model, val_loader, criterion, device)

        history["train_loss"].append(train_loss)
        history["val_loss"].append(val_loss)
        history["val_f1"].append(val_f1)
        print(f"Epoch {epoch:02d}/{args.epochs} | Train Loss: {train_loss:.4f} | Val Loss: {val_loss:.4f} | Val Macro-F1: {val_f1:.4f}")

        if val_f1 > best_val_f1:
            best_val_f1 = val_f1
            torch.save(
                {
                    "model_state_dict": model.state_dict(),
                    "classes": CLASSES,
                    "best_val_f1": best_val_f1,
                },
                args.output_model,
            )

    save_training_curves(history, args.reports_dir / "training_curves.png")

    # Load best checkpoint for final test evaluation
    best_ckpt = torch.load(args.output_model, map_location=device, weights_only=False)
    model.load_state_dict(best_ckpt["model_state_dict"])
    test_loss, test_f1, y_true, y_pred = evaluate_loader(model, test_loader, criterion, device)

    report_text = classification_report(y_true, y_pred, target_names=CLASSES, digits=4, zero_division=0)
    print("\n=== Test Set Evaluation ===")
    print(f"Test Loss: {test_loss:.4f} | Test Macro-F1: {test_f1:.4f}")
    print(report_text)

    save_confusion_matrix(y_true, y_pred, args.reports_dir / "confusion_matrix.png")

    sample_tensor, _ = ForestAudioDataset([test_samples[0]])[0]
    cpu_ms = benchmark_cpu_latency(model, sample_tensor)
    model_size_mb = get_model_size_mb(args.output_model)

    summary = {
        "test_macro_f1": round(test_f1, 4),
        "best_val_macro_f1": round(best_val_f1, 4),
        "model_size_mb": model_size_mb,
        "cpu_inference_ms": cpu_ms,
        "num_train": len(train_samples),
        "num_val": len(val_samples),
        "num_test": len(test_samples),
    }
    (args.reports_dir / "metrics_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    export_sample_gradcams(model, test_samples, y_true, y_pred, device, args.reports_dir)
    print(f"\nSaved checkpoint to {args.output_model} ({model_size_mb} MB, CPU inference ~{cpu_ms} ms/clip)")
    print(f"Saved evaluation plots and Grad-CAM samples to {args.reports_dir}")


if __name__ == "__main__":
    main()
