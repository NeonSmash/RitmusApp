from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import shutil
import time
import warnings
from collections import defaultdict, deque
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal

import httpx
import pytesseract
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

APP_ROOT = Path(__file__).resolve().parents[1]
INDEX_FILE = APP_ROOT / "index.html"
LOGGER = logging.getLogger("ritmus.api")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
GROQ_TEXT_MODEL = os.getenv("GROQ_TEXT_MODEL", "openai/gpt-oss-120b").strip()
OCR_SPACE_API_KEY = os.getenv("OCR_SPACE_API_KEY", "").strip()
OCR_SPACE_ENGINE = os.getenv("OCR_SPACE_ENGINE", "3").strip()

MAX_UPLOAD_BYTES = int(os.getenv("RITMUS_MAX_UPLOAD_MB", "8")) * 1024 * 1024
PER_MINUTE_LIMIT = int(os.getenv("RITMUS_PER_MINUTE_LIMIT", "3"))
IP_DAILY_LIMIT = int(os.getenv("RITMUS_IP_DAILY_LIMIT", "10"))
GLOBAL_DAILY_LIMIT = int(os.getenv("RITMUS_GLOBAL_DAILY_LIMIT", "40"))

Image.MAX_IMAGE_PIXELS = 24_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)


class CalorieRange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    minimum: int | None = Field(default=None, ge=0, le=10000)
    maximum: int | None = Field(default=None, ge=0, le=10000)


class FoodAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")
    food_name: str = Field(min_length=1, max_length=140)
    portion_g: float | None = Field(default=None, ge=0, le=5000)
    calories_kcal: float | None = Field(default=None, ge=0, le=10000)
    protein_g: float | None = Field(default=None, ge=0, le=1000)
    carbs_g: float | None = Field(default=None, ge=0, le=1000)
    fat_g: float | None = Field(default=None, ge=0, le=1000)
    ingredients: list[str] = Field(default_factory=list, max_length=30)
    confidence: Literal["low", "medium", "high"] = "medium"
    calorie_range_kcal: CalorieRange | None = None
    assumptions: list[str] = Field(default_factory=list, max_length=12)


class ReceiptItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1, max_length=180)
    quantity: str | None = Field(default=None, max_length=40)
    unit: str | None = Field(default=None, max_length=20)
    price_huf: int | None = Field(default=None, ge=-100_000_000, le=100_000_000)


class ReceiptAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")
    store: str | None = Field(default=None, max_length=120)
    date: str | None = Field(default=None, max_length=20)
    total_huf: int | None = Field(default=None, ge=0, le=100_000_000)
    items: list[ReceiptItem] = Field(default_factory=list, max_length=300)
    confidence: Literal["low", "medium", "high"] = "medium"
    notes: str | None = Field(default=None, max_length=500)


class InMemoryRateLimiter:
    """Small per-process limiter intended for a single-worker hobby deployment."""

    def __init__(self) -> None:
        self.minute_calls: dict[str, deque[float]] = defaultdict(deque)
        self.daily_calls: dict[tuple[str, str], int] = defaultdict(int)
        self.global_daily_calls: dict[str, int] = defaultdict(int)

    def check(self, request: Request) -> None:
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        day = datetime.now(timezone.utc).date().isoformat()
        calls = self.minute_calls[client_ip]
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= PER_MINUTE_LIMIT:
            raise HTTPException(status_code=429, detail="Túl sok elemzési kérés. Próbáld újra egy perc múlva.")
        if self.daily_calls[(day, client_ip)] >= IP_DAILY_LIMIT:
            raise HTTPException(status_code=429, detail="Elérted a napi képelemzési limitet ezen a hálózaton.")
        if self.global_daily_calls[day] >= GLOBAL_DAILY_LIMIT:
            raise HTTPException(status_code=429, detail="A Ritmus napi képelemzési kerete elfogyott. Próbáld újra holnap.")
        calls.append(now)
        self.daily_calls[(day, client_ip)] += 1
        self.global_daily_calls[day] += 1


rate_limiter = InMemoryRateLimiter()
analysis_semaphore = asyncio.Semaphore(max(1, int(os.getenv("RITMUS_MAX_CONCURRENT_ANALYSES", "2"))))

app = FastAPI(title="Ritmus App API", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "food_analysis_ready": bool(GROQ_API_KEY),
        "receipt_ocr_ready": bool(OCR_SPACE_API_KEY) or bool(shutil.which("tesseract")),
        "receipt_parser_ready": bool(GROQ_API_KEY),
        "ocr_provider": "ocr.space" if OCR_SPACE_API_KEY else ("tesseract" if shutil.which("tesseract") else None),
    }


