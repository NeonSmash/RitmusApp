from PIL import Image
import pytest
from pydantic import ValidationError

from backend.app import (
    FoodAnalysis,
    ReceiptAnalysis,
    compact_jpeg_for_ocr,
    extract_json_object,
    normalize_food_payload,
    normalize_receipt_payload,
)


def test_extract_json_object_accepts_plain_json():
    assert extract_json_object('{"ok": true, "count": 2}') == {"ok": True, "count": 2}


def test_extract_json_object_accepts_markdown_fence():
    fence = chr(96) * 3
    wrapped = fence + 'json\n{"store": "Teszt"}\n' + fence
    assert extract_json_object(wrapped) == {"store": "Teszt"}


def test_normalize_food_aliases():
    result = normalize_food_payload({
        "name": "Csirkés rizs",
        "kcal": 520,
        "protein": 38,
        "carbs": 62,
        "fat": 12,
        "portion": 420,
    })
    parsed = FoodAnalysis.model_validate(result)
    assert parsed.food_name == "Csirkés rizs"
    assert parsed.calories_kcal == 520
    assert parsed.portion_g == 420


def test_normalize_receipt_aliases_and_discount_line():
    raw = normalize_receipt_payload({
        "store": "Teszt ABC",
        "total": 2450,
        "items": [
            {"name": "Kenyér", "qty": "1", "unit": "db", "price": 2650},
            {"name": "Akció", "price": -200},
        ],
    })
    parsed = ReceiptAnalysis.model_validate(raw)
    assert parsed.total_huf == 2450
    assert parsed.items[0].quantity == "1"
    assert parsed.items[1].price_huf == -200


def test_food_rejects_negative_calories():
    with pytest.raises(ValidationError):
        FoodAnalysis.model_validate({"food_name": "Teszt", "calories_kcal": -5})


def test_ocr_jpeg_is_under_free_upload_limit():
    image = Image.new("RGB", (2400, 1600), "white")
    data = compact_jpeg_for_ocr(image)
    assert data.startswith(bytes([255, 216]))
    assert len(data) <= 950 * 1024
