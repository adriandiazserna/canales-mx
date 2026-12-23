"""Genera el complemento de Stremio (archivos fijos) con canales abiertos de México.

Toma la lista pública de iptv-org, se queda solo con los canales abiertos de CANALES,
comprueba que cada señal entregue video de verdad y escribe todo en docs/.

    python generar.py            (vuelve a correrlo si un canal deja de verse)
"""
import concurrent.futures as cf
import io
import json
import sys
import pathlib
import re
import time
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

LISTA = "https://iptv-org.github.io/iptv/countries/mx.m3u"
LISTA_COCINA = "https://iptv-org.github.io/iptv/categories/cooking.m3u"
SALIDA = pathlib.Path(__file__).parent / "docs"
AGENTE = "Mozilla/5.0"
# dirección desde la que se sirve publico/ (para probar en la PC: python generar.py http://127.0.0.1:7777)
BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://adriandiazserna.github.io/canales-mx").rstrip("/")

# nombre en pantalla: identificadores de iptv-org, en orden de preferencia
CANALES = [
    ("TV Más Veracruz", ["XHGVTDT.mx@SD"]),
    ("Las Estrellas", ["LasEstrellas.mx@SD"]),
    ("Canal 5", ["Canal5.mx@SD", "Canal5.mx@XETTDT"]),
    ("Azteca Uno", ["AztecaUno.mx@SD"]),
    ("Azteca 7", ["Azteca7.mx@SD"]),
    ("Imagen TV", ["ImagenTV.mx@SD"]),
    ("Nu9ve", ["NueveTV.mx@SD"]),
    ("ADN 40", ["ADN40.mx@SD"]),
    ("Canal Once", ["CanalOnce.mx@HD"]),
    ("Canal 22", ["Canal22Nacional.mx@SD"]),
    ("Milenio", ["MilenioTelevision.mx@SD"]),
    ("Capital 21", ["Capital21.mx@SD"]),
    ("Multimedios CDMX", ["MultimediosCDMX.mx@SD"]),
    ("Multimedios Monterrey", ["MultimediosMonterrey.mx@SD"]),
    ("Justicia TV", ["JusticiaTV.mx@SD"]),
    ("Canal del Congreso", ["CanaldelCongreso451.mx@SD"]),
    ("Azteca Uno (1 hora después)", ["AztecaUno.mx@Plus1"]),
    ("TV5MONDE Chefs", ["TV5MONDEChefs.fr@SD"]),
    ("Chef Champion", ["ChefChampion.us@SD"]),
    ("Chef Roc Show", ["ChefRocShow.us@SD"]),
]


def bajar(url, cabeceras, limite=200_000):
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, **cabeceras})
    with urllib.request.urlopen(pedido, timeout=15) as r:
        return r.geturl(), r.read(limite)


def funciona(url, cabeceras):
    """Sigue la lista hasta un pedazo de video y lo descarga: (bien, motivo)."""
    try:
        for _ in range(3):
            url, datos = bajar(url, cabeceras)
            if not datos.startswith(b"#EXTM3U"):
                return False, "no es una lista de video"
            lineas = [x.strip() for x in datos.decode("utf-8", "replace").splitlines()]
            rutas = [x for x in lineas if x and not x.startswith("#")]
            if not rutas:
                return False, "lista vacía"
            lista_maestra = any(x.startswith("#EXT-X-STREAM-INF") for x in lineas)
            url = urllib.parse.urljoin(url, rutas[0] if lista_maestra else rutas[-1])
            if not lista_maestra:
                inicio = time.time()
                _, pedazo = bajar(url, cabeceras, 600_000)
                if len(pedazo) < 20_000:
                    return False, "pedazo vacío"
                return True, f"{len(pedazo) / 1024 / (time.time() - inicio):.0f} KB/s"
        return False, "demasiadas listas"
    except Exception as e:  # cualquier fallo de red cuenta como canal caído
        return False, str(e)[:60]


