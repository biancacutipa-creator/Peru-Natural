"""Perú Natural: Áreas Naturales Protegidas del Perú.  Ejecutar: streamlit run streamlit_app.py"""
import html
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import pydeck as pdk
import requests
import streamlit as st

st.set_page_config(page_title="Perú Natural · Áreas protegidas", page_icon="🌿", layout="wide")
BASE = Path(__file__).parent
COLOR = {"Nacional": [46, 107, 69], "Regional": [139, 90, 52], "Privado": [201, 150, 63]}
LISTADO = "https://geo.sernanp.gob.pe/visorsernanp/reportes/listado_oficial_anp_20250210.pdf"
VISOR = "https://geo.sernanp.gob.pe/visorsernanp/"
CATEGORIAS = {
    "Parque Nacional": ("Intangible", "Protege con carácter intangible comunidades ecológicas representativas y sus procesos. Solo uso indirecto."),
    "Santuario Nacional": ("Intangible", "Protege el hábitat de una especie o comunidad, o formaciones naturales de interés. Solo uso indirecto."),
    "Santuario Histórico": ("Intangible", "Protege espacios con valor natural y monumentos o escenarios de la historia del país. Solo uso indirecto."),
    "Reserva Nacional": ("Uso directo", "Conserva la diversidad biológica y permite el aprovechamiento sostenible bajo planes de manejo."),
    "Refugio de Vida Silvestre": ("Uso directo", "Protege hábitats cuya intervención activa es necesaria para mantener especies."),
    "Reserva Paisajística": ("Uso directo", "Protege paisajes creados por la relación armoniosa entre las personas y la naturaleza."),
    "Reserva Comunal": ("Uso directo", "Conserva flora y fauna en beneficio de poblaciones vecinas, que participan en su gestión."),
    "Bosque de Protección": ("Uso directo", "Protege cuencas altas, riberas y suelos frágiles para asegurar el agua y evitar la erosión."),
    "Coto de Caza": ("Uso directo", "Aprovecha la fauna mediante caza deportiva regulada."),
    "Zona Reservada": ("Transitoria", "Reúne condiciones para ser ANP, pero requiere estudios antes de definir su categoría."),
    "Área de Conservación Regional": ("Gobierno Regional", "Área de importancia regional que complementa el sistema nacional. Permite uso sostenible."),
    "Área de Conservación Privada": ("Titular privado o comunal", "Predio que su propietario conserva voluntariamente, reconocido por el Estado."),
}
SIN_DATO = "Sin información verificada. Consulta las fuentes oficiales."


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if unicodedata.category(c) != "Mn")


def provincias(a, dep=None):
    return [p for d, ps in a["ubicacion"].items() if not dep or d == dep for p in ps]


def lugar(a):
    return ", ".join(a["ubicacion"]) or a.get("marino", "Sin dato")


@st.cache_data
def cargar():
    areas = json.loads((BASE / "data" / "areas.json").read_text(encoding="utf-8"))
    mapa = json.loads((BASE / "data" / "mapa.json").read_text(encoding="utf-8"))
    for a in areas:
        partes = [a["nombre"], a["categoria"], a["ambito"], lugar(a), *provincias(a)]
        partes += [x for ps in a["ubicacion"].values() for ds in ps.values() for x in ds]
        for k in ("descripcion", "ecosistemas", "flora", "fauna", "atractivos", "amenazas", "turismo", "norma", "titular"):
            v = a.get(k) or ""
            partes += v if isinstance(v, list) else [v]
        a["texto"] = norm(" ".join(partes))
    areas.sort(key=lambda a: norm(a["nombre"]))
    return areas, mapa


