#!/usr/bin/env python3
"""
sync_arkino.py — Sincroniza el sitio de Mexperimenta/Arkino con los datos
reales de Airtable y los videos publicados en Internet Archive.

Uso:
    export AIRTABLE_TOKEN="pat..."
    python3 sync_arkino.py

Qué hace, en orden:
  1. Lee las 3 tablas de la base "ARKINO Revisión" (Vocabulario Controlado,
     Trailers, Gral. Treegan) vía la API de Airtable.
  2. Corrige el problema de BOM en nombres de campo (visto en Gral. Treegan).
  3. Filtra: solo pasan al sitio los registros con `publicado = true`.
  4. Cruza cada `dc:identifier` contra el catálogo real de
     @arkino_archivo_abierto en Internet Archive, para saber qué piezas
     tienen video disponible.
  5. Marca como `sensitive` cualquier pieza con el tag oficial "Erótico"
     en `dc:type` (más una red de seguridad manual documentada abajo).
  6. Regenera avances-cinematograficos.html, gral-treegan.html y
     pieza.html con los datos frescos.

Pensado para correr sin supervisión desde un GitHub Action (ver
.github/workflows/sync-airtable.yml en este mismo entrega).
"""

import os
import sys
import json
import re
import urllib.request
import urllib.error
import urllib.parse

BASE_ID = "app5g5osDdgSJeUKg"
TABLES = {
    "Vocabulario Controlado": "tbllHFNsIDREcSzdV",
    "Trailers": "tblSz21Ki0wmif4nV",
    "Gral. Treegan": "tblEn8x8PBhdJhlF2",
    "ULTRAcinema": "tbl5KzXJEbhhraGTh",
    "Archivos X": "tblziyTQqfcIl3wax",
}
IA_UPLOADER = "arkino.archivoabierto@gmail.com"

# Piezas con evidencia clara de contenido explícito en su propia descripción
# pero sin el tag oficial "Erótico" -- hueco de catalogación real, ya
# reportado a Arkino. Quitar de aquí en cuanto lo corrijan en el origen.
MANUAL_SAFETY_NET = {"GT-010"}

OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def airtable_get(url, token):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        print(f"ERROR HTTP {e.code} en {url}\n{body}", file=sys.stderr)
        raise


def fetch_table(table_id, token):
    """Trae todos los registros de una tabla, paginando si hace falta."""
    records = []
    offset = None
    while True:
        url = f"https://api.airtable.com/v0/{BASE_ID}/{table_id}?pageSize=100"
        if offset:
            url += f"&offset={offset}"
        data = airtable_get(url, token)
        records.extend(data.get("records", []))
        offset = data.get("offset")
        if not offset:
            break
    return records


def clean_fields(fields):
    """Quita el BOM (\\ufeff) que aparece pegado a algunos nombres de campo."""
    return {k.lstrip("\ufeff").strip(): v for k, v in fields.items()}


def field_text(v):
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return v if v is not None else ""


