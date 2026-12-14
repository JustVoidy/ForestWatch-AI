from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import torch
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from src.audio_utils import audio_to_mel_spectrogram, load_audio, slice_audio_windows
from src.config import CLASSES, DEFAULT_MODEL_PATH, EXTERNAL_TEST_DIR, HOP_LENGTH, REPORTS_DIR, SAMPLE_RATE, UNCERTAIN_THRESHOLD, ZONES
from src.model import get_model_size_mb, load_trained_model, predict_tensor
from src.xai_utils import ResNetGradCAM, build_incident_report, render_xai_figure

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "forestwatch.sqlite3"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="ForestWatch API", version="1.0.0", description="Acoustic threat monitoring and explainable inference API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_model_lock = threading.Lock()
_model_bundle: tuple[Any, dict, torch.device] | None = None
_analysis_cache: dict[str, dict[str, Any]] = {}
_cache_lock = threading.Lock()


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            zone TEXT NOT NULL,
            clip TEXT NOT NULL,
            window_label TEXT NOT NULL,
            prediction TEXT NOT NULL,
            class_name TEXT NOT NULL,
            confidence REAL NOT NULL,
            status TEXT NOT NULL,
            inference_ms REAL NOT NULL,
            probabilities TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS zones (
            name TEXT PRIMARY KEY,
            latitude REAL,
            longitude REAL,
            updated_at TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS cases (id INTEGER PRIMARY KEY, zone TEXT NOT NULL, class_name TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'Detected', notes TEXT NOT NULL DEFAULT '', hits INTEGER NOT NULL DEFAULT 1, evidence_id INTEGER NOT NULL)""")
        if 'team' not in [r[1] for r in conn.execute('PRAGMA table_info(cases)')]:
            conn.execute("ALTER TABLE cases ADD COLUMN team TEXT NOT NULL DEFAULT 'Unassigned'")
        conn.execute("CREATE TABLE IF NOT EXISTS case_events (id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, timestamp TEXT NOT NULL, description TEXT NOT NULL)")
        for zone in ZONES:
            conn.execute("INSERT OR IGNORE INTO zones(name) VALUES (?)", (zone,))
        # Demonstration locations in Corbett Tiger Reserve; preserve user-configured positions.
        defaults = {
            "Zone A - North Ridge": (29.57, 78.89),
            "Zone B - Riverbed": (29.51, 78.86),
            "Zone C - Logging Trail": (29.44, 78.96),
        }
        for zone, (lat, lon) in defaults.items():
            conn.execute("UPDATE zones SET latitude=?, longitude=? WHERE name=? AND latitude IS NULL AND longitude IS NULL", (lat, lon, zone))


@app.on_event("startup")
def startup() -> None:
    init_db()
    EXTERNAL_TEST_DIR.mkdir(parents=True, exist_ok=True)


def get_bundle():
    global _model_bundle
    if not DEFAULT_MODEL_PATH.exists():
        raise HTTPException(status_code=503, detail=f"Model checkpoint not found: {DEFAULT_MODEL_PATH}")
    if _model_bundle is None:
        with _model_lock:
            if _model_bundle is None:
                _model_bundle = load_trained_model(DEFAULT_MODEL_PATH)
    return _model_bundle


def is_threat(pred: dict) -> bool:
    return (not pred["is_uncertain"]) and pred["raw_label"] in {"Logging_Threat", "Fire"}


def status_for(pred: dict) -> str:
    if pred["is_uncertain"]:
        return "Uncertain"
    return "ALERT" if is_threat(pred) else "Clear"


def incident_dict(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["probabilities"] = json.loads(item["probabilities"])
    return item


@app.get("/api/health")
def health() -> dict:
    ready = DEFAULT_MODEL_PATH.exists()
    metrics_path = REPORTS_DIR / "metrics_summary.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    return {
        "status": "operational" if ready else "model_missing",
        "model_ready": ready,
        "model_name": "ResNet-18 + Grad-CAM",
        "model_size_mb": get_model_size_mb(DEFAULT_MODEL_PATH),
        "device": str(_model_bundle[2]) if ready and _model_bundle is not None else ("cuda" if torch.cuda.is_available() else "cpu"),
        "classes": CLASSES,
        "confidence_threshold": UNCERTAIN_THRESHOLD,
        "metrics": metrics,
    }


@app.get("/api/overview")
def overview() -> dict:
    with db() as conn:
        rows = conn.execute("SELECT * FROM incidents ORDER BY timestamp DESC").fetchall()
    items = [incident_dict(row) for row in rows]
    threats = [x for x in items if x["status"] == "ALERT"]
    uncertain = [x for x in items if x["status"] == "Uncertain"]
    clear = [x for x in items if x["status"] == "Clear"]
    latencies = [x["inference_ms"] for x in items]
    class_counts = {name: sum(1 for x in items if x["class_name"] == name) for name in CLASSES}
    # Group by minute for a useful activity timeline without fabricating samples.
    buckets: dict[str, dict[str, int]] = {}
    for item in reversed(items):
        key = item["timestamp"][:16]
        bucket = buckets.setdefault(key, {"time": key, "alerts": 0, "clear": 0, "uncertain": 0})
        if item["status"] == "ALERT": bucket["alerts"] += 1
        elif item["status"] == "Clear": bucket["clear"] += 1
        else: bucket["uncertain"] += 1
    return {
        "windows_analysed": len(items), "threat_alerts": len(threats),
        "uncertain": len(uncertain), "clear": len(clear),
        "average_inference_ms": round(float(np.mean(latencies)), 2) if latencies else 0,
        "class_counts": class_counts, "activity": list(buckets.values())[-40:],
        "recent_incidents": items[:8],
    }


@app.get("/api/incidents")
def incidents(limit: int = 250, status: str | None = None, zone: str | None = None, class_name: str | None = None) -> dict:
    query = "SELECT * FROM incidents WHERE 1=1"
    params: list[Any] = []
    if status and status != "All": query += " AND status=?"; params.append(status)
    if zone and zone != "All": query += " AND zone=?"; params.append(zone)
    if class_name and class_name != "All": query += " AND class_name=?"; params.append(class_name)
    query += " ORDER BY timestamp DESC LIMIT ?"; params.append(max(1, min(limit, 1000)))
    with db() as conn:
        rows = conn.execute(query, params).fetchall()
    return {"items": [incident_dict(row) for row in rows]}


@app.get("/api/incidents/export.csv")
def export_incidents() -> Response:
    with db() as conn:
        rows = conn.execute("SELECT * FROM incidents ORDER BY timestamp DESC").fetchall()
    output = io.StringIO()
    fields = ["id", "timestamp", "zone", "clip", "window_label", "prediction", "class_name", "confidence", "status", "inference_ms", "analysis_id"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row[key] for key in fields})
    return Response(output.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=forestwatch_incidents.csv"})


class ZoneUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


@app.get("/api/test-clips")
def test_clips() -> dict:
    EXTERNAL_TEST_DIR.mkdir(parents=True, exist_ok=True)
    allowed = {".wav", ".mp3", ".ogg", ".flac"}
    items = sorted(p.name for p in EXTERNAL_TEST_DIR.iterdir() if p.is_file() and p.suffix.lower() in allowed)
    return {"items": items}


@app.get("/api/test-clips/{filename}")
def get_test_clip(filename: str):
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid test clip filename")
    path = EXTERNAL_TEST_DIR / filename
    if not path.is_file() or path.suffix.lower() not in {".wav", ".mp3", ".ogg", ".flac"}:
        raise HTTPException(status_code=404, detail="Test clip not found")
    return FileResponse(path, filename=path.name)


@app.get("/api/zones")
def zones() -> dict:
    with db() as conn:
        rows = conn.execute("SELECT name, latitude, longitude, updated_at FROM zones ORDER BY name").fetchall()
    return {"items": [dict(row) for row in rows]}


@app.put("/api/zones/{zone_name:path}")
def update_zone(zone_name: str, payload: ZoneUpdate) -> dict:
    if zone_name not in ZONES:
        raise HTTPException(status_code=404, detail="Unknown sensor zone")
    now = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        conn.execute("UPDATE zones SET latitude=?, longitude=?, updated_at=? WHERE name=?", (payload.latitude, payload.longitude, now, zone_name))
    return {"name": zone_name, "latitude": payload.latitude, "longitude": payload.longitude, "updated_at": now}


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...), zone: str = Form(...), threshold: float = Form(UNCERTAIN_THRESHOLD)) -> dict:
    if zone not in ZONES:
        raise HTTPException(status_code=400, detail="Select a valid sensor zone")
    if not 0.5 <= threshold <= 0.95:
        raise HTTPException(status_code=400, detail="Threshold must be between 0.50 and 0.95")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty")
    try:
        y, sr = load_audio(io.BytesIO(content), sr=SAMPLE_RATE)
    except Exception as exc:
        raise HTTPException(status_code=415, detail=f"Could not decode audio: {exc}") from exc
    windows = slice_audio_windows(y, sr=sr)
    model, checkpoint, device = get_bundle()
    classes = checkpoint.get("classes", CLASSES)
    analysis_id = uuid.uuid4().hex[:12]
    results = []
    cache_items = []
    now = datetime.now(timezone.utc)
    for window in windows:
        s_db, tensor = audio_to_mel_spectrogram(window["audio"], sr=sr)
        pred = predict_tensor(model, tensor, device, classes=classes, threshold=threshold)
        label = f"{window['start_sec']:.1f}s – {window['end_sec']:.1f}s"
        row = {
            "analysis_id": analysis_id, "timestamp": now.isoformat(), "zone": zone,
            "clip": Path(file.filename or "recording.wav").name, "window_label": label,
            "prediction": pred["display_label"], "class_name": pred["raw_label"],
            "confidence": round(pred["confidence"] * 100, 1), "status": status_for(pred),
            "inference_ms": float(pred["inference_ms"]), "probabilities": json.dumps(pred["probs"]),
        }
        with db() as conn:
            cursor = conn.execute("""INSERT INTO incidents(analysis_id,timestamp,zone,clip,window_label,prediction,class_name,confidence,status,inference_ms,probabilities)
                VALUES(:analysis_id,:timestamp,:zone,:clip,:window_label,:prediction,:class_name,:confidence,:status,:inference_ms,:probabilities)""", row)
            row["id"] = cursor.lastrowid
            if row['status'] == 'ALERT':
                case = conn.execute("SELECT id FROM cases WHERE zone=? AND class_name=? AND state NOT IN ('Resolved','False positive') AND julianday(?) - julianday(last_seen) <= 5.0/1440 ORDER BY id DESC LIMIT 1", (zone,row['class_name'],row['timestamp'])).fetchone()
                if case:
                    conn.execute("UPDATE cases SET last_seen=?, hits=hits+1 WHERE id=?", (row['timestamp'],case['id']))
                else:
                    conn.execute("INSERT INTO cases(zone,class_name,first_seen,last_seen,evidence_id) VALUES(?,?,?,?,?)", (zone,row['class_name'],row['timestamp'],row['timestamp'],row['id']))
        result = {
            "index": window["index"], "window_label": label,
            "start_sec": window["start_sec"], "end_sec": window["end_sec"],
            "prediction": pred["display_label"], "class_name": pred["raw_label"],
            "confidence": round(pred["confidence"] * 100, 1), "status": status_for(pred),
            "inference_ms": pred["inference_ms"], "probabilities": pred["probs"],
            "incident_id": row["id"],
        }
        results.append(result)
        cache_items.append({"window": window, "s_db": s_db, "tensor": tensor, "pred": pred})
    evidence_dir = ROOT / 'data' / 'evidence'
    evidence_dir.mkdir(exist_ok=True)
    if any(x['status'] == 'ALERT' for x in results):
        import soundfile as sf
        sf.write(evidence_dir / f'{analysis_id}.wav', y, sr)
    with _cache_lock:
        _analysis_cache[analysis_id] = {"items": cache_items, "zone": zone, "clip": Path(file.filename or "recording.wav").name, "sr": sr, "device": device}
        # Keep the in-memory XAI cache bounded for a long-running station.
        while len(_analysis_cache) > 12:
            _analysis_cache.pop(next(iter(_analysis_cache)))
    return {
        "analysis_id": analysis_id, "clip": Path(file.filename or "recording.wav").name,
        "zone": zone, "duration_sec": round(len(y) / sr, 2), "sample_rate": sr,
        "windows_analysed": len(results), "threat_windows": sum(x["status"] == "ALERT" for x in results),
        "results": results,
    }


@app.get("/api/analysis/{analysis_id}/explain/{window_index}")
def explain(analysis_id: str, window_index: int) -> dict:
    if len(analysis_id)!=12 or any(c not in '0123456789abcdef' for c in analysis_id) or window_index < 0:
        raise HTTPException(404, 'Invalid evidence identifier')
    saved = ROOT / 'data' / 'evidence' / f'{analysis_id}_{window_index}.json'
    if saved.is_file():
        return json.loads(saved.read_text())
    with _cache_lock:
        analysis = _analysis_cache.get(analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis explanation is no longer in memory. Re-run the audio analysis to regenerate it.")
    if not 0 <= window_index < len(analysis["items"]):
        raise HTTPException(status_code=404, detail="Window not found")
    model, _, device = get_bundle()
    chosen = analysis["items"][window_index]
    pred, window, s_db = chosen["pred"], chosen["window"], chosen["s_db"]
    gradcam = ResNetGradCAM(model)
    try:
        cam_map = gradcam.generate(chosen["tensor"], pred["pred_idx"], device, output_shape=s_db.shape)
    finally:
        gradcam.close()
    fig = render_xai_figure(s_db, cam_map, pred["raw_label"], pred["confidence"], pred["is_uncertain"], sr=analysis["sr"], hop_length=HOP_LENGTH,
        subtitle=f"{analysis['zone']} · {window['start_sec']:.1f}s–{window['end_sec']:.1f}s")
    png_bytes, json_bytes = build_incident_report(fig, analysis["zone"], analysis["clip"], f"{window['start_sec']:.1f}s - {window['end_sec']:.1f}s", pred)
    plt.close(fig)
    result = {"image_base64": __import__("base64").b64encode(png_bytes).decode("ascii"), "metadata": json.loads(json_bytes.decode("utf-8"))}
    saved.parent.mkdir(exist_ok=True)
    saved.write_text(json.dumps(result))
    return result


@app.get("/api/reports/{filename}")
def report(filename: str) -> Response:
    allowed = {"confusion_matrix.png", "training_curves.png", "failure_case_gradcam.png", "gradcam_fire.png", "gradcam_logging_threat.png", "gradcam_normal_forest.png", "metrics_summary.json"}
    if filename not in allowed:
        raise HTTPException(status_code=404, detail="Report not found")
    path = REPORTS_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report artifact not found")
    media = "application/json" if path.suffix == ".json" else "image/png"
    return Response(path.read_bytes(), media_type=media)


@app.get("/api/model")
def model_info() -> dict:
    metrics_path = REPORTS_DIR / "metrics_summary.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    model, checkpoint, device = get_bundle()
    return {"architecture": "ResNet-18", "explainability": "Grad-CAM", "classes": checkpoint.get("classes", CLASSES),
        "device": str(device), "checkpoint_size_mb": get_model_size_mb(DEFAULT_MODEL_PATH), "metrics": metrics,
        "confidence_threshold": UNCERTAIN_THRESHOLD}


class CaseUpdate(BaseModel):
    state: str
    notes: str = Field(default='', max_length=4000)
    team: str = 'Unassigned'

@app.get('/api/operations')
def operations():
    with db() as conn:
        cases = [dict(r) for r in conn.execute("SELECT c.*, i.confidence, i.analysis_id, i.clip, i.window_label, (SELECT count(*) FROM incidents j WHERE j.analysis_id=i.analysis_id AND j.id<i.id) AS window_index FROM cases c JOIN incidents i ON i.id=c.evidence_id ORDER BY c.last_seen DESC")]
        for c in cases:
            c['timeline'] = [dict(r) for r in conn.execute('SELECT timestamp,description FROM case_events WHERE case_id=? ORDER BY id', (c['id'],))]
        sensors = []
        for z in conn.execute('SELECT * FROM zones ORDER BY name'):
            item = dict(z)
            latest = conn.execute('SELECT * FROM incidents WHERE zone=? ORDER BY id DESC LIMIT 1',(z['name'],)).fetchone()
            item['latest'] = incident_dict(latest) if latest else None
            item['detections'] = conn.execute('SELECT count(*) FROM incidents WHERE zone=?',(z['name'],)).fetchone()[0]
            item['threats'] = conn.execute("SELECT count(*) FROM incidents WHERE zone=? AND status='ALERT'",(z['name'],)).fetchone()[0]
            item['open_cases'] = sum(c['zone']==z['name'] and c['state'] not in ('Resolved','False positive') for c in cases)
            sensors.append(item)
        trend = [dict(r) for r in conn.execute("SELECT substr(timestamp,1,10) AS day, class_name, count(*) AS count, round(avg(confidence),1) AS confidence FROM incidents WHERE status='ALERT' GROUP BY day,class_name ORDER BY day DESC LIMIT 60")]
    return {'cases':cases,'sensors':sensors,'trend':trend}

@app.put('/api/cases/{case_id}')
def update_case(case_id:int, payload:CaseUpdate):
    if payload.state not in ('Detected','Acknowledged','Investigating','Resolved','False positive'):
        raise HTTPException(400,'Invalid incident state')
    with db() as conn:
        if payload.team not in ('Unassigned','Ranger Alpha','Ranger Bravo','Fire Response'):
            raise HTTPException(400,'Invalid simulated team')
        old=conn.execute('SELECT * FROM cases WHERE id=?',(case_id,)).fetchone()
        if old is None: raise HTTPException(404,'Incident not found')
        changes=[]
        if old['state']!=payload.state: changes.append(f"State: {old['state']} → {payload.state}")
        if old['team']!=payload.team: changes.append(f"Simulated assignment: {payload.team}")
        if old['notes']!=payload.notes: changes.append('Investigation notes updated')
        if changes: conn.execute('INSERT INTO case_events(case_id,timestamp,description) VALUES(?,?,?)',(case_id,datetime.now(timezone.utc).isoformat(),'; '.join(changes)))
        result=conn.execute('UPDATE cases SET state=?, notes=?, team=? WHERE id=?',(payload.state,payload.notes,payload.team,case_id))
        if not result.rowcount: raise HTTPException(404,'Incident not found')
    return {'ok':True}

@app.get('/api/evidence/{analysis_id}')
def evidence(analysis_id:str):
    if len(analysis_id)!=12 or any(c not in '0123456789abcdef' for c in analysis_id): raise HTTPException(404,'Evidence not found')
    path=ROOT/'data'/'evidence'/f'{analysis_id}.wav'
    if not path.is_file(): raise HTTPException(404,'Evidence not retained')
    return FileResponse(path,media_type='audio/wav')

@app.get('/api/cases-export.csv')
def export_cases():
    with db() as conn:
        rows=conn.execute('SELECT * FROM cases ORDER BY id DESC').fetchall()
    output=io.StringIO()
    fields=['id','zone','class_name','first_seen','last_seen','state','team','notes','hits','evidence_id']
    writer=csv.DictWriter(output,fieldnames=fields); writer.writeheader()
    for row in rows:
        writer.writerow({k: ("'"+row[k] if isinstance(row[k],str) and row[k].startswith(('=','+','-','@','\t','\r')) else row[k]) for k in fields})
    return Response(output.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=forestwatch_cases.csv'})
