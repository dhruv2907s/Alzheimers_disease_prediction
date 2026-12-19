from fastapi import FastAPI, UploadFile, File, HTTPException, Request, Body
from .models.input import PatientInput
from ml.image_model.final_run import predict_image
from ml.alele_model.final_run import predict_patient_risk 
from ml.base_model.using_model import predict_alzheimer
from ml.base_model.using_model import sample_patient
from ml.ocr.final_run import MedicalBloodReportExtractor
from ml.lstm_model.predict import predict_diagnosis
from PIL import Image
import io
import os
from typing import List
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

extractor = MedicalBloodReportExtractor()

def _parse_allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "").strip()
    if not raw:
        return ["*"]
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]

allowed_origins = _parse_allowed_origins()

app = FastAPI(title="Alzheimer's Disease Prediction API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=allowed_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "alzheimers-prediction-api",
        "groq_key_configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
    }


@app.post("/alele")
def predict(data: PatientInput):
    result = predict_patient_risk(
        ABETA=data.ABETA,
        TAU=data.TAU,
        MMSE=data.MMSE,
        APVOLUME=data.APVOLUME,
        GENOTYPE=data.GENOTYPE
    )
    return result

@app.post("/image")
async def predict_image_route(file: UploadFile = File(...)):

    # 1. Read uploaded file bytes
    img_bytes = await file.read()

    # 2. Convert bytes → PIL Image
    try:
        img = Image.open(io.BytesIO(img_bytes))
        img = img.convert("RGB")  # ensures correct mode + forces load
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image file uploaded.")

    # 3. Pass PIL image to your prediction function
    result = predict_image(img)

    return result

@app.post("/extract-report")
async def extract_report(file: UploadFile = File(...)):
    bytes_data = await file.read()
    result = extractor.extract_from_file(bytes_data)
    return result

@app.post("/base")
async def predict(patient_data: dict = Body(...)):
    patient = sample_patient.copy()

    # Override only what user sends
    for key, value in patient_data.items():
        if key in patient:
            try:
                patient[key] = float(value) if '.' in str(value) else int(value)
            except:
                patient[key] = value

    prediction = predict_alzheimer(patient)

    return {
        "input_used": patient,
        "prediction": prediction
    }


# ── Pydantic model for LSTM visits ────────────────────────────────────────
class VisitRecord(BaseModel):
    visit_month: int
    entry_age: float
    CDGLOBAL: float
    MMSCORE: float
    TOTSCORE: float

class LSTMPredictRequest(BaseModel):
    visits: List[VisitRecord]

@app.post("/lstm-predict")
async def lstm_predict(req: LSTMPredictRequest):
    """
    Predict next-visit Alzheimer's diagnosis from longitudinal clinical data.
    Expects 2-3 past visit records with clinical scores.
    Uses a trained Bidirectional LSTM model.
    """
    if len(req.visits) < 1 or len(req.visits) > 3:
        raise HTTPException(
            status_code=400,
            detail="Please provide between 1 and 3 visit records."
        )

    visits_data = [v.model_dump() for v in req.visits]
    result = predict_diagnosis(visits_data)
    return result