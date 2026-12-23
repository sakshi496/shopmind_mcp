"""
backend/api/imports.py  --  ShopMind AI

CSV product import.
"""

import psycopg
from fastapi import APIRouter, Depends, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from backend.api.auth import require_admin
from backend.database.connection import get_db
from backend.exceptions import PayloadTooLargeError, UnsupportedFileError
from backend.schemas.product import ImportResult
from backend.services import import_service

router = APIRouter(prefix="/imports", tags=["Product import"], dependencies=[Depends(require_admin)])


@router.post(
    "/products",
    response_model=ImportResult,
    summary="Import products from a CSV file",
    description=(
        "Upload a CSV with the columns product_id, sku, product_name, brand, category, "
        "description, price, stock_quantity and optionally specifications (JSON), image_url, "
        "is_active. Valid rows are saved together; invalid rows are listed in the report. "
        "Products are matched by product_id, so importing the same file again updates "
        "instead of duplicating. HTTP 200 means at least one row was saved; "
        "HTTP 422 means nothing was saved."
    ),
    responses={422: {"model": ImportResult, "description": "No row could be imported"}},
)
def import_products(file: UploadFile, conn: psycopg.Connection = Depends(get_db)):
    file_name = file.filename or "upload.csv"
    if not file_name.lower().endswith(".csv"):
        raise UnsupportedFileError("Please upload a .csv file.")

    content = file.file.read(import_service.MAX_FILE_BYTES + 1)
    if len(content) > import_service.MAX_FILE_BYTES:
        raise PayloadTooLargeError(
            f"The file is larger than {import_service.MAX_FILE_BYTES // (1024 * 1024)} MB."
        )

    result = import_service.import_products(conn, file_name, content)
    if result.status == "failed":
        return JSONResponse(status_code=422, content=jsonable_encoder(result))
    return result