def fetch_ia_identifiers():
    """Lista completa de identificadores ya subidos por Arkino a Internet Archive."""
    url = (
        "https://archive.org/advancedsearch.php?q=uploader:%22"
        + urllib.parse.quote(IA_UPLOADER)
        + "%22&fl[]=identifier&rows=500&output=json"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    return [d["identifier"] for d in data.get("response", {}).get("docs", [])]


def parse_relation(value):
    """Saca el id de Internet Archive del campo dc:relation_archive.
    Acepta: <iframe src=".../embed/ID">, URL /details/ID o /embed/ID, o el id suelto."""
    if not value:
        return None
    v = str(value).strip()
    m = re.search(r"archive\.org/(?:embed|details|download)/([A-Za-z0-9._-]+)", v)
    if m:
        return m.group(1).lower()
    if re.fullmatch(r"[A-Za-z0-9._-]+", v):
        return v.lower()
    return None


def find_archive_match(dc_identifier, ia_ids):
    if not dc_identifier:
        return None
    key = dc_identifier.strip().lower()
    if key in ia_ids:
        return key
    candidates = sorted([i for i in ia_ids if i.startswith(key)], key=len)
    return candidates[0] if candidates else None


def load_overrides():
    """Enlaces de video puestos a mano desde admin.html (contenido.json -> videos)."""
    try:
        with open(os.path.join(OUT_DIR, "contenido.json"), encoding="utf-8") as fh:
            vids = json.load(fh).get("videos", {})
        return {k.strip(): parse_relation(v) for k, v in vids.items() if parse_relation(v)}
    except Exception:
        return {}


def process_table(records, coll_name, ia_ids):
    overrides = load_overrides()
    out = []
    for r in records:
        f = clean_fields(r["fields"])
        if not f.get("publicado"):
            continue
        dc_id = f.get("dc:identifier", "")
        dctype = f.get("dc:type")
        types = dctype if isinstance(dctype, list) else ([dctype] if dctype else [])
        out.append({
            "id": r["id"],
            "idn": dc_id,
            "title": f.get("dc:title") or f.get("dc:title_es") or "(sin título)",
            "title_es": f.get("dc:title_es", ""),
            "year": str(f.get("dc:date", "")) or "",
            "creator": field_text(f.get("dc:creator")),
            "desc": f.get("dc:description", ""),
            "fmt": f.get("dc:format", ""),
            "medium": f.get("dc:medium", ""),
            "genre": field_text(f.get("dc:genre")),
            "type": types,
            "tags": [t.strip() for t in field_text(f.get("dc:subject")).split(",") if t.strip()],
            "lang": field_text(f.get("dc:language")),
            "coverage": field_text(f.get("dc:coverage")),
            "duration": f.get("extra:duracion", ""),
            "color": f.get("extra:color", ""),
            "coll": coll_name,
            "featured": bool(f.get("destacado")),
            "archiveId": overrides.get(dc_id) or parse_relation(f.get("dc:relation_archive")) or find_archive_match(dc_id, ia_ids),
            "sensitive": ("Erótico" in types) or (dc_id in MANUAL_SAFETY_NET),
        })
    return out


CONTENIDO_TABLA = "Contenido web"   # tabla de Airtable con los textos editables


def _si_no(v):
    return str(v).strip().lower() in ("sí", "si", "yes", "true", "1", "x", "activo")


def sync_contenido(token):
    """Lee la tabla 'Contenido web' y actualiza contenido.json (textos, enlaces,
    avisos y ajustes). Respeta lo que ya hay en contenido.json (p. ej. videos).
    Si la tabla no existe o falla la lectura, no toca nada."""
    import urllib.parse
    rows, offset = [], None
    try:
        while True:
            url = (f"https://api.airtable.com/v0/{BASE_ID}/{urllib.parse.quote(CONTENIDO_TABLA)}?pageSize=100"
                   + (f"&offset={offset}" if offset else ""))
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            rows += data.get("records", [])
            offset = data.get("offset")
            if not offset:
                break
    except Exception as e:
        print(f"  Contenido web: no se pudo leer ({e}); se conserva contenido.json")
        return
    path = os.path.join(OUT_DIR, "contenido.json")
    try:
        with open(path, encoding="utf-8") as fh:
            c = json.load(fh)
    except Exception:
        c = {}
    n = 0
    for r in rows:
        f = r.get("fields", {})
        clave = (f.get("Clave") or "").strip().lstrip("\ufeff")
        valor = (f.get("Valor") or "").strip()
        grupo = f.get("Grupo") or ""
        if not clave or not valor:
            continue
        if grupo == "texto":
            c.setdefault("textos", {})[clave] = valor
        elif grupo == "enlace":
            c.setdefault("enlaces", {})[clave] = valor
        elif grupo == "aviso":
            c.setdefault("avisos", {})[clave] = _si_no(valor)
        elif grupo == "ajuste":
            c[clave] = valor if clave == "fondo" else _si_no(valor)
        else:
            continue
        n += 1
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(c, fh, ensure_ascii=False, indent=2)
    print(f"  Contenido web: {n} elementos aplicados a contenido.json")


# ---------------------------------------------------------------------------
# Colecciones nuevas, solo con Airtable
# Cualquier tabla de la base cuyo nombre empiece por "Colección " (o "COL ")
# se publica sola como colección nueva: página propia, tarjeta en el inicio y
# conteos. Opcional: una tabla "Colecciones" con una fila por colección para
# poner descripción, orden y aviso de "en actualización".
# Misma estructura de campos que ULTRAcinema (dc:identifier, dc:title,
# dc:description, dc:relation_archive, publicado...). Solo salen las piezas
# con "publicado" marcado.
# ---------------------------------------------------------------------------
import unicodedata

PREFIJOS_COLECCION = ("colección ", "coleccion ", "col ")
CONFIG_COLECCIONES = "Colecciones"
MANIFIESTO = "colecciones.json"


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s or "coleccion"


def nombre_de_coleccion(tabla):
    low = tabla.lower()
    for p in PREFIJOS_COLECCION:
        if low.startswith(p):
            return tabla[len(p):].lstrip(" :·-–—").strip() or tabla
    return tabla


def listar_tablas(token):
    url = f"https://api.airtable.com/v0/meta/bases/{BASE_ID}/tables"
    return airtable_get(url, token).get("tables", [])


def leer_config_colecciones(token, tablas):
    """Filas de la tabla opcional 'Colecciones' -> {nombre_de_tabla_en_minusculas: campos}."""
    t = next((x for x in tablas if x["name"].strip().lower() == CONFIG_COLECCIONES.lower()), None)
    if not t:
        return {}
    cfg = {}
    for r in fetch_table(t["id"], token):
        f = clean_fields(r.get("fields", {}))
        clave = (f.get("Tabla") or f.get("Nombre") or "").strip().lower()
        if clave:
            cfg[clave] = f
    return cfg


CARPETA_PORTADAS = "assets/colecciones"
PORTADAS = "portadas.json"
# Colecciones de siempre: nombre en la tabla «Colecciones» -> página de la web
PAGINAS_FIJAS = {
    "ultracinema": "ultracinema.html",
    "archivos x": "archivos-x.html", "archivos-x": "archivos-x.html",
    "avances": "avances-cinematograficos.html", "avances cinematográficos": "avances-cinematograficos.html",
    "avances cinematograficos": "avances-cinematograficos.html", "trailers": "avances-cinematograficos.html",
    "gral. treegan": "gral-treegan.html", "gral treegan": "gral-treegan.html", "treegan": "gral-treegan.html",
}


def descargar_portada(adjuntos, nombre_archivo):
    """Descarga la primera imagen de un campo adjunto de Airtable (los enlaces caducan
    en horas, por eso se guarda una copia en la web) y la reduce a 640 px. Devuelve la
    ruta relativa o '' si no hay imagen o falla."""
    if not isinstance(adjuntos, list) or not adjuntos:
        return ""
    adj = next((a for a in adjuntos if str(a.get("type", "")).startswith("image/")), None)
    if not adj or not adj.get("url"):
        return ""
    carpeta = os.path.join(OUT_DIR, CARPETA_PORTADAS)
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, nombre_archivo + ".jpg")
    try:
        req = urllib.request.Request(adj["url"], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            datos = r.read()
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(datos)).convert("RGB")
            im.thumbnail((640, 640))
            im.save(destino, "JPEG", quality=85)
        except ImportError:
            with open(destino, "wb") as fh:
                fh.write(datos)
        return f"{CARPETA_PORTADAS}/{nombre_archivo}.jpg"
    except Exception as e:
        print(f"  Portada «{nombre_archivo}»: no se pudo descargar ({e})")
        return ""