@app.get("/", response_class=HTMLResponse)
async def home():
    if not INDEX_FILE.is_file():
        raise HTTPException(status_code=503, detail="A Ritmus App felületi fájlja nem található a szerveren.")
    return HTMLResponse(INDEX_FILE.read_text(encoding="utf-8"))


@app.get("/index.html", response_class=HTMLResponse)
async def index_html():
    return await home()


async def read_and_normalize_image(upload: UploadFile) -> tuple[bytes, Image.Image]:
    if not upload.content_type or not upload.content_type.lower().startswith("image/"):
        raise HTTPException(status_code=415, detail="Csak képfájl tölthető fel.")
    if upload.size is not None and upload.size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"A kép legfeljebb {MAX_UPLOAD_BYTES // (1024 * 1024)} MB lehet.")
    raw = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"A kép legfeljebb {MAX_UPLOAD_BYTES // (1024 * 1024)} MB lehet.")
    try:
        source = Image.open(BytesIO(raw))
        source.verify()
        image = Image.open(BytesIO(raw))
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((2200, 2200))
        out = BytesIO()
        image.save(out, format="JPEG", quality=88, optimize=True)
        return out.getvalue(), image
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(status_code=415, detail="A kép nem olvasható. Használj JPG, PNG vagy WebP formátumot.")


def compact_jpeg_for_ocr(image: Image.Image) -> bytes:
    """OCR.space free tier has a 1 MB input limit."""
    for edge, quality in ((1800, 84), (1500, 80), (1200, 76), (1000, 70), (850, 65)):
        candidate = image.copy()
        candidate.thumbnail((edge, edge))
        out = BytesIO()
        candidate.save(out, format="JPEG", quality=quality, optimize=True)
        data = out.getvalue()
        if len(data) <= 950 * 1024:
            return data
    raise HTTPException(status_code=413, detail="A blokkfotó nem tömöríthető az OCR ingyenes 1 MB-os fájlkorlátja alá.")


def extract_json_object(text: str) -> dict:
    cleaned = (text or "").strip()
    fence = re.escape(chr(96) * 3)
    cleaned = re.sub(r"^" + fence + r"(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*" + fence + r"$", "", cleaned)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise HTTPException(status_code=502, detail="Az AI nem adott értelmezhető strukturált választ.")
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError:
            raise HTTPException(status_code=502, detail="Az AI válasza nem érvényes JSON.")
    if not isinstance(value, dict):
        raise HTTPException(status_code=502, detail="Az AI válaszának JSON-objektumnak kell lennie.")
    return value


async def groq_json_completion(model: str, messages: list[dict], *, max_tokens: int = 1400) -> dict:
    if not GROQ_API_KEY:
        raise HTTPException(status_code=503, detail="A Groq API-kulcs nincs beállítva a VPS-en.")
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "max_completion_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(75.0, connect=10.0)) as client:
            response = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json=payload,
            )
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="A Groq elemzése túllépte az időkorlátot. Próbáld újra.")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="A Ritmus nem tudta elérni a Groq szolgáltatást.")
    if response.status_code == 429:
        raise HTTPException(status_code=503, detail="A Groq aktuális használati kerete elfogyott. Próbáld újra később.")
    if response.status_code in (401, 403):
        LOGGER.error("Groq authentication/permission error: %s", response.status_code)
        raise HTTPException(status_code=503, detail="A Groq-kulcs érvénytelen vagy nincs hozzáférése a kiválasztott modellhez.")
    if response.status_code >= 500:
        raise HTTPException(status_code=502, detail="A Groq szolgáltatás átmenetileg nem elérhető.")
    if response.status_code >= 400:
        LOGGER.warning("Groq rejected a request with HTTP %s", response.status_code)
        raise HTTPException(status_code=502, detail="A Groq elutasította az elemzési kérést. Ellenőrizd a modell elérhetőségét.")
    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(status_code=502, detail="A Groq válasza hiányos vagy nem értelmezhető.")
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return extract_json_object(str(content))


def normalize_food_payload(raw: dict) -> dict:
    data = dict(raw)
    aliases = {
        "food_name": ("name", "dish", "dish_name"),
        "portion_g": ("estimated_portion_g", "portion"),
        "calories_kcal": ("kcal", "calories"),
        "protein_g": ("protein",),
        "carbs_g": ("carbohydrates_g", "carbs", "carbohydrates"),
        "fat_g": ("fat",),
    }
    for target, sources in aliases.items():
        if target not in data:
            for source in sources:
                if source in data:
                    data[target] = data[source]
                    break
    if isinstance(data.get("calorie_range_kcal"), dict):
        value = dict(data["calorie_range_kcal"])
        if "minimum" not in value and "min" in value:
            value["minimum"] = value["min"]
        if "maximum" not in value and "max" in value:
            value["maximum"] = value["max"]
        data["calorie_range_kcal"] = value
    return data