@st.cache_data(ttl=86400, show_spinner=False)
def buscar_fotos(nombre, departamento, maximo=6):
    """Fotos de Wikimedia Commons. Lanza excepción si no hay conexión (así no se guarda en caché)."""
    genericas = set("parque nacional santuario historico reserva comunal paisajistica bosque bosques proteccion refugio "
                    "vida silvestre zona reservada area conservacion regional privada coto caza sistema para las los del".split())
    claves = [w for w in re.split(r"[^a-z0-9']+", norm(nombre)) if len(w) > 2 and w not in genericas]
    corto = re.sub(r"^(Parque Nacional|Santuario Nacional|Santuario Histórico|Reserva Nacional|Reserva Comunal|Reserva Paisajística|"
                   r"Bosque de Protección|Refugio de Vida Silvestre|Zona Reservada|Coto de Caza)( de la| del| de)?\s*", "", nombre)
    r = requests.get("https://commons.wikimedia.org/w/api.php", timeout=12,
                     headers={"User-Agent": "PeruNatural/1.0 (proyecto educativo)"},
                     params={"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 30,
                             "gsrsearch": f"{corto} {departamento} filetype:bitmap", "prop": "imageinfo",
                             "iiprop": "url|extmetadata", "iiurlwidth": 640})
    r.raise_for_status()
    paginas = sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p["index"])
    fotos = []
    for p in paginas:
        t = norm(p["title"])
        if not p.get("imageinfo") or not claves or not all(c in t for c in claves) or re.search("map|logo|bandera|escudo", t):
            continue
        i = p["imageinfo"][0]
        m = i.get("extmetadata", {})
        autor = html.unescape(re.sub("<[^>]+>", "", m.get("Artist", {}).get("value", ""))).strip() or "Autor en Commons"
        fotos.append({"src": i["thumburl"], "pagina": i["descriptionurl"], "autor": autor,
                      "licencia": m.get("LicenseShortName", {}).get("value", "")})
    return fotos[:maximo]


AREAS, MAPA = cargar()
POR_ID = {a["id"]: a for a in AREAS}
FORMAS = {f["properties"]["id"]: f for f in MAPA["areas"]}
st.session_state.setdefault("vuelta", 0)  # reinicia la selección del mapa al volver


def abrir(area_id):
    st.query_params["area"] = area_id


def volver():
    st.query_params.clear()
    st.session_state["vuelta"] += 1