def sync_colecciones(token, ia_ids):
    """Devuelve las piezas de todas las colecciones nuevas y escribe colecciones.json
    y una col-<slug>_final.json por colección. Si falla, conserva lo anterior."""
    ruta_m = os.path.join(OUT_DIR, MANIFIESTO)
    try:
        tablas = listar_tablas(token)
        cfg = leer_config_colecciones(token, tablas)
        manifiesto, piezas, usados = [], [], set()
        # Portadas de las colecciones de siempre (solo con imagen adjunta)
        portadas = {}
        for clave, pagina in PAGINAS_FIJAS.items():
            f = cfg.get(clave)
            if f and pagina not in portadas:
                ruta = descargar_portada(f.get("Imagen"), "fija-" + pagina.replace(".html", ""))
                if ruta:
                    portadas[pagina] = ruta
        with open(os.path.join(OUT_DIR, PORTADAS), "w", encoding="utf-8") as fh:
            json.dump(portadas, fh, ensure_ascii=False, indent=1)
        for t in tablas:
            if not t["name"].lower().startswith(PREFIJOS_COLECCION):
                continue
            nombre_tabla = t["name"]
            extra = cfg.get(nombre_tabla.strip().lower()) or cfg.get(nombre_de_coleccion(nombre_tabla).lower()) or {}
            nombre = (extra.get("Nombre") or nombre_de_coleccion(nombre_tabla)).strip()
            slug = slugify(nombre)
            while slug in usados:
                slug += "-2"
            usados.add(slug)
            items = process_table(fetch_table(t["id"], token), nombre, ia_ids)
            print(f"  Colección nueva «{nombre}»: {len(items)} piezas publicadas")
            if not items:
                continue
            with open(os.path.join(OUT_DIR, f"col-{slug}_final.json"), "w", encoding="utf-8") as fh:
                json.dump(items, fh, ensure_ascii=False, indent=2)
            con_video = [x for x in items if x["archiveId"]]
            # Portada: 1) imagen adjunta, 2) pieza indicada en «Portada», 3) primera pieza con video
            img = descargar_portada(extra.get("Imagen"), f"col-{slug}")
            if not img:
                elegida = str(extra.get("Portada") or "").strip().lower()
                pieza = next((x for x in con_video if x["idn"].strip().lower() == elegida), None) if elegida else None
                pieza = pieza or (con_video[0] if con_video else None)
                img = f"assets/stills/{pieza['archiveId']}.jpg" if pieza else ""
            manifiesto.append({
                "slug": f"col-{slug}",
                "name": nombre,
                "desc": (extra.get("Descripcion") or extra.get("Descripción") or t.get("description") or "").strip(),
                "page": f"col-{slug}.html",
                "data_file": f"col-{slug}_final.json",
                "count": len(items),
                "videos": len(con_video),
                "aviso": _si_no(extra.get("Aviso", "")),
                "img": img,
                "orden": extra.get("Orden") if isinstance(extra.get("Orden"), (int, float)) else 999,
            })
            piezas += items
        manifiesto.sort(key=lambda m: (m["orden"], m["name"].lower()))
        with open(ruta_m, "w", encoding="utf-8") as fh:
            json.dump(manifiesto, fh, ensure_ascii=False, indent=1)
        # limpia datos de colecciones que ya no existen
        vivos = {m["data_file"] for m in manifiesto}
        for fn in os.listdir(OUT_DIR):
            if fn.startswith("col-") and fn.endswith("_final.json") and fn not in vivos:
                os.remove(os.path.join(OUT_DIR, fn))
        return piezas
    except Exception as e:
        print(f"  Colecciones nuevas: no se pudo leer ({e}); se conserva lo anterior")
        piezas = []
        try:
            for m in json.load(open(ruta_m, encoding="utf-8")):
                piezas += json.load(open(os.path.join(OUT_DIR, m["data_file"]), encoding="utf-8"))
        except Exception:
            pass
        return piezas


