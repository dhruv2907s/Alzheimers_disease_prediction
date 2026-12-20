from fastapi import FastAPI, UploadFile, File, HTTPException, Body
from .models.input import PatientInput
from PIL import Image
import io
import os
from typing import List
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware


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
def predict_allele(data: PatientInput):
    from ml.alele_model.final_run import predict_patient_risk

    return predict_patient_risk(
        ABETA=data.ABETA,
        TAU=data.TAU,
        MMSE=data.MMSE,
        APVOLUME=data.APVOLUME,
        GENOTYPE=data.GENOTYPE,
    )


@app.post("/image")
async def predict_image_route(file: UploadFile = File(...)):
    from ml.image_model.final_run import predict_image

    img_bytes = await file.read()
    try:
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image file uploaded.")

    return predict_image(img)


@app.post("/extract-report")
async def extract_report(file: UploadFile = File(...)):
    from ml.ocr.final_run import MedicalBloodReportExtractor

    extractor = MedicalBloodReportExtractor()
    bytes_data = await file.read()
    return extractor.extract_from_file(bytes_data)


@app.post("/base")
async def predict_base(patient_data: dict = Body(...)):
    from ml.base_model.using_model import predict_alzheimer, sample_patient

    patient = sample_patient.copy()
    for key, value in patient_data.items():
        if key in patient:
            try:
                patient[key] = float(value) if "." in str(value) else int(value)
            except Exception:
                patient[key] = value

    prediction = predict_alzheimer(patient)
    return {
        "input_used": patient,
        "prediction": prediction,
    }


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
    Expects 1-3 past visit records with clinical scores.
    Uses a trained Bidirectional LSTM model.
    """
    if len(req.visits) < 1 or len(req.visits) > 3:
        raise HTTPException(
            status_code=400,
            detail="Please provide between 1 and 3 visit records.",
        )

    from ml.lstm_model.predict import predict_diagnosis

    visits_data = [v.model_dump() for v in req.visits]
    return predict_diagnosis(visits_data)