def normalize_receipt_payload(raw: dict) -> dict:
    data = dict(raw)
    if "total_huf" not in data:
        data["total_huf"] = data.get("total", data.get("grand_total"))
    items = data.get("items") or []
    normalized_items = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        if "price_huf" not in entry:
            entry["price_huf"] = entry.get("line_total_huf", entry.get("price", entry.get("total")))
        if "quantity" not in entry:
            entry["quantity"] = entry.get("qty", entry.get("amount"))
        normalized_items.append(entry)
    data["items"] = normalized_items
    return data


async def run_ocr_space(jpeg_data: bytes, engine: str) -> str:
    if not OCR_SPACE_API_KEY:
        raise RuntimeError("OCR_SPACE_API_KEY is not configured")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            response = await client.post(
                "https://api.ocr.space/Parse/Image",
                headers={"apikey": OCR_SPACE_API_KEY},
                data={
                    "language": "auto",
                    "isTable": "true",
                    "detectOrientation": "true",
                    "scale": "true",
                    "OCREngine": engine,
                },
                files={"file": ("ritmus-receipt.jpg", jpeg_data, "image/jpeg")},
            )
    except httpx.HTTPError as exc:
        raise RuntimeError("OCR.space connection failed") from exc
    if response.status_code == 429:
        raise RuntimeError("OCR.space rate limit reached")
    if response.status_code >= 400:
        raise RuntimeError(f"OCR.space HTTP {response.status_code}")
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("OCR.space returned invalid JSON") from exc
    if result.get("IsErroredOnProcessing"):
        raise RuntimeError("OCR.space could not process the receipt")
    parsed = result.get("ParsedResults") or []
    text = "\n".join(str(page.get("ParsedText") or "") for page in parsed if isinstance(page, dict)).strip()
    if not text:
        raise RuntimeError("OCR.space returned no text")
    return text


def run_tesseract(image: Image.Image) -> str:
    if not shutil.which("tesseract"):
        raise RuntimeError("Tesseract is not installed")
    try:
        text = pytesseract.image_to_string(image, lang="hun+eng", config="--oem 1 --psm 6")
    except Exception as exc:
        raise RuntimeError("Tesseract could not process the receipt") from exc
    if not text.strip():
        raise RuntimeError("Tesseract returned no text")
    return text.strip()


async def extract_receipt_text(jpeg_data: bytes, image: Image.Image) -> tuple[str, str]:
    if OCR_SPACE_API_KEY:
        primary_engine = OCR_SPACE_ENGINE if OCR_SPACE_ENGINE in {"2", "3"} else "3"
        try:
            text = await run_ocr_space(jpeg_data, primary_engine)
            return text, f"ocr.space-engine-{primary_engine}"
        except RuntimeError as exc:
            LOGGER.warning("OCR.space engine %s failed; trying fallback: %s", primary_engine, str(exc))
            if primary_engine == "3":
                try:
                    text = await run_ocr_space(jpeg_data, "2")
                    return text, "ocr.space-engine-2-fallback"
                except RuntimeError as fallback_exc:
                    LOGGER.warning("OCR.space engine 2 fallback failed: %s", str(fallback_exc))
    try:
        return await asyncio.to_thread(run_tesseract, image), "tesseract-hun+eng"
    except RuntimeError:
        if OCR_SPACE_API_KEY:
            raise HTTPException(status_code=502, detail="Az OCR.space és a helyi Tesseract sem tudta feldolgozni a blokkot.")
        raise HTTPException(status_code=503, detail="Nincs OCR-szolgáltatás beállítva. Adj meg OCR_SPACE_API_KEY értéket, vagy telepítsd a Tesseract OCR-t a VPS-re.")


