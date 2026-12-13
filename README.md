# Perú Natural (Streamlit)

Buscador, mapa y fichas de las Áreas Naturales Protegidas del Perú.

## Ejecutar en tu computadora (Python 3.10 o superior)
    pip install -r requirements.txt
    streamlit run streamlit_app.py

## Publicar en Streamlit Community Cloud
1. Sube el contenido de esta carpeta a un repositorio de GitHub (`streamlit_app.py` en la raíz).
2. Entra en https://share.streamlit.io con tu cuenta de GitHub y pulsa **Create app**.
3. Elige el repositorio, la rama `main` y el archivo `streamlit_app.py`; pulsa **Deploy**.

La carpeta `.streamlit` solo define los colores. Se necesita internet para el mapa base y las fotos.

## Fuentes y limitaciones
- SERNANP, Listado oficial de ANP (10/02/2025), y normas de creación posteriores.
- Límites: perugeopkg (2024). Distritos: INEI vía geoperu.
- Faltan 3 áreas privadas sin límite disponible. Algunas áreas solo tienen ubicación referencial.
- Los textos descriptivos son una síntesis educativa, no oficial.