def main():
    token = os.environ.get("AIRTABLE_TOKEN")
    if not token:
        print("Falta la variable de entorno AIRTABLE_TOKEN.", file=sys.stderr)
        sys.exit(1)

    sync_contenido(token)
    print("Descargando tablas de Airtable...")
    trailers_raw = fetch_table(TABLES["Trailers"], token)
    gt_raw = fetch_table(TABLES["Gral. Treegan"], token)
    voc_raw = fetch_table(TABLES["Vocabulario Controlado"], token)
    print(f"  Trailers: {len(trailers_raw)} registros")
    print(f"  Gral. Treegan: {len(gt_raw)} registros")
    print(f"  Vocabulario Controlado: {len(voc_raw)} términos")

    print("Consultando catálogo de video en Internet Archive...")
    ia_ids = fetch_ia_identifiers()
    print(f"  {len(ia_ids)} piezas con video confirmado")

    ultra_raw = fetch_table(TABLES["ULTRAcinema"], token)
    ax_raw = fetch_table(TABLES["Archivos X"], token)
    print(f"  ULTRAcinema: {len(ultra_raw)} registros")
    print(f"  Archivos X: {len(ax_raw)} registros")
    ultra = process_table(ultra_raw, "ULTRAcinema", ia_ids)
    ax = process_table(ax_raw, "Archivos X", ia_ids)
    # Colecciones nuevas: se guardan aparte; si salen vacías la página
    # muestra "Colección en actualización" en vez de desaparecer.
    for name, data in (("ultracinema_final.json", ultra), ("archivos_x_final.json", ax)):
        with open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    print(f"  ULTRAcinema publicadas: {len(ultra)} | Archivos X publicadas: {len(ax)}")

    trailers = process_table(trailers_raw, "Avances Cinematográficos", ia_ids)
    gt = process_table(gt_raw, "Gral. Treegan", ia_ids)

    with open(os.path.join(OUT_DIR, "trailers_final.json"), "w", encoding="utf-8") as f:
        json.dump(trailers, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT_DIR, "gral_treegan_final.json"), "w", encoding="utf-8") as f:
        json.dump(gt, f, ensure_ascii=False, indent=2)
    nuevas = sync_colecciones(token, ia_ids)
    # ULTRAcinema y Archivos X entran en las fichas cuando se activa
    # "nuevas_desde_airtable" en contenido.json
    try:
        activar = bool(json.load(open(os.path.join(OUT_DIR, "contenido.json"), encoding="utf-8")).get("nuevas_desde_airtable"))
    except Exception:
        activar = False
    todas = trailers + gt + (ultra + ax if activar else []) + nuevas
    with open(os.path.join(OUT_DIR, "all_pieces.json"), "w", encoding="utf-8") as f:
        json.dump(todas, f, ensure_ascii=False)

    n_video = sum(1 for x in todas if x["archiveId"])
    n_sensitive = sum(1 for x in todas if x["sensitive"])
    print(f"Listo: {len(todas)} piezas publicadas, {n_video} con video, {n_sensitive} reservadas.")
    print("Ahora corre build_real_collections.py para regenerar el HTML del sitio.")


if __name__ == "__main__":
    main()
