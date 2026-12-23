"""Genera un complemento de Stremio con películas por actor de acción y por década.

Los datos salen de Wikidata (sin cuentas ni claves). Escribe en docs/peliculas/.
    python peliculas.py
"""
import json
import pathlib
import time
import urllib.parse
import urllib.request

SALIDA = pathlib.Path(__file__).parent / "docs" / "peliculas"
ACTORES = [
    "Sylvester Stallone", "Arnold Schwarzenegger", "Bruce Willis", "Jackie Chan", "Bruce Lee",
    "Jet Li", "Jean-Claude Van Damme", "Chuck Norris", "Steven Seagal", "Clint Eastwood",
    "Harrison Ford", "Kurt Russell", "Mel Gibson", "Wesley Snipes", "Denzel Washington",
    "Liam Neeson", "Tom Cruise", "Keanu Reeves", "Will Smith", "Jason Statham",
    "Vin Diesel", "Dwayne Johnson", "Charlize Theron", "Scott Adkins",
]


def pedir(url, datos):
    pedido = urllib.request.Request(url + "?" + urllib.parse.urlencode(datos), headers={"User-Agent": "catalogo-peliculas/1.0"})
    for intento in range(4):
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                return json.load(r)
        except Exception:
            if intento == 3:
                raise
            time.sleep(10 * (intento + 1))


def identificador(nombre):
    """El primer resultado de Wikidata cuya descripción diga que actúa."""
    hallados = pedir("https://www.wikidata.org/w/api.php", {
        "action": "wbsearchentities", "search": nombre, "language": "en", "type": "item", "format": "json"})["search"]
    for h in hallados:
        if any(p in h.get("description", "").lower() for p in ("actor", "actress", "martial art")):
            return h["id"]
    raise ValueError(f"no encontré a {nombre}")


def filmografia(qid):
    consulta = """
    SELECT ?imdb (SAMPLE(?es) AS ?tes) (SAMPLE(?en) AS ?ten) (MIN(YEAR(?fecha)) AS ?anio) (MAX(?enlaces) AS ?fama) WHERE {
      ?p wdt:P161 wd:%s ; wdt:P345 ?imdb ; wdt:P577 ?fecha ; wikibase:sitelinks ?enlaces ; wdt:P31 ?tipo .
      VALUES ?tipo { wd:Q11424 wd:Q24869 wd:Q29168811 wd:Q202866 wd:Q506240 }
      FILTER NOT EXISTS { ?p wdt:P136 wd:Q93204 }
      OPTIONAL { ?p rdfs:label ?es FILTER(LANG(?es) = "es") }
      OPTIONAL { ?p rdfs:label ?en FILTER(LANG(?en) = "en") }
    } GROUP BY ?imdb""" % qid
    filas = pedir("https://query.wikidata.org/sparql", {"query": consulta, "format": "json"})["results"]["bindings"]
    hoy = time.localtime().tm_year
    peliculas = {}
    for f in filas:
        imdb, anio, fama = f["imdb"]["value"], int(f["anio"]["value"]), int(f["fama"]["value"])
        nombre = f.get("tes", f.get("ten", {})).get("value")
        if imdb.startswith("tt") and nombre and anio <= hoy and fama >= 5:
            peliculas[imdb] = {"id": imdb, "type": "movie", "name": nombre, "releaseInfo": str(anio),
                               "poster": f"https://images.metahub.space/poster/small/{imdb}/img", "_fama": fama}
    return peliculas


def escribir(ruta, datos):
    archivo = SALIDA / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def lista(peliculas, por_anio=False):
    orden = sorted(peliculas, key=lambda m: (m["releaseInfo"] if por_anio else m["_fama"]), reverse=True)
    return {"metas": [{k: v for k, v in m.items() if k != "_fama"} for m in orden]}


def main():
    todas, actores = {}, []
    for nombre in ACTORES:
        peliculas = filmografia(identificador(nombre))
        print(f"  {nombre}: {len(peliculas)}")
        if not peliculas:
            continue
        actores.append(nombre)
        todas.update(peliculas)
        escribir(f"catalog/movie/actor/genre={nombre}.json", lista(peliculas.values(), por_anio=True))
        time.sleep(1)
    decadas = {}
    for m in todas.values():
        decadas.setdefault(f"{m['releaseInfo'][:3]}0s", []).append(m)
    for decada, peliculas in decadas.items():
        escribir(f"catalog/movie/decada/genre={decada}.json", lista(peliculas))
    famosas = sorted(todas.values(), key=lambda m: -m["_fama"])[:100]
    escribir("catalog/movie/actor.json", lista(famosas))
    escribir("catalog/movie/decada.json", lista(famosas))
    escribir("manifest.json", {
        "id": "local.peliculas.accion", "version": "1.0.0", "name": "Acción por actor y década",
        "description": "Listas de películas de actores de acción, con datos de Wikidata.",
        "resources": ["catalog"], "types": ["movie"], "idPrefixes": ["tt"],
        "catalogs": [
            {"type": "movie", "id": "actor", "name": "Por actor", "extra": [{"name": "genre", "options": actores}]},
            {"type": "movie", "id": "decada", "name": "Por década", "extra": [{"name": "genre", "options": sorted(decadas, reverse=True)}]},
        ],
    })
    print(len(todas), "películas;", ", ".join(f"{d} {len(p)}" for d, p in sorted(decadas.items())))


if __name__ == "__main__":
    main()