def leer_lista(texto):
    fuentes, actual = {}, None
    for linea in texto.splitlines():
        if linea.startswith("#EXTINF"):
            ident = re.search(r'tvg-id="([^"]*)"', linea)
            logo = re.search(r'tvg-logo="([^"]*)"', linea)
            actual = {"id": ident.group(1) if ident else "", "logo": logo.group(1) if logo else "", "cabeceras": {}}
        elif actual and linea.startswith("#EXTVLCOPT:http-"):
            clave, _, valor = linea[len("#EXTVLCOPT:http-"):].partition("=")
            actual["cabeceras"]["Referer" if clave == "referrer" else "User-Agent"] = valor
        elif actual and linea and not linea.startswith("#"):
            fuentes.setdefault(actual["id"], []).append({**actual, "url": linea.strip()})
            actual = None
    return fuentes


def portada(ident, nombre, logo):
    """Logo centrado con margen sobre fondo gris, para que Stremio no lo recorte."""
    lienzo = Image.new("RGB", (640, 360), (128, 132, 145))
    try:
        imagen = Image.open(io.BytesIO(bajar(logo, {}, 5_000_000)[1])).convert("RGBA")
        imagen = imagen.crop(imagen.getbbox())
        escala = min(440 / imagen.width, 220 / imagen.height)
        imagen = imagen.resize((max(1, round(imagen.width * escala)), max(1, round(imagen.height * escala))), Image.LANCZOS)
        lienzo.paste(imagen, ((640 - imagen.width) // 2, (360 - imagen.height) // 2), imagen)
    except Exception:  # sin logo utilizable: se escribe el nombre
        ImageDraw.Draw(lienzo).text((320, 180), nombre, "white", ImageFont.load_default(44), anchor="mm")
    (SALIDA / "logos").mkdir(parents=True, exist_ok=True)
    lienzo.save(SALIDA / "logos" / f"{ident}.png")
    return f"{BASE}/logos/{ident}.png"


def escribir(ruta, datos):
    archivo = SALIDA / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def main():
    fuentes = leer_lista(bajar(LISTA, {}, 5_000_000)[1].decode("utf-8"))

    fuentes.update({i: f for i, f in leer_lista(bajar(LISTA_COCINA, {}, 5_000_000)[1].decode("utf-8")).items() if i not in fuentes})

    def probar(canal):
        nombre, idents = canal
        buenas, motivo, logo = [], "no está en la lista", ""
        for fuente in (f for i in idents for f in fuentes.get(i, [])):
            logo = logo or fuente["logo"]
            bien, motivo = funciona(fuente["url"], fuente["cabeceras"])
            if bien:
                buenas.append((fuente, motivo))
        return nombre, buenas, motivo, logo

    metas = []
    with cf.ThreadPoolExecutor(8) as grupo:
        for nombre, buenas, motivo, logo in grupo.map(probar, CANALES):
            if not buenas:
                print(f"  FUERA  {nombre}: {motivo}")
                continue
            print(f"  ok     {nombre}: {', '.join(m for _, m in buenas)}")
            ident = "mxa-" + re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-")
            meta = {"id": ident, "type": "tv", "name": nombre, "poster": logo, "logo": logo, "posterShape": "landscape"}
            meta["poster"] = portada(ident, nombre, logo)
            metas.append(meta)
            escribir(f"meta/tv/{ident}.json", {"meta": meta})
            streams = []
            for n, (fuente, _) in enumerate(buenas, 1):
                stream = {"url": fuente["url"], "title": f"{nombre} · señal {n}"}
                if fuente["cabeceras"]:
                    stream["behaviorHints"] = {"notWebReady": True, "proxyHeaders": {"request": fuente["cabeceras"]}}
                streams.append(stream)
            escribir(f"stream/tv/{ident}.json", {"streams": streams})

    escribir("catalog/tv/abiertos.json", {"metas": metas})
    escribir("manifest.json", {
        "id": "local.canales.abiertos.mx",
        "version": "1.0.3",
        "name": "Canales abiertos MX",
        "description": "Televisión abierta de México y cocina, con señales públicas listadas por iptv-org.",
        "resources": ["catalog", "meta", "stream"],
        "types": ["tv"],
        "idPrefixes": ["mxa-"],
        "catalogs": [{"type": "tv", "id": "abiertos", "name": "Canales abiertos MX"}],
    })
    print(len(metas), "canales en", SALIDA)


if __name__ == "__main__":
    main()
