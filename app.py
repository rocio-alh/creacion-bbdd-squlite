# app.py
from fastapi import FastAPI, Query, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pathlib import Path
from typing import Optional, List
import sqlite3
import pandas as pd
import io

# ⚠️ Ruta a tu BD (ajustada a lo que has usado)
DB_PATH = Path(r"C:\Users\rocio.alonso\Desktop\busqueda por campos excel\bases de datos\data enviados.sqlite")

# Columnas permitidas para ORDER BY
ORDERABLE = {
    "libro","hoja","anio","referencia","concepto",
    "pvp_und","dto","pva_u","pva_t","margen","p_u","p_t"
}

app = FastAPI(title="Presupuestos API", version="1.0")

# Servir frontend estático
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def root():
    return FileResponse("static/index.html")

def get_conn_ro() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise HTTPException(500, f"No existe la base de datos en {DB_PATH}")
    uri = f"file:{DB_PATH.as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True, check_same_thread=False)

def build_where(concepto: str, referencia: str,
                anios: Optional[List[int]], libros: Optional[List[str]], hojas: Optional[List[str]]):
    where, params = [], []
    if concepto:
        where.append("concepto LIKE ?"); params.append(f"%{concepto}%")
    if referencia:
        where.append("referencia LIKE ?"); params.append(f"%{referencia}%")
    if anios:
        where.append(f"anio IN ({','.join('?'*len(anios))})"); params += anios
    if libros:
        where.append(f"libro IN ({','.join('?'*len(libros))})"); params += libros
    if hojas:
        where.append(f"hoja IN ({','.join('?'*len(hojas))})"); params += hojas
    return ("WHERE " + " AND ".join(where)) if where else "", params

@app.get("/api/options")
def options():
    with get_conn_ro() as conn:
        libros = pd.read_sql_query("SELECT DISTINCT libro FROM v_presupuestos ORDER BY libro;", conn)["libro"].dropna().tolist()
        hojas  = pd.read_sql_query("SELECT DISTINCT hoja  FROM v_presupuestos ORDER BY hoja;",  conn)["hoja"].dropna().tolist()
        anios  = pd.read_sql_query("SELECT DISTINCT anio  FROM v_presupuestos ORDER BY anio;",  conn)["anio"].dropna().astype(int).tolist()
    return {"libros": libros, "hojas": hojas, "anios": anios}

@app.get("/api/search")
def search(
    concepto: str = "",
    referencia: str = "",
    anios: Optional[List[int]] = Query(None),
    libros: Optional[List[str]] = Query(None),
    hojas: Optional[List[str]] = Query(None),
    order_by: str = "concepto",
    asc: bool = True,
    page: int = 1,
    page_size: int = 200,
):
    if order_by not in ORDERABLE:
        raise HTTPException(400, f"order_by no permitido: {order_by}")
    page = max(page, 1)
    page_size = min(max(page_size, 1), 2000)
    offset = (page - 1) * page_size

    where_sql, params = build_where(concepto.strip(), referencia.strip(), anios, libros, hojas)
    base_sql = f"FROM v_presupuestos {where_sql}"
    order_sql = f"ORDER BY {order_by} {'ASC' if asc else 'DESC'}"

    with get_conn_ro() as conn:
        total = int(pd.read_sql_query(f"SELECT COUNT(*) n {base_sql};", conn, params=params)["n"][0])
        rows = pd.read_sql_query(
            f"""SELECT libro, hoja, anio, referencia, concepto, pvp_und, dto, pva_u, pva_t, margen, p_u, p_t
                {base_sql} {order_sql} LIMIT ? OFFSET ?;""",
            conn, params=params + [page_size, offset]
        ).to_dict(orient="records")

    return {"total": total, "page": page, "page_size": page_size, "rows": rows}

@app.get("/api/export")
def export_csv(
    concepto: str = "",
    referencia: str = "",
    anios: Optional[List[int]] = Query(None),
    libros: Optional[List[str]] = Query(None),
    hojas: Optional[List[str]] = Query(None),
    order_by: str = "concepto",
    asc: bool = True,
    limit: int = 100000
):
    if order_by not in ORDERABLE:
        raise HTTPException(400, f"order_by no permitido: {order_by}")
    limit = min(max(limit, 1), 200000)

    where_sql, params = build_where(concepto.strip(), referencia.strip(), anios, libros, hojas)
    order_sql = f"ORDER BY {order_by} {'ASC' if asc else 'DESC'}"

    with get_conn_ro() as conn:
        df = pd.read_sql_query(
            f"""SELECT libro, hoja, anio, referencia, concepto, pvp_und, dto, pva_u, pva_t, margen, p_u, p_t
                FROM v_presupuestos {where_sql} {order_sql} LIMIT ?;""",
            conn, params=params + [limit]
        )

    buf = io.StringIO()
    df.to_csv(buf, index=False, encoding="utf-8-sig")
    buf.seek(0)
    return StreamingResponse(buf, media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=export.csv"})

