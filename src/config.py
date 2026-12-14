"""Central configuration for the Forest Acoustic XAI Monitor."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_FSC22_DIR = DATA_DIR / "raw_fsc22"
EXTERNAL_TEST_DIR = DATA_DIR / "external_test"
MODELS_DIR = BASE_DIR / "models"
REPORTS_DIR = BASE_DIR / "reports"
DEFAULT_MODEL_PATH = MODELS_DIR / "resnet18_forest.pth"

# Audio & Spectrogram parameters
SAMPLE_RATE = 22050
CLIP_SECONDS = 5.0
CLIP_SAMPLES = int(SAMPLE_RATE * CLIP_SECONDS)
N_MELS = 128
N_FFT = 2048
HOP_LENGTH = 512
IMG_SIZE = 224

# Target classes for our 3-class ranger alert setup
CLASSES = ["Logging_Threat", "Fire", "Normal_Forest"]
CLASS_TO_IDX = {name: idx for idx, name in enumerate(CLASSES)}
IDX_TO_CLASS = {idx: name for idx, name in enumerate(CLASSES)}

# Default confidence gate: predictions below this are flagged for manual review
UNCERTAIN_THRESHOLD = 0.75

# Maps FSC22 (and ESC-50) fine-grained class names (normalized) to our 3 target classes
RAW_LABEL_MAP = {
    # Logging / illegal cutting threats
    "chainsaw": "Logging_Threat",
    "axe": "Logging_Threat",
    "handsaw": "Logging_Threat",
    "hand_saw": "Logging_Threat",
    "woodchop": "Logging_Threat",
    "wood chop": "Logging_Threat",
    "wood_chop": "Logging_Threat",
    "wood chopping": "Logging_Threat",
    # Wildfire threat
    "fire": "Fire",
    "crackling_fire": "Fire",
    "crackling fire": "Fire",
    "forest fire": "Fire",
    # Safe natural forest baseline
    "rain": "Normal_Forest",
    "wind": "Normal_Forest",
    "bird": "Normal_Forest",
    "birds": "Normal_Forest",
    "birdchirping": "Normal_Forest",
    "bird song": "Normal_Forest",
    "chirping_birds": "Normal_Forest",
    "chirping birds": "Normal_Forest",
    "thunder": "Normal_Forest",
    "thunderstorm": "Normal_Forest",
    "insect": "Normal_Forest",
    "insects": "Normal_Forest",
    "crickets": "Normal_Forest",
}

ZONES = [
    "Zone A - North Ridge",
    "Zone B - Riverbed",
    "Zone C - Logging Trail",
]
