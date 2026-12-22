"""
backend/api/products.py  --  ShopMind AI

Product endpoints. All are open (no login or key). All logic lives in
services/product_service.py.

{id} accepts either the database UUID or the product_code, for example
/products/PRD-001.
"""

from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Query

from backend.database.connection import get_db
from backend.schemas.product import (
    DeleteResult,
    ProductCreate,
    ProductFilters,
    ProductList,
    ProductOut,
    ProductUpdate,
)
from backend.services import product_service

router = APIRouter(prefix="/products", tags=["Products"])


@router.get(
    "",
    response_model=ProductList,
    summary="Search and filter products",
    description="Hidden products are left out unless include_inactive=true.",
)
def list_products(
    filters: Annotated[ProductFilters, Query()],
    conn: psycopg.Connection = Depends(get_db),
):
    return product_service.list_products(conn, filters)


@router.get("/{id}", response_model=ProductOut, summary="Get one product (by UUID or product_code)")
def get_product(
    id: str,
    include_inactive: bool = Query(False, description="true = also return the product if it is hidden"),
    conn: psycopg.Connection = Depends(get_db),
):
    return product_service.get_product(conn, id, include_inactive=include_inactive)


@router.post("", response_model=ProductOut, status_code=201, summary="Add a product")
def create_product(data: ProductCreate, conn: psycopg.Connection = Depends(get_db)):
    return product_service.create_product(conn, data)


@router.put("/{id}", response_model=ProductOut, summary="Update a product")
def update_product(id: str, data: ProductUpdate, conn: psycopg.Connection = Depends(get_db)):
    return product_service.update_product(conn, id, data)


@router.delete("/{id}", response_model=DeleteResult, summary="Delete a product")
def delete_product(
    id: str,
    permanent: bool = Query(False, description="false = hide the product (can be reactivated); true = remove it for good"),
    conn: psycopg.Connection = Depends(get_db),
):
    return product_service.delete_product(conn, id, permanent)
