# ForestWatch

ForestWatch helps rangers find the few seconds of a recording that might contain a chainsaw, an axe or a fire. It classifies five-second segments as **Fire**, **Logging Threat** or **Normal Forest**. Scores below 75% are marked for manual review by default.

[Project report (Word)](docs/ForestWatch.docx) | [Sample input](docs/input.png) | [Evaluation metrics](reports/metrics_summary.json)

![ForestWatch flagging a five-second fire recording](docs/output.png)

## Run locally

Use Python 3.11 or 3.12 and Node.js 22 with npm. The trained ResNet-18 model is included. You can analyse your own recordings without training the model.

**1. Start the FastAPI server** from the project root.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
~~~

On macOS or Linux, create the environment with `python3 -m venv .venv` and use `.venv/bin/python` in the next two commands.

**2. Start the SvelteKit interface** in a second terminal from the project root.

~~~sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
~~~

**3. Open [ForestWatch](http://127.0.0.1:5173)** and choose **Acoustic Analysis**. Upload a WAV file, select a zone and click **Run Acoustic Analysis**. Select a result and choose **Generate Explanation** to see which parts of the spectrogram influenced the prediction.

For replay simulations, place your own recordings in `data/external_test/`. Use names containing fire, logging or normal so the simulator can select a matching clip. Map tiles require internet access. Sensor positions and battery readings in simulations are illustrative.

## How it works

The backend converts audio to mono at 22.05 kHz and creates a log-Mel spectrogram for each window. ResNet-18 scores the three classes. Grad-CAM highlights regions of the spectrogram that contributed to a prediction.

| FSC22 split | Clips |
| --- | ---: |
| Training | 525 |
| Validation | 112 |
| Testing | 113 |

The saved evaluation reports **0.9241 macro F1** on the test set. See the [confusion matrix](reports/confusion_matrix.png), [training curves](reports/training_curves.png) and [example of a misclassification](reports/failure_case_gradcam.png). An alert needs field verification. Sound alone cannot establish that logging is illegal.

## Project files

| Path | Contents |
| --- | --- |
| backend/ | FastAPI endpoints, incident management and local SQLite storage |
| frontend/ | SvelteKit dashboard and map |
| src/ | Audio processing, data loading, model and Grad-CAM |
| models/ | Trained model weights |
| reports/ | Evaluation results and figures |
| docs/ | Project report and screenshots |
| tests/ | Audio, model and dataset smoke tests |

## Tests and optional training

With the Python environment activated, run the tests from the project root.

~~~sh
python -m pip install pytest
python -m pytest -q
~~~

To retrain, extract the FSC22 dataset with its metadata CSV and audio files under `data/raw_fsc22/`. Back up the included checkpoint and reports first because training writes to those locations.

~~~sh
python train.py --data-dir data/raw_fsc22 --epochs 15 --batch-size 16
~~~

The [training notebook](train_and_evaluate.ipynb) covers the same workflow. The dataset and sample recordings are excluded. The application stores incidents and audio evidence locally under `data/`, which Git ignores.