@app.post("/api/analyze/food")
async def analyze_food(request: Request, file: UploadFile = File(...)):
    rate_limiter.check(request)
    if not GROQ_API_KEY:
        raise HTTPException(status_code=503, detail="Az ételfelismeréshez a Groq API-kulcsot be kell állítani a VPS-en.")
    jpeg_data, _ = await read_and_normalize_image(file)
    image_data = base64.b64encode(jpeg_data).decode("ascii")
    prompt = (
        "A feladatod egy ételfotó táplálkozási becslése. Magyarul válaszolj, kizárólag JSON-objektumként. "
        "Csak a képen látható információból indulj ki. Ne állítsd, hogy a mennyiség vagy a tápérték pontos. "
        "Becsüld meg a teljes, látható adag tömegét grammban és a teljes adag energiáját, fehérjéjét, "
        "szénhidrátját és zsírját. Ha több étel van a tányéron, az egész látható étkezés összesített értékét add meg. "
        "Ne találj ki rejtett olajat, cukrot, szószt vagy összetevőt; a bizonytalan feltevéseket sorold fel. "
        "Ha a kép alapján nem lehet felelősen becsülni, a bizonytalan mezőket null értékkel add vissza és alacsony "
        "bizonyosságot jelölj. A calories_kcal érték a teljes látható adag becslése legyen, ne 100 grammra szóló érték. "
        "JSON séma: {food_name:string, portion_g:number|null, calories_kcal:number|null, "
        "protein_g:number|null, carbs_g:number|null, fat_g:number|null, ingredients:string[], "
        "confidence:'low'|'medium'|'high', calorie_range_kcal:{minimum:number|null,maximum:number|null}|null, "
        "assumptions:string[]}."
    )
    messages = [
        {"role": "system", "content": "Te egy óvatos, magyar nyelvű étel- és tápértékbecslő asszisztens vagy. Nem adsz orvosi tanácsot."},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_data}"}},
            ],
        },
    ]
    async with analysis_semaphore:
        raw = await groq_json_completion(GROQ_VISION_MODEL, messages, max_tokens=1300)
    try:
        analysis = FoodAnalysis.model_validate(normalize_food_payload(raw))
    except ValidationError:
        LOGGER.warning("Groq food response did not match the expected schema")
        raise HTTPException(status_code=502, detail="Az AI válasza nem tartalmazott használható tápértékadatokat. Próbálj másik fotót.")
    return {"analysis": analysis.model_dump(mode="json"), "provider": "groq", "model": GROQ_VISION_MODEL}


@app.post("/api/analyze/receipt")
async def analyze_receipt(request: Request, file: UploadFile = File(...)):
    rate_limiter.check(request)
    if not GROQ_API_KEY:
        raise HTTPException(status_code=503, detail="A blokkadatok értelmezéséhez a Groq API-kulcsot be kell állítani a VPS-en.")
    _, image = await read_and_normalize_image(file)
    ocr_image = compact_jpeg_for_ocr(image)
    async with analysis_semaphore:
        ocr_text, ocr_provider = await extract_receipt_text(ocr_image, image)
        prompt = (
            "Egy magyarországi bolti pénztárblokk OCR-szövegét kapod. Alakítsd strukturált JSON-adattá. "
            "Kizárólag a szövegben szereplő adatokat használd, hiányzó adatot ne találj ki. "
            "A végösszeg a fizetendő végösszeg legyen, ne a részösszeg; ha nem egyértelmű, total_huf legyen null. "
            "A termékeknél az adott sor végösszegét használd, ne az egységárat. A kedvezmény lehet negatív tétel. "
            "A dátumot YYYY-MM-DD formára alakítsd, ha felismerhető. A pénzösszegeket egész HUF számként add meg, "
            "elválasztó szóköz és pénznemjel nélkül. Ha egy tétel összege nem olvasható, price_huf legyen null. "
            "JSON séma: {store:string|null, date:string|null, total_huf:integer|null, "
            "items:[{name:string, quantity:string|null, unit:string|null, price_huf:integer|null}], "
            "confidence:'low'|'medium'|'high', notes:string|null}. "
            "A confidence a blokk teljes olvashatóságát és az adatok bizonyosságát jelezze."
            "\n\nOCR-SZÖVEG:\n" + ocr_text[:18000]
        )
        raw = await groq_json_completion(
            GROQ_TEXT_MODEL,
            [
                {"role": "system", "content": "Te pontos magyar nyelvű blokkadat-kinyerő vagy. Ne találj ki hiányzó adatokat."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=1800,
        )
    try:
        analysis = ReceiptAnalysis.model_validate(normalize_receipt_payload(raw))
    except ValidationError:
        LOGGER.warning("Groq receipt response did not match the expected schema")
        raise HTTPException(status_code=502, detail="A blokk szövegét sikerült beolvasni, de az AI nem tudta megbízhatóan strukturálni. Rögzítsd kézzel az adatokat.")
    return {
        "analysis": analysis.model_dump(mode="json"),
        "ocr_provider": ocr_provider,
        "parser_provider": "groq",
        "model": GROQ_TEXT_MODEL,
    }


@app.exception_handler(HTTPException)
async def ritmus_http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)