def dibujar_mapa(areas, clave, zoom=None, centro=None, seleccionable=False):
    fondo = pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": MAPA["departamentos"]}, id="departamentos",
                      stroked=True, filled=False, get_line_color=[110, 115, 100], line_width_min_pixels=1)
    feats, puntos = [], []
    for a in areas:
        c = COLOR[a["ambito"]]
        nota = "Ubicación referencial" if a.get("aprox") else a["categoria"]
        if a["id"] in FORMAS:
            feats.append({**FORMAS[a["id"]], "properties": {"nombre": a["nombre"], "nota": nota, "color": c}})
        if a.get("centro"):
            puntos.append({"id": a["id"], "nombre": a["nombre"], "nota": nota, "lat": a["centro"][0], "lon": a["centro"][1],
                           "color": c + ([120] if a.get("aprox") else [255])})
    capas = [fondo,
             pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, id="areas", pickable=True,
                       get_fill_color="[properties.color[0], properties.color[1], properties.color[2], 90]",
                       get_line_color="properties.color", line_width_min_pixels=1),
             pdk.Layer("ScatterplotLayer", puntos, id="puntos", pickable=True, get_position="[lon, lat]", get_fill_color="color",
                       get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=1, get_radius=3000,
                       radius_min_pixels=5, radius_max_pixels=9)]
    if centro is None:
        if puntos and len(areas) < len(AREAS):
            lats, lons = [p["lat"] for p in puntos], [p["lon"] for p in puntos]
            centro = ((min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2)
            ancho = max(max(lats) - min(lats), max(lons) - min(lons), 0.5)
            zoom = 8 if ancho < 1 else 7 if ancho < 2.5 else 6 if ancho < 6 else 4.6
        else:
            centro, zoom = (-9.5, -76.0), 4.6
    # las capas GeoJson muestran sus datos en "properties"; se copian arriba para un solo tooltip
    for f in feats:
        f.update(nombre=f["properties"]["nombre"], nota=f["properties"]["nota"])
    deck = pdk.Deck(layers=capas, map_style="light",
                    initial_view_state=pdk.ViewState(latitude=centro[0], longitude=centro[1], zoom=zoom),
                    tooltip={"text": "{nombre}\n{nota}"})
    if not seleccionable:
        st.pydeck_chart(deck, key=clave, height=420)
        return
    evento = st.pydeck_chart(deck, key=clave, height=600, on_select="rerun", selection_mode="single-object")
    elegidos = evento.selection.get("objects", {}).get("puntos", []) if evento else []
    if elegidos:
        abrir(elegidos[0]["id"])
        st.rerun()


def vinetas(titulo, lista):
    st.subheader(titulo)
    st.markdown("\n".join(f"- {x}" for x in lista) if lista else SIN_DATO)


def texto(titulo, contenido):
    st.subheader(titulo)
    st.write(contenido or SIN_DATO)


def ficha(a):
    st.button("← Volver al buscador", on_click=volver)
    st.title(a["nombre"])
    st.caption(f"{a['categoria']} · Administración: {a['ambito']}")
    c1, c2, c3 = st.columns(3)
    c1.metric("Superficie", f"{a['ha']:,.2f} ha", border=True)
    c2.metric("Creación o reconocimiento", a["fecha"].replace(".", "/"), border=True)
    c3.metric("Categoría de uso", CATEGORIAS[a["categoria"]][0], border=True)

    with st.container(border=True):
        st.markdown(f"**Norma legal:** {a['norma']}")
        if a.get("modificacion"):
            st.markdown(f"**Modificación:** {a['modificacion']}")
        if a.get("titular"):
            st.markdown(f"**Titular:** {a['titular']}" + (f" (vigencia: {a['vigencia']})" if a.get("vigencia") else ""))
        st.markdown("**Ubicación:**")
        if a["ubicacion"]:
            for d, ps in a["ubicacion"].items():
                detalle = "; ".join(f"prov. {p}" + (f" ({', '.join(ds)})" if ds else "") for p, ds in ps.items())
                st.markdown(f"- **{d}:** {detalle}")
        else:
            st.write(a.get("marino", "Sin dato"))

    texto("Descripción e importancia ecológica", a.get("descripcion"))
    c1, c2 = st.columns(2)
    with c1:
        vinetas("Flora", a.get("flora"))
        texto("Ecosistemas y biodiversidad", a.get("ecosistemas"))
        texto("Turismo permitido", a.get("turismo"))
        st.caption("El ingreso y las actividades dependen de la zonificación vigente y de los permisos.")
    with c2:
        vinetas("Fauna", a.get("fauna"))
        texto("Objetivos de conservación", CATEGORIAS[a["categoria"]][1])
        vinetas("Atractivos principales", a.get("atractivos"))
    vinetas("Estado de conservación y amenazas", a.get("amenazas"))
    st.markdown(f"El SERNANP mide el estado de conservación cada año; consulta el valor vigente en su [visor geográfico]({VISOR}).")

    st.subheader("Fotografías")
    try:
        with st.spinner("Buscando fotografías…"):
            fotos = buscar_fotos(a["nombre"], next(iter(a["ubicacion"]), "Peru"))
    except (requests.RequestException, ValueError, KeyError):
        fotos = []
        st.info("No se pudo conectar con Wikimedia Commons.")
    if fotos:
        columnas = st.columns(3)
        for i, f in enumerate(fotos):
            with columnas[i % 3]:
                st.image(f["src"], width="stretch")
                st.caption(f"[{f['autor'].replace('[', '(').replace(']', ')')} · {f['licencia']}]({f['pagina']})")
    else:
        st.markdown(f"Sin fotos verificables. [Buscar en Wikimedia Commons](https://commons.wikimedia.org/w/index.php?search={quote(a['nombre'])})")

    st.subheader("Ubicación en el mapa")
    if a.get("aprox"):
        st.info("No se dispone del límite de esta área: el punto es solo referencial.")
    if a.get("centro"):
        zoom = 4.5 if a["ha"] > 1e6 else 7 if a["ha"] > 1e5 else 8.5 if a["ha"] > 1e4 else 11
        dibujar_mapa([a], f"mini_{a['id']}", zoom=zoom, centro=tuple(a["centro"]))

    st.subheader("Fuentes para saber más")
    st.markdown(f"""
- [Buscar esta área en gob.pe (SERNANP, MINAM)](https://www.gob.pe/busquedas?term={quote(a['nombre'])})
- [Buscar la norma en sitios oficiales](https://www.google.com/search?q={quote(f'"{a["nombre"]}" site:gob.pe OR site:elperuano.pe')})
- [Visor geográfico del SERNANP]({VISOR})
- [Listado oficial de ANP (SERNANP, 2025)]({LISTADO})
""")
    st.warning("Los textos descriptivos son una síntesis educativa: verifícalos antes de citarlos.")


def explorar():
    q = st.text_input("Palabra clave o nombre", placeholder="Ej. Manu, cóndor, manglar, lagunas", key="q")
    c1, c2, c3, c4 = st.columns(4)
    dep = c1.selectbox("Departamento", sorted({d for a in AREAS for d in a["ubicacion"]}, key=norm), index=None, placeholder="Todos")
    prov = c2.selectbox("Provincia", sorted({p for a in AREAS for p in provincias(a, dep)}, key=norm), index=None, placeholder="Todas")
    cat = c3.selectbox("Categoría", [c for c in CATEGORIAS if any(a["categoria"] == c for a in AREAS)], index=None, placeholder="Todas", key="cat")
    amb = c4.selectbox("Administración", list(COLOR), index=None, placeholder="Todas")

    palabras = norm(q).split()
    res = [a for a in AREAS
           if all(p in a["texto"] for p in palabras)
           and (not dep or dep in a["ubicacion"])
           and (not prov or prov in provincias(a, dep))
           and (not cat or a["categoria"] == cat)
           and (not amb or a["ambito"] == amb)]
    if palabras:
        res.sort(key=lambda a: not all(p in norm(a["nombre"]) for p in palabras))
    if not res:
        st.info("Ninguna área coincide. Prueba con otra palabra o quita algún filtro.")
        return
    st.markdown(f"**{len(res)} áreas encontradas** · 🟢 Nacional · 🟤 Regional · 🟡 Privada")
    izq, der = st.columns([3, 2])
    with izq:
        dibujar_mapa(res, f"mapa_{st.session_state['vuelta']}", seleccionable=True)
        st.caption("Toca un punto para abrir su ficha.")
    with der:
        tabla = pd.DataFrame([{"Área": a["nombre"], "Categoría": a["categoria"], "Departamento": lugar(a)} for a in res])
        sel = st.dataframe(tabla, hide_index=True, height=600, on_select="rerun", selection_mode="single-row",
                           key=f"tabla_{st.session_state['vuelta']}_{hash((q, dep, prov, cat, amb))}")
        st.caption("Marca la casilla de una fila para abrir su ficha.")
    if sel.selection.rows:
        abrir(res[sel.selection.rows[0]]["id"])
        st.rerun()


def destacadas():
    codigos = ["PN03", "SH03", "PN04", "RN03", "RN08", "RN09", "RN05", "RVS02"]
    columnas = st.columns(4)
    for i, codigo in enumerate(codigos):
        a = next(x for x in AREAS if x.get("codigo") == codigo)
        with columnas[i % 4], st.container(border=True, height=330):
            st.markdown(f"**{a['nombre']}**")
            st.caption(lugar(a))
            st.write(a["descripcion"].split(". ")[0].rstrip(".") + ".")
            st.button("Ver ficha", key=f"d_{a['id']}", on_click=abrir, args=(a["id"],))


def categorias():
    st.write("Según la Ley N° 26834, de Áreas Naturales Protegidas, y su reglamento.")
    for nombre, (tipo, desc) in CATEGORIAS.items():
        n = sum(a["categoria"] == nombre for a in AREAS)
        with st.expander(f"{nombre} ({n} áreas)"):
            st.markdown(f"**{tipo}.** {desc}")
            st.markdown("\n".join(f"- [{a['nombre']}](?area={a['id']})" for a in AREAS if a["categoria"] == nombre))


def fuentes():
    st.markdown(f"""
- Nombres, normas, fechas y superficies: [Listado oficial de ANP del SERNANP (10/02/2025)]({LISTADO}), completado con las áreas nacionales y regionales creadas hasta diciembre de 2026. Las privadas corresponden al listado de 2025.
- Límites: capas del SERNANP publicadas en [perugeopkg](https://github.com/PaulESantos/perugeopkg) (2024). Departamentos, provincias y distritos se calcularon cruzándolos con la cartografía del INEI, así que son aproximados.
- Fotografías: Wikimedia Commons, con autor y licencia.
- Más información: [SERNANP](https://www.gob.pe/sernanp) · [MINAM](https://www.gob.pe/minam) · [SINIA](https://sinia.minam.gob.pe) · [El Peruano](https://busquedas.elperuano.pe)
""")
    st.warning("Proyecto educativo independiente, no oficial. Las descripciones, especies, turismo y amenazas son una síntesis educativa.")


actual = POR_ID.get(st.query_params.get("area", ""))
if actual:
    ficha(actual)
else:
    st.markdown("""<div style="background:#1d4a35;color:#fff;padding:28px 32px;border-radius:14px;margin-bottom:12px">
<div style="font:700 2.1rem Georgia,serif;line-height:1.2">🌿 Perú Natural</div>
<div>Busca, explora y consulta las Áreas Naturales Protegidas del Perú</div></div>""", unsafe_allow_html=True)
    cifras = st.columns(4)
    cifras[0].metric("Áreas registradas", len(AREAS))
    for col, amb, rotulo in zip(cifras[1:], COLOR, ("Nacionales", "Regionales", "Privadas")):
        col.metric(rotulo, sum(a["ambito"] == amb for a in AREAS))
    t1, t2, t3, t4 = st.tabs(["Explorar y mapa", "Destacadas", "Categorías", "Fuentes"])
    with t1:
        explorar()
    with t2:
        destacadas()
    with t3:
        categorias()
    with t4:
        fuentes()
