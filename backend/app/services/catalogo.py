"""
catalogo.py — Que un producto o una categoría no estén dos veces con otra forma.

Comparar siempre con estas funciones (formularios, importación y panel): «ASUS X515» y
«asus  x-515» son el mismo producto; «notebooks » y «Notebooks», la misma categoría.
"""
import re
import unicodedata

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models


def clave(texto) -> str:
    """El texto sin mayúsculas, tildes, guiones ni espacios de más. Conserva las letras de cualquier idioma."""
    t = unicodedata.normalize("NFKD", str(texto or ""))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[_\-.:#]+", " ", t).split()) or " ".join(t.split())


def clave_producto(marca, modelo) -> str:
    return f"{clave(marca)}|{clave(modelo)}"


def nombre_producto(p: models.Producto) -> str:
    return f"{p.marca or ''} {p.modelo or ''}".strip()


def exigir_producto_unico(db: Session, marca, modelo, excepto_id: int = None) -> None:
    buscada = clave_producto(marca, modelo)
    P = models.Producto
    for p in db.query(P.id, P.marca, P.modelo).all():
        if p.id != excepto_id and clave_producto(p.marca, p.modelo) == buscada:
            raise HTTPException(status_code=400, detail=f"Ya existe el producto {p.marca} {p.modelo}")


def formas_de_categoria(db: Session, tabla) -> dict:
    """clave → la forma ya usada en esa tabla (si hay varias, la que más)."""
    formas = {}
    for texto, _ in (db.query(tabla.categoria, func.count(tabla.id)).filter(tabla.categoria.isnot(None))
                     .group_by(tabla.categoria).order_by(func.count(tabla.id).desc(), tabla.categoria).all()):
        formas.setdefault(clave(texto), texto)
    return formas


def categoria(db: Session, tabla, texto, obj=None):
    """La categoría a guardar. Una igual a otra salvo mayúsculas, tildes o espacios toma la forma que
    ya existe. Al editar `obj`, corregir la forma de la que ya tenía la corrige en todos los de la tabla:
    si no, el error de tipeo del primero quedaría fijo."""
    limpio = " ".join(str(texto or "").split())
    if not limpio:
        return texto
    if obj is not None and clave(obj.categoria) == clave(limpio):
        if obj.categoria != limpio:
            for otro in db.query(tabla).filter(tabla.categoria.isnot(None), tabla.categoria != limpio).all():
                if clave(otro.categoria) == clave(limpio):
                    otro.categoria = limpio
        return limpio
    return formas_de_categoria(db, tabla).get(clave(limpio), limpio)
