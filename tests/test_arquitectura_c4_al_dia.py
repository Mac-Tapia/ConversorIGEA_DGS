"""El C4 profesional al día con el catálogo generado (090:RF-19).

``docs/architecture/workspace.dsl`` y su página interactiva se escriben a mano, salvo sus cifras: las pone
``tools/generar_c4.py --escribir`` desde ``docs/ARQUITECTURA_CATALOGO.md`` y el Estado de cada spec, y la puerta la
regenera con el catálogo. Aquí se exige su ``--comprobar``, se siembra cada defecto en una copia para que el
comprobador no sea ciego, y se mira lo que la orden no escribe: un componente por grupo de ``subsistemas.json``, la
página con los mismos componentes que el DSL y los enlaces fijados a una sola revisión con rutas que existen.
Ningún número va fijo en la prueba.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from pathlib import Path

import pytest

from apoyo import cargar_herramienta

ROOT = Path(__file__).resolve().parents[1]
DSL = ROOT / "docs" / "architecture" / "workspace.dsl"
HTML = ROOT / "docs" / "architecture" / "arquitectura-interactiva-c4.html"
MAPA = ROOT / "docs" / "architecture" / "subsistemas.json"
_COMPONENTE = re.compile(r'(\w+) = component "([^"]+)" "([^"]*)" "[^"]*" \{(.*?)\n {16}\}', re.S)
_URL = re.compile(r'https://github\.com/[^/\s"]+/[^/\s"]+/(?:tree|blob)/([0-9a-f]+)/([^"\s]+)')
_FICHEROS = ("docs/architecture/workspace.dsl", "docs/architecture/arquitectura-interactiva-c4.html",
             "docs/ARQUITECTURA_CATALOGO.md", "docs/architecture/subsistemas.json", "docs/architecture/pseudocodigo.md",
             "docs/ARQUITECTURA.md", "docs/architecture/estado_inteligencia.json",
             "src/convertersmartgrid/aplicacion/model_registry.py")
PSEUDO = ROOT / "docs" / "architecture" / "pseudocodigo.md"


@pytest.fixture(scope="module")
def c4():
    return cargar_herramienta("generar_c4.py", "generar_c4_rf19")


@pytest.fixture
def copia(tmp_path):
    """El DSL, la página, el catálogo, el mapa y las specs en una raíz aparte, para sembrar defectos."""
    for rel in _FICHEROS:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    # 090:RF-23: el comprobador mira que cada función citada por el pseudocódigo exista; la copia lleva esos ficheros.
    for rel in {r for r, _ in re.findall(r"((?:src|tools)/[\w/]+\.py)::(\w+)", PSEUDO.read_text(encoding="utf-8"))}:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    # 090:RF-27: y el código que nombra cada familia y cada agente.
    for rel in set(re.findall(r'"Código" "([^"]+)"', DSL.read_text(encoding="utf-8"))):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    for spec in (ROOT / "specs").glob("[0-9][0-9][0-9]-*/spec.md"):
        destino = tmp_path / "specs" / spec.parent.name / "spec.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(spec, destino)
    return tmp_path


def _componentes(texto: str) -> dict[str, dict]:
    salida = {}
    for ident, nombre, descripcion, cuerpo in _COMPONENTE.findall(texto):
        # 090:RF-27: los componentes de la inteligencia (familias, agentes y piezas del ciclo) no son grupos de ficheros.
        if '"Inteligencia" "' in cuerpo:
            continue
        sub = re.search(r'"Subsistemas" "([^"]+)"', cuerpo)
        n = re.search(r"\((\d+) ficheros\)", descripcion)
        salida[ident] = {"nombre": nombre, "grupos": sub.group(1).split(" | ") if sub else [],
                         "ficheros": int(n.group(1)) if n else None}
    return salida


def test_090_rf19_las_cifras_del_c4_las_pone_generar_c4(c4, capsys):
    rc = c4.main(["--comprobar", "--raiz", str(ROOT)])
    assert rc == 0, f"el C4 no está al día con el catálogo: {capsys.readouterr().out.strip()}"


def test_090_rf19_el_comprobador_ve_cada_cifra_desviada_y_escribir_la_arregla(c4, copia, capsys):
    """Recuento tocado a mano, fichero nuevo en el catálogo, spec que vuelve a abrirse y catálogo roto."""
    dsl, html = copia / _FICHEROS[0], copia / _FICHEROS[1]
    original = dsl.read_text(encoding="utf-8")
    componentes = _componentes(original)
    elegido = next(c for c in componentes.values() if c["ficheros"])
    dsl.write_text(original.replace(f'({elegido["ficheros"]} ficheros)', f'({elegido["ficheros"] + 7} ficheros)', 1), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 1
    assert "python tools/generar_c4.py --escribir" in capsys.readouterr().out
    assert c4.main(["--escribir", "--raiz", str(copia)]) == 0
    assert dsl.read_text(encoding="utf-8") == original

    # Un fichero más en un grupo del catálogo: su componente y su nodo en la página suben en uno.
    grupo = elegido["grupos"][0]
    catalogo = copia / _FICHEROS[2]
    texto = catalogo.read_text(encoding="utf-8")
    cabecera = f"### {grupo}\n\n| Fichero | Capa | Specs | Papel |\n| --- | --- | --- | --- |\n"
    assert cabecera in texto, f"el catálogo no trae la tabla del grupo {grupo}"
    catalogo.write_text(texto.replace(cabecera, cabecera + "| `sembrado.py` | Dom | 090 | Sembrado. |\n", 1), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 1
    assert c4.main(["--escribir", "--raiz", str(copia)]) == 0
    nuevo = {c["nombre"]: c["ficheros"] for c in _componentes(dsl.read_text(encoding="utf-8")).values()}
    assert nuevo[elegido["nombre"]] == elegido["ficheros"] + 1
    assert f"label: '{elegido['nombre']}', tech: '{elegido['ficheros'] + 1} ficheros'" in html.read_text(encoding="utf-8")

    # Una spec cumplida que se reabre: su elemento vuelve a «en implementación», con su propiedad «Estado».
    cumplidas = [s for s in re.findall(r'"Spec" "(\d{3})"', original)
                 if re.search(r"^Estado: *cumplida", next((copia / "specs").glob(f"{s}-*/spec.md")).read_text(encoding="utf-8"), re.M)]
    assert cumplidas, "ningún elemento del DSL cita una spec cumplida: el sembrado no puede probar la marca"
    spec = next((copia / "specs").glob(f"{cumplidas[0]}-*/spec.md"))
    spec.write_text(re.sub(r"^Estado: *cumplida", "Estado: aprobada", spec.read_text(encoding="utf-8"), count=1, flags=re.M),
                    encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 1
    assert c4.main(["--escribir", "--raiz", str(copia)]) == 0
    reabierto = dsl.read_text(encoding="utf-8")
    bloque = re.search(rf'tags "([^"]*)"\s*properties \{{([^}}]*)"Spec" "{cumplidas[0]}"', reabierto)
    assert bloque and "en implementación" in bloque.group(1) and '"Estado" "en implementación"' in bloque.group(2)
    # La leyenda da las specs como lista («107, 109») o, si son seguidas, como rango («107 a 111»).
    leyenda = re.search(r"en implementación \(specs ([^)]*)\)", html.read_text(encoding="utf-8")).group(1)
    rango = re.fullmatch(r"(\d+) a (\d+)", leyenda.strip())
    marcadas = set(range(int(rango[1]), int(rango[2]) + 1)) if rango else {int(x) for x in re.findall(r"\d+", leyenda)}
    assert int(cumplidas[0]) in marcadas, (cumplidas[0], leyenda)

    # Sin la sección de ficheros no inventa nada: sale con 2 y dice qué falta.
    catalogo.write_text("# catálogo sin ficheros\n", encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "## Ficheros" in capsys.readouterr().out


def test_090_rf19_cada_subsistema_en_un_solo_componente_del_c4():
    grupos = [g["titulo"] for g in json.loads(MAPA.read_text(encoding="utf-8"))["grupos"]]
    componentes = _componentes(DSL.read_text(encoding="utf-8"))
    asignados = Counter(g for c in componentes.values() for g in c["grupos"])
    assert sorted(set(grupos) - set(asignados)) == [], "grupos de subsistemas.json sin componente en workspace.dsl"
    assert sorted(g for g, n in asignados.items() if n > 1) == [], "grupos en más de un componente"
    assert sorted(set(asignados) - set(grupos)) == [], "«Subsistemas» que no es ningún grupo de subsistemas.json"
    assert sorted(c["nombre"] for c in componentes.values() if not c["grupos"]) == [], "componentes sin «Subsistemas»"


def test_090_rf19_pagina_interactiva_con_los_componentes_del_dsl():
    nodos = set(re.findall(r"^ +c[A-Z]\w*: \{ label: '([^']+)'", HTML.read_text(encoding="utf-8"), flags=re.M))
    dsl = {c["nombre"] for c in _componentes(DSL.read_text(encoding="utf-8")).values()}
    assert sorted(dsl - nodos) == [], f"componentes del DSL que faltan en la página: {sorted(dsl - nodos)}"
    assert sorted(nodos - dsl) == [], f"componentes de la página que no están en el DSL: {sorted(nodos - dsl)}"


def test_090_rf19_enlaces_fijados_a_una_sola_revision_con_rutas_que_existen():
    texto, html = DSL.read_text(encoding="utf-8"), HTML.read_text(encoding="utf-8")
    enlaces = _URL.findall(texto)
    assert enlaces, "workspace.dsl sin enlaces a una revisión"
    revisiones = sorted({r for r, _ in enlaces})
    assert len(revisiones) == 1 and len(revisiones[0]) == 40, f"revisiones fijadas: {revisiones}"
    assert sorted({ruta for _, ruta in enlaces if not (ROOT / ruta).exists()}) == [], "rutas enlazadas que no existen"
    corta = revisiones[0][:8]
    assert f"en la revisión {corta}" in texto.split("\n", 1)[0]
    assert f"(spec 090), revisión {corta}." in html
    # «output/web» es la carpeta de los espacios que crea el programa al correr; no está en el repositorio.
    accesos = sorted({p for p in re.findall(r"path: '([^']+)'", html) if not p.startswith(("http", "output/"))})
    assert [p for p in accesos if not (ROOT / p).exists()] == [], "accesos de la página que no existen"


# ====================================================================== 090:RF-20 a RF-26
def _ast_de(ruta: str):
    import ast
    return ast.parse((ROOT / ruta).read_text(encoding="utf-8"))


def _motores_del_codigo() -> list[str]:
    import ast
    for nodo in _ast_de("src/convertersmartgrid/adaptadores/digital_twin/motores_flujo.py").body:
        if isinstance(nodo, ast.AnnAssign) and getattr(nodo.target, "id", None) == "MOTORES":
            return [ast.literal_eval(k) for k in nodo.value.keys]
    raise AssertionError("motores_flujo.py sin MOTORES")


def _carriles_del_codigo() -> list[str]:
    import ast
    for nodo in _ast_de("src/convertersmartgrid/presentacion/web/jobs.py").body:
        if isinstance(nodo, ast.Assign) and getattr(nodo.targets[0], "id", None) == "LANES":
            return list(ast.literal_eval(nodo.value))
    raise AssertionError("jobs.py sin LANES")


def test_090_rf20_cada_motor_abierto_en_el_dsl_y_en_la_pagina():
    """090:RF-20 — un «Motor <nombre>» y un nodo motor_<nombre> por cada motor de MOTORES, y el contenedor relacionado."""
    dsl, html = DSL.read_text(encoding="utf-8"), HTML.read_text(encoding="utf-8")
    motores = _motores_del_codigo()
    assert motores, "MOTORES vacío"
    assert sorted(m for m in motores if f'"Motor {m}" ' not in dsl) == []
    assert sorted(m for m in motores if not re.search(rf"^\s*motor_{m}: \{{ label:", html, re.M)) == []
    for usuario in ("calibration", "oracle", "pit", "vad", "gisEditor", "twin"):
        assert re.search(rf"^\s*{usuario} -> flowEngines ", dsl, re.M), f"{usuario} no usa los motores abiertos en el DSL"
    assert 'data-view="engines"' in html


@pytest.mark.parametrize("prefijo, nombre, pagina", [("Motor", "newton", "motor"), ("Carril", "red", "lane")])
def test_090_rf20_rf22_el_comprobador_nombra_el_que_falta_o_sobra(c4, copia, capsys, prefijo, nombre, pagina):
    """090:RF-20, RF-22 — sin su propiedad en el DSL, sin su nodo en la página o con uno de más, --comprobar sale con 2."""
    dsl, html = copia / _FICHEROS[0], copia / _FICHEROS[1]
    original_dsl, original_html = dsl.read_text(encoding="utf-8"), html.read_text(encoding="utf-8")
    sin = re.sub(rf'^\s*"{prefijo} {nombre}" .*\n', "", original_dsl, count=1, flags=re.M)
    assert sin != original_dsl
    dsl.write_text(sin, encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    salida = capsys.readouterr().out
    assert f"'{nombre}'" in salida and "faltan" in salida
    dsl.write_text(original_dsl.replace(f'"{prefijo} {nombre}" ', f'"{prefijo} fantasma" "x"\n                    "{prefijo} {nombre}" ', 1),
                   encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "'fantasma'" in capsys.readouterr().out
    dsl.write_text(original_dsl, encoding="utf-8")
    html.write_text(re.sub(rf"^\s*{pagina}_{nombre}: \{{ label:.*\n", "", original_html, count=1, flags=re.M), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert f"'{nombre}'" in capsys.readouterr().out


def test_090_rf21_vnr_de_la_guia_aparte_del_vnr_gis_y_del_vad():
    """090:RF-21 — tres contenedores distintos, cada uno con su grupo de subsistemas y su vista de componentes."""
    dsl = DSL.read_text(encoding="utf-8")
    grupos = {c["nombre"]: c["grupos"] for c in _componentes(dsl).values()}
    assert grupos["VNR de la Guía"] == ["Motor: VNR de la Guía 232-2017 (spec 108)"]
    assert grupos["VAD"] == ["Motor: VAD (estudio de costos de la empresa modelo, spec 108)"]
    assert grupos["VNR-GIS"] == ["VNR-GIS: `adaptadores/entrada/vnr/`"]
    for contenedor, vista in (("vnrGuia", "Componentes-VNR-Guia"), ("vad", "Componentes-VAD"),
                              ("flowEngines", "Componentes-Motores-abiertos")):
        assert re.search(rf"^\s*{contenedor} = container ", dsl, re.M)
        assert f'component {contenedor} "{vista}"' in dsl
    mapa = json.loads(MAPA.read_text(encoding="utf-8"))["grupos"]
    vnr_guia = next(g for g in mapa if g["titulo"].startswith("Motor: VNR de la Guía"))["ficheros"]
    vad = next(g for g in mapa if g["titulo"].startswith("Motor: VAD"))["ficheros"]
    assert vnr_guia and all("vnr" in f for f in vnr_guia) and not any("vnr" in f for f in vad)


def test_090_rf22_cada_carril_del_codigo_en_el_dsl_y_en_la_vista_carriles():
    """090:RF-22 — un «Carril <nombre>» con lo que corre y un nodo lane_<nombre> en la vista «Carriles»."""
    dsl, html = DSL.read_text(encoding="utf-8"), HTML.read_text(encoding="utf-8")
    carriles = _carriles_del_codigo()
    assert sorted(re.findall(r'^\s*"Carril ([^"]+)" "[^"]+"', dsl, re.M)) == sorted(carriles)
    vista = re.search(r"^ {8}lanes: \{(.*?)^ {8}\},", html, re.M | re.S)
    assert vista, "la página sin la vista «lanes»"
    assert sorted(re.findall(r"n\('lane_(\w+)'", vista.group(1))) == sorted(carriles)
    assert 'data-view="lanes"' in html


def test_090_rf23_cada_funcion_citada_por_el_pseudocodigo_existe(c4):
    """090:RF-23 — los diez flujos, cada uno con citas que existen; una cita inventada se nombra."""
    texto = PSEUDO.read_text(encoding="utf-8")
    bloques = c4.pseudocodigo(texto)
    assert [i for i, _, _ in bloques] == ["conversion", "powerfactory", "calibracion", "con-proyecto", "motores", "pit",
                                         "vad", "vnr-guia", "carriles", "asistente", "aprendizaje", "madrl",
                                         "flujo-real", "pide-por-anio",
                                         # 07-12: el cuadre de la máxima (091), el escudo de reglas de los agentes
                                         # (ADR-014), la recompensa del PIDE (114:RF-123 a RF-126) y el unifilar (ADR-015).
                                         "cuadre-maxima", "escudo-agentes", "recompensa-pide", "unifilar-elk"]
    for ident, _, codigo in bloques:
        assert c4.citas(codigo), f"el bloque {ident} no cita ninguna función"
    assert c4.citas_sin_codigo(texto, ROOT) == []
    sembrado = texto + "\n`src/convertersmartgrid/aplicacion/batch.py::no_existe` y `tools/no_hay.py::main`\n"
    assert c4.citas_sin_codigo(sembrado, ROOT) == ["src/convertersmartgrid/aplicacion/batch.py::no_existe",
                                                   "tools/no_hay.py::main"]
    metodo = "`src/convertersmartgrid/presentacion/web/jobs.py::JobManager.no_existe`"
    assert c4.citas_sin_codigo(metodo, ROOT) == ["src/convertersmartgrid/presentacion/web/jobs.py::JobManager.no_existe"]


def test_090_rf23_rf24_comprobar_falla_con_una_cita_rota_o_una_pagina_con_otro_pseudocodigo(c4, copia, capsys):
    """090:RF-23, RF-24 — la página lleva el pseudocódigo del fichero; tocado a mano, --comprobar sale con 1 y --escribir lo repone."""
    html, pseudo = copia / _FICHEROS[1], copia / _FICHEROS[4]
    original = html.read_text(encoding="utf-8")
    for ident, _, _ in c4.pseudocodigo(pseudo.read_text(encoding="utf-8")):
        assert f'<details id="pseudo-{ident}" class="c4-pseudo-block">' in original
    assert "pseudo: ['motores']" in original and "openPseudo(view.pseudo" in original
    html.write_text(original.replace("resolver_con", "resolver_otro", 1), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 1
    assert "python tools/generar_c4.py --escribir" in capsys.readouterr().out
    assert c4.main(["--escribir", "--raiz", str(copia)]) == 0
    assert html.read_text(encoding="utf-8") == original
    texto = pseudo.read_text(encoding="utf-8")
    pseudo.write_text(texto.replace("::resolver_con", "::resolver_otro", 1), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "resolver_otro" in capsys.readouterr().out


def test_090_rf25_arquitectura_dice_los_carriles_del_codigo_y_enlaza_el_pseudocodigo():
    """090:RF-25 — la cifra de los carriles y sus nombres son los de LANES; motores, PIT, VAD y VNR explicados."""
    texto = (ROOT / "docs" / "ARQUITECTURA.md").read_text(encoding="utf-8")
    carriles = _carriles_del_codigo()
    # 002:RF-40: un carril por módulo desde el 2026-12-04.
    palabras = {4: "Cuatro", 5: "Cinco", 6: "Seis", 7: "Siete", 8: "Ocho", 15: "Quince", 16: "Dieciséis", 17: "Diecisiete"}
    vineta = re.search(r"^- \*\*(\w+) carriles\*\*, cada uno con un hilo:(.*?)(?=^- )", texto, re.M | re.S)
    assert vineta and vineta.group(1) == palabras[len(carriles)], "la cifra de carriles de ARQUITECTURA.md no es la del código"
    assert sorted(re.findall(r"`(\w+)` \(", vineta.group(2))) == sorted(carriles)
    seccion = texto.split("## Motores abiertos, módulos regulatorios, carriles y pseudocódigo", 1)
    assert len(seccion) == 2, "ARQUITECTURA.md sin la sección de motores, módulos regulatorios y pseudocódigo"
    for termino in ("architecture/pseudocodigo.md", "Motores abiertos de flujo", "**PIT**", "**VAD**", "VNR de la Guía 232-2017"):
        assert termino in seccion[1], termino


def test_090_rf26_exportacion_del_c4_con_una_pagina_por_vista_y_por_bloque(c4):
    """090:RF-26 — cada pestaña tiene su vista, y el PDF versionado tiene una portada, una página por vista y otra por bloque."""
    from pypdf import PdfReader

    pagina = HTML.read_text(encoding="utf-8")
    assert c4.vistas_sin_pestana(pagina) == []
    assert c4.vistas_sin_pestana(pagina.replace("        lanes: {\n", "        carriles_x: {\n", 1)) == ["lanes"]
    assert (ROOT / "frontend" / "scripts" / "exportar-c4.mjs").is_file()
    vistas = list(dict.fromkeys(re.findall(r'data-view="([^"]+)"', pagina)))
    bloques = c4.pseudocodigo(PSEUDO.read_text(encoding="utf-8"))
    pdf = PdfReader(str(ROOT / "docs" / "architecture" / "plano_flujo_arquitectura_converter_smart_grid.pdf"))
    assert len(pdf.pages) == 1 + len(vistas) + len(bloques), "el PDF no se regeneró con node frontend/scripts/exportar-c4.mjs"
    # El 25-11 el PDF tenía sus 21 páginas y las vistas en blanco: solo el icono de imagen rota, de 14 px. Cada vista
    # lleva su imagen con el ancho de una vista dibujada.
    sin_imagen = [i for i in range(1, 1 + len(vistas)) if max((im.image.width for im in pdf.pages[i].images), default=0) < 600]
    assert sin_imagen == [], f"páginas de vista del PDF sin imagen: {sin_imagen}"
    texto = " ".join(p.extract_text() or "" for p in pdf.pages)
    for _, titulo, _ in bloques:
        assert titulo.split(" ")[0] in texto
    for vista in vistas:
        assert (ROOT / "docs" / "architecture" / f"c4_vista_{vista}.png").is_file(), vista


# ====================================================================== 090:RF-27 a RF-29
def _asignacion(ruta: str, nombre: str):
    import ast
    for nodo in _ast_de(ruta).body:
        objetivo = nodo.targets[0] if isinstance(nodo, ast.Assign) else getattr(nodo, "target", None)
        if getattr(objetivo, "id", None) == nombre:
            return ast.literal_eval(nodo.value)
    return None


def _familias_del_codigo() -> list[str]:
    return list(_asignacion("src/convertersmartgrid/dominio/contratos_aprendizaje.py", "ORDEN_MODELOS"))


def _agentes_del_codigo() -> list[str]:
    salida = []
    for ruta in sorted((ROOT / "src/convertersmartgrid/adaptadores").glob("*_politica.py")):
        rel = ruta.relative_to(ROOT).as_posix()
        if _asignacion(rel, "FAMILIA") and _asignacion(rel, "NOMBRE_METODO"):
            salida.append(_asignacion(rel, "FAMILIA"))
    return salida


def test_090_rf27_cada_familia_y_agente_del_codigo_en_el_catalogo_el_dsl_y_la_pagina(c4):
    """090:RF-27 — ORDEN_MODELOS y cada política MADRL: en el catálogo, un componente con su código y un nodo en la página."""
    familias, agentes = _familias_del_codigo(), _agentes_del_codigo()
    assert {"masac", "mappo_gat"} <= set(agentes), agentes
    catalogo = (ROOT / "docs" / "ARQUITECTURA_CATALOGO.md").read_text(encoding="utf-8")
    linea = re.search(r"^### Agentes MADRL\n\n(.+)$", catalogo, re.M)
    assert linea and sorted(re.findall(r"`([^`/]+)` \(", linea.group(1))) == sorted(agentes)
    dsl, html = DSL.read_text(encoding="utf-8"), HTML.read_text(encoding="utf-8")
    elementos = c4.elementos_ia(dsl)
    assert sorted(n for n, e in elementos.items() if e["tipo"] == "familia") == sorted(familias)
    assert sorted(n for n, e in elementos.items() if e["tipo"] == "agente") == sorted(agentes)
    for nombre, e in elementos.items():
        assert e["tech"], f"{nombre} sin tecnología"
        assert (ROOT / e["props"]["Código"]).is_file(), f"{nombre}: {e['props'].get('Código')}"
    assert sorted(re.findall(r"^\s*fam_(\w+): \{ label:", html, re.M)) == sorted(familias)
    assert sorted(re.findall(r"^\s*agt_(\w+): \{ label:", html, re.M)) == sorted(agentes)
    for nombre in ("MASAC", "MAPPO-GAT", "PINN", "GRU", "QLoRA", "Ollama", "Optuna", "NSGA-II", "PNL", "Colab"):
        assert nombre in dsl and nombre in html, nombre


def test_090_rf27_relaciones_del_ciclo_de_colab_y_de_los_agentes(c4):
    """090:RF-27 — búfer → ciclo → puertas → registro → en uso, Colab con evaluación local, agentes con oráculo,
    pronóstico y LLM, y el oráculo antes de calibrar; y la vuelta de Colab y los agentes fuera del registro, dichos."""
    dsl = DSL.read_text(encoding="utf-8")
    relaciones = set(re.findall(r'^\s*(\w+) -> (\w+) "', dsl, re.M))
    agentes = [e["id"] for e in c4.elementos_ia(dsl).values() if e["tipo"] == "agente"]
    for a, b in c4.RELACIONES_DSL:
        for origen in (agentes if a == "agente" else [a]):
            assert (origen, b) in relaciones, f"{origen} -> {b}"
    vuelta = re.search(r'^\s*pzColab -> pzEvalLocal "([^"]+)"', dsl, re.M).group(1)
    assert "manual" in vuelta.lower(), "la vuelta desde Colab es manual y el C4 debe decirlo"
    assert not any(b == "pzRegistro" for a, b in relaciones if a in agentes), "los agentes no están en el registro"


@pytest.mark.parametrize("quitar, nombre", [('"Familia" "pinn"', "pinn"), ('"Agente" "masac"', "masac")])
def test_090_rf27_el_comprobador_nombra_la_familia_o_el_agente_que_falta(c4, copia, capsys, quitar, nombre):
    """090:RF-27 — sin su componente en el DSL o sin su nodo en la página, --comprobar sale con 2 y lo nombra."""
    dsl, html = copia / _FICHEROS[0], copia / _FICHEROS[1]
    original_dsl, original_html = dsl.read_text(encoding="utf-8"), html.read_text(encoding="utf-8")
    assert quitar in original_dsl
    dsl.write_text(original_dsl.replace(quitar, '"Otra" "x"', 1), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert f"'{nombre}'" in capsys.readouterr().out
    dsl.write_text(original_dsl, encoding="utf-8")
    prefijo = "fam" if "Familia" in quitar else "agt"
    html.write_text(re.sub(rf"^\s*{prefijo}_{nombre}: \{{ label:.*\n", "", original_html, count=1, flags=re.M), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert f"'{nombre}'" in capsys.readouterr().out
    html.write_text(original_html, encoding="utf-8")
    dsl.write_text(re.sub(r'^\s*pzRegistro -> pzEnUso .*\n', "", original_dsl, count=1, flags=re.M), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "pzRegistro -> pzEnUso" in capsys.readouterr().out


def test_090_rf28_estado_real_de_cada_familia_y_agente_en_el_dsl_la_pagina_y_la_arquitectura(c4):
    """090:RF-28 — el fichero de estado cubre cada familia y agente con un estado conocido, y el C4 dice el mismo."""
    real = json.loads((ROOT / "docs" / "architecture" / "estado_inteligencia.json").read_text(encoding="utf-8"))
    elementos = real["elementos"]
    assert sorted(elementos) == sorted(_familias_del_codigo() + _agentes_del_codigo())
    assert all(e["estado"] in c4.ESTADOS and e["evidencia"] and e["en_uso"] for e in elementos.values())
    dsl, html = DSL.read_text(encoding="utf-8"), HTML.read_text(encoding="utf-8")
    for nombre, e in c4.elementos_ia(dsl).items():
        assert e["props"]["Estado real"] == elementos[nombre]["estado"], nombre
    for prefijo, nombre, estado in re.findall(r"^\s*(fam|agt)_(\w+): \{.*estado: '([^']*)'", html, re.M):
        assert estado == elementos[nombre]["estado"], nombre
    arquitectura = (ROOT / "docs" / "ARQUITECTURA.md").read_text(encoding="utf-8")
    tabla = arquitectura.split("<!-- estado-inteligencia:inicio -->", 1)[1].split("<!-- estado-inteligencia:fin -->", 1)[0]
    for nombre, e in elementos.items():
        assert f"| `{nombre}` |" in tabla and e["estado"] in tabla, nombre


def _registro(raiz: Path, modelo: str, puntero: str, estado: str, decision: dict) -> None:
    ident = (modelo + puntero).encode().hex()[:64].ljust(64, "0")
    carpeta = raiz / "model_registry" / modelo
    (carpeta / "candidates" / ident).mkdir(parents=True)
    (carpeta / "candidates" / ident / "decision.json").write_text(json.dumps(decision), encoding="utf-8")
    (carpeta / puntero).write_text(json.dumps({"candidate_id": ident, "status": estado}), encoding="utf-8")


def test_090_rf28_el_estado_sale_del_registro_de_los_punteros_y_del_ultimo_ciclo(c4, tmp_path):
    """090:RF-28 — cada regla, sembrada: en uso, rechazado, bloqueado por el ciclo, aprobado sin puntero, sin corrida,
    error de entorno con Colab pendiente, uso provisional del usuario y agentes en sombra."""
    asistente, gemelo = tmp_path / "_asistente", tmp_path / "_digital_twin"
    _registro(asistente, "clasificador", "active.json", "PROMOVIDO", {"status": "PROMOVIDO"})
    _registro(asistente, "clasificador", "latest.json", "RECHAZADO", {"status": "RECHAZADO", "fallos": ["acierto bajo"]})
    _registro(asistente, "evolutivos", "latest.json", "RECHAZADO", {"status": "RECHAZADO", "reason": "sin contraste"})
    _registro(asistente, "pronostico_cabecera", "latest.json", "PROMOVIDO", {"status": "PROMOVIDO"})
    _registro(asistente, "qlora", "latest.json", "ERROR_ENTORNO", {"status": "ERROR_ENTORNO", "fallos": ["memoria"]})
    _registro(asistente, "pinn", "latest.json", "PROMOVIDO", {"status": "PROMOVIDO"})
    (gemelo / "modelos").mkdir(parents=True)
    (gemelo / "modelos" / "promovido.json").write_text(json.dumps({"version": "20261130-0bf4"}), encoding="utf-8")
    (asistente / "modelos" / "ordenes").mkdir(parents=True)
    (asistente / "modelos" / "ordenes" / "promovido.json").write_text(json.dumps({"version": "prov-8fd8"}), encoding="utf-8")
    ciclo = asistente / "aprendizaje" / "ciclos" / ("c" * 64)
    (ciclo / "etapas").mkdir(parents=True)
    (ciclo / "ciclo.json").write_text(json.dumps({"etapas": [
        {"model": "transformer", "status": "RECHAZADO", "reason": "acierto 0.714 bajo 0.95"},
        {"model": "pinn", "status": "BLOQUEADO_POR_DATOS"}]}), encoding="utf-8")
    (ciclo / "etapas" / "pinn.json").write_text(json.dumps({"status": "BLOQUEADO_POR_DATOS", "motivo": "3 episodios"}),
                                                encoding="utf-8")
    real = c4.estado_real(asistente, None, ROOT, _familias_del_codigo(), ["masac", "mappo_gat"])["elementos"]
    assert real["clasificador"]["estado"] == c4.EN_USO
    assert real["evolutivos"]["estado"] == c4.RECHAZADO and "sin contraste" in real["evolutivos"]["evidencia"]
    assert real["gru"]["estado"] == c4.APROBADO
    assert real["embeddings"]["estado"] == c4.SIN_CORRIDA
    assert real["pinn"]["estado"] == c4.BLOQUEADO and real["pinn"]["en_uso"].startswith("20261130-0bf4")
    assert real["transformer"]["estado"] == c4.RECHAZADO and "provisional" in real["transformer"]["en_uso"]
    # La QLoRA sin memoria en esta máquina se cierra en Colab si su spec tiene una tarea de Colab abierta.
    colab = any("[Colab]" in t for t in c4._tareas_abiertas(ROOT, c4.SPECS_DE["qlora"]))
    assert real["qlora"]["estado"] == (c4.PENDIENTE_COLAB if colab else c4.SIN_CORRIDA)
    assert real["masac"]["estado"] == real["mappo_gat"]["estado"] == c4.EN_SOMBRA


def test_090_rf28_la_evidencia_se_nombra_igual_con_los_datos_por_tipos(c4, tmp_path, monkeypatch):
    """090:RF-28, 065:RF-29 — la evidencia se cita por su ruta lógica, la misma con la disposición de antes y con los
    tipos separados. El 2026-12-06 la puerta generó «latest.json» a secas (el registro en ``datos/modelos``) donde el
    árbol decía «_asistente/model_registry/evolutivos/latest.json», y las tres pruebas del C4 al día cayeron."""
    from convertersmartgrid.dominio.runtime_paths import ruta_componente

    def sembrar(asistente: Path, registro: Path, modelos_gemelo: Path) -> dict:
        _registro(registro.parent, "evolutivos", "latest.json", "RECHAZADO", {"status": "RECHAZADO", "reason": "x"})
        modelos_gemelo.mkdir(parents=True)
        (modelos_gemelo / "promovido.json").write_text(json.dumps({"version": "20261130-0bf4"}), encoding="utf-8")
        return c4.estado_real(asistente, None, ROOT, _familias_del_codigo(), ["masac"])["elementos"]

    for variable in ("CSG_ASISTENTE_DATA", "CSG_TWIN_DATA", "CSG_WEB_DATA"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("CSG_DATOS", str(tmp_path / "datos"))
    antes = tmp_path / "web" / "_asistente"
    de_antes = sembrar(antes, antes / "model_registry", tmp_path / "web" / "_digital_twin" / "modelos")
    por_tipos = sembrar(ruta_componente("_asistente"), ruta_componente("_asistente", "model_registry"),
                        ruta_componente("_digital_twin", "modelos"))
    assert ruta_componente("_asistente", "model_registry").parent != ruta_componente("_asistente")
    assert "_asistente/model_registry/evolutivos/latest.json: RECHAZADO" in por_tipos["evolutivos"]["evidencia"]
    assert por_tipos["pinn"]["en_uso"] == de_antes["pinn"]["en_uso"] == "20261130-0bf4 (_digital_twin/modelos/promovido.json)"
    for familia in ("evolutivos", "pinn"):
        assert por_tipos[familia]["evidencia"] == de_antes[familia]["evidencia"]


def test_090_rf29_cada_carril_con_sus_elementos_y_sus_tipos_de_trabajo(c4, copia, capsys):
    """090:RF-29 — una relación «Ejecuta en el carril X» por carril, con los tipos de CARRIL_DE_TIPO; sin ella, se nombra."""
    dsl = DSL.read_text(encoding="utf-8")
    carriles, de_tipo = _carriles_del_codigo(), _asignacion("src/convertersmartgrid/presentacion/web/jobs.py", "CARRIL_DE_TIPO")
    hallados = re.findall(r'^\s*jobs -> (\w+) "Ejecuta en el carril (\w+)" "tipos: ([^"]*)"', dsl, re.M)
    assert sorted({c for _, c, _ in hallados}) == sorted(carriles)
    for _, carril, tipos in hallados:
        esperados = {t for t, c in de_tipo.items() if c == carril}
        assert esperados <= set(tipos.split(", ")), carril
    for carril, destinos in (("gemelo", {"twin", "forecast"}), ("agentes", {"agtMasac", "agtMappoGat"}),
                             ("aprendizaje", {"pzCiclo", "pzColab"}), ("datos", {"cloudConn", "workspaceStore"})):
        assert destinos <= {d for d, c, _ in hallados if c == carril}, carril
    copia_dsl = copia / _FICHEROS[0]
    copia_dsl.write_text(re.sub(r'^\s*jobs -> \w+ "Ejecuta en el carril control".*\n', "", dsl, flags=re.M), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "'control'" in capsys.readouterr().out


def test_090_rf29_la_memoria_como_almacenes_y_el_aprendizaje_de_punta_a_punta(c4):
    """090:RF-29 — cada almacén con quien escribe y quien lee, y la vista «Aprendizaje» en el orden del código."""
    dsl = DSL.read_text(encoding="utf-8")
    relaciones = re.findall(r'^\s*(\w+) -> (\w+) "', dsl, re.M)
    for almacen in c4.ALMACENES:
        assert re.search(rf"^\s*{almacen} = container ", dsl, re.M), almacen
        assert any(b == almacen for _, b in relaciones) and any(a == almacen for a, _ in relaciones), almacen
    vista = c4._dynamic(dsl, "Aprendizaje")
    assert vista and "10 episodios o 20 órdenes" in vista
    pasos = [b for _, b in re.findall(r'^\s*(\w+) -> (\w+) "', vista, re.M) if b in c4.PASOS_APRENDIZAJE]
    assert list(dict.fromkeys(pasos)) == list(c4.PASOS_APRENDIZAJE)
    html = HTML.read_text(encoding="utf-8")
    assert 'data-view="learning"' in html


# ---------------------------------------------------------------------- 05-12: el diseño real, sin textos cortados
def test_090_rf30_ningun_texto_se_sale_de_su_caja_y_el_comprobador_ve_el_que_no_cabe(c4):
    """090:RF-30 — cada caja de cada vista cabe con su texto partido como lo parte la página; uno largo se nombra."""
    pagina = HTML.read_text(encoding="utf-8")
    assert c4.textos_que_no_caben(pagina) == []
    largo = "Fuente TXT con un rótulo tan largo que ninguna caja de la vista de contexto lo puede llevar en tres líneas"
    sembrada = pagina.replace("label: 'Fuente TXT'", f"label: '{largo}'", 1)
    assert any("txtSource" in f for f in c4.textos_que_no_caben(sembrada))


@pytest.mark.parametrize("ruta, ancho", [("src/convertersmartgrid/presentacion/web/agente_sombra_api.py", 18),
                                         ("src/convertersmartgrid/adaptadores/oraculo_calibracion.py", 16),
                                         ("output/web", 30)])
def test_090_rf30_la_ruta_se_abrevia_por_carpetas_sin_puntos_suspensivos(c4, ruta, ancho):
    """090:RF-30 — la ruta de una caja cabe en su ancho, sin «…» y con el nombre del fichero entero."""
    lineas = c4.ruta_corta(ruta, ancho)
    assert all(len(x) <= ancho for x in lineas) or len(lineas) == 1 and lineas[0] == ruta
    assert not any("…" in x or "..." in x for x in lineas)
    assert "".join(lineas).endswith(ruta.rsplit("/", 1)[-1])


def test_090_rf31_contexto_con_las_tres_fuentes_drive_correo_y_colab(c4, copia, capsys):
    """090:RF-31 — TXT, Access y VNR-GIS en el contexto y en el DSL; sin una, ``--comprobar`` la nombra."""
    pagina = HTML.read_text(encoding="utf-8")
    contexto = [i for i, _w, _h in c4.vistas_de_pagina(pagina)["context"]]
    assert set(c4.FUENTES_PAGINA) <= set(contexto)
    assert {"powerfactory", "cloud", "mail", "colabExt"} <= set(contexto)
    nodos = c4.nodos_de_pagina(pagina)
    assert nodos["cloud"]["label"] == "Google Drive" and "Opcional" in nodos["mail"]["tech"]
    assert "licencia" in nodos["powerfactory"]["tech"]
    dsl = DSL.read_text(encoding="utf-8")
    for f in c4.FUENTES_DSL:
        assert re.search(rf"^\s*{f} = softwareSystem ", dsl, re.M), f
    ruta = copia / "docs/architecture/arquitectura-interactiva-c4.html"
    ruta.write_text(ruta.read_text(encoding="utf-8").replace("n('mdbSource'", "n('mdbSourceX'"), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "mdbSource" in capsys.readouterr().out


def test_090_rf32_vista_del_flujo_real_en_su_orden_con_su_carril(c4, copia, capsys):
    """090:RF-32 — los pasos del flujo en su orden, cada uno con un carril de ``LANES``; dos cambiados se nombran."""
    pagina = HTML.read_text(encoding="utf-8")
    nodos = c4.nodos_de_pagina(pagina)
    pasos = [i for i, _w, _h in c4.vistas_de_pagina(pagina)["flujo"]]
    assert len(pasos) == len(c4.PASOS_FLUJO)
    carriles = _carriles_del_codigo()
    for p in pasos:
        assert re.match(r"Carril (\w+) · ", nodos[p]["tech"]).group(1) in carriles, p
    for modulo in ("escaneo", "proyeccion", "casosAnio", "oraculoEscalera"):
        assert modulo in nodos and re.search(rf"^\s*{modulo} = container ", DSL.read_text(encoding="utf-8"), re.M), modulo
    ruta = copia / "docs/architecture/arquitectura-interactiva-c4.html"
    texto = ruta.read_text(encoding="utf-8")
    texto = texto.replace("label: '1. Fuente'", "label: '@@'").replace("label: '2. Conversión'", "label: '1. Fuente'")
    ruta.write_text(texto.replace("label: '@@'", "label: '2. Conversión'"), encoding="utf-8")
    assert c4.main(["--comprobar", "--raiz", str(copia)]) == 2
    assert "flujo" in capsys.readouterr().out


def test_090_rf33_las_rutas_del_c4_salen_del_codigo(c4):
    """090:RF-33 — las rutas de ``presentacion/web/`` (app.py y sus routers) contadas en el código son las del C4."""
    decorador = re.compile(r"^\s*@\w+\.(?:get|post|put|patch|delete|websocket)\(", re.M)
    web = ROOT / "src/convertersmartgrid/presentacion/web"
    total = sum(len(decorador.findall(f.read_text(encoding="utf-8"))) for f in web.glob("*.py"))
    c = c4.cifras(ROOT)
    assert int(c["rutas"]) == total
    assert f"FastAPI, {total} + {c['rutas_vnr']} rutas" in HTML.read_text(encoding="utf-8")


def _raiz_de_imagenes(c4, tmp_path: Path) -> Path:
    """Las entradas del dibujo, una PNG por pestaña, el PDF y su registro, como los deja la exportación."""
    import hashlib

    for rel in c4.ENTRADAS_IMAGENES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    carpeta = tmp_path / "docs/architecture"
    vistas = {}
    for v in dict.fromkeys(re.findall(r'data-view="([^"]+)"', HTML.read_text(encoding="utf-8"))):
        (carpeta / f"c4_vista_{v}.png").write_bytes(v.encode())
        vistas[v] = {"png": f"c4_vista_{v}.png", "sha256": hashlib.sha256(v.encode()).hexdigest(), "fallos": []}
    (carpeta / "plano_flujo_arquitectura_converter_smart_grid.pdf").write_bytes(b"%PDF")
    (tmp_path / c4.EXPORTACION).write_text(json.dumps({
        "huella": c4.huella_imagenes(tmp_path), "vistas": vistas,
        "pdf": {"sha256": hashlib.sha256(b"%PDF").hexdigest()}}), encoding="utf-8")
    return tmp_path


def test_090_rf35_las_imagenes_versionadas_corresponden_a_su_diseno(c4, capsys):
    """090:RF-35 — las PNG y el PDF del repositorio son los de la huella de sus entradas."""
    rc = c4.main(["--comprobar-imagenes", "--raiz", str(ROOT)])
    assert rc == 0, capsys.readouterr().out


def test_090_rf35_una_entrada_cambiada_sin_redibujar_falla_la_frescura(c4, tmp_path, capsys):
    """090:RF-35 — con la misma huella pasa; un cambio en el DSL, una PNG tocada o una vista sin PNG fallan."""
    raiz = _raiz_de_imagenes(c4, tmp_path)
    assert c4.imagenes_viejas(raiz) == []
    dsl = raiz / "docs/architecture/workspace.dsl"
    dsl.write_text(dsl.read_text(encoding="utf-8") + "\n// cambio\n", encoding="utf-8")
    assert c4.main(["--comprobar-imagenes", "--raiz", str(raiz)]) == 1
    salida = capsys.readouterr().out
    assert "huella" in salida and "exportar-c4.mjs" in salida
    raiz = _raiz_de_imagenes(c4, tmp_path / "otra")
    (raiz / "docs/architecture/c4_vista_flujo.png").write_bytes(b"otra")
    assert any("c4_vista_flujo.png" in f for f in c4.imagenes_viejas(raiz))
    (raiz / "docs/architecture/c4_vista_flujo.png").unlink()
    assert any("c4_vista_flujo.png" in f for f in c4.imagenes_viejas(raiz))


def test_090_rf35_la_huella_no_depende_de_los_saltos_de_linea(c4, tmp_path):
    """090:RF-35 — un checkout con CRLF da la misma huella: la CI de Windows no ve imágenes viejas que no lo son."""
    raiz = _raiz_de_imagenes(c4, tmp_path)
    huella = c4.huella_imagenes(raiz)
    pseudo = raiz / "docs/architecture/pseudocodigo.md"
    pseudo.write_bytes(pseudo.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert c4.huella_imagenes(raiz) == huella


def test_090_rf34_con_la_misma_huella_no_se_redibuja():
    """090:RF-34 — ``exportar-c4.mjs --si-cambia`` con las imágenes al día no abre el navegador ni toca ninguna PNG."""
    import subprocess

    node = shutil.which("node")
    assert node, "090:RF-34 pide Node, el mismo que dibuja las imágenes"
    pngs = sorted((ROOT / "docs/architecture").glob("c4_vista_*.png"))
    antes = {p: p.stat().st_mtime_ns for p in pngs}
    r = subprocess.run([node, "frontend/scripts/exportar-c4.mjs", "--si-cambia"], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "no se redibujan" in r.stdout
    assert {p: p.stat().st_mtime_ns for p in pngs} == antes


def test_090_rf34_los_ganchos_regeneran_el_c4_y_sus_imagenes_por_huella():
    """090:RF-34 — el gancho de commit y el de fusión ponen al día el C4, su estado y sus imágenes, sin parar el commit."""
    gancho = (ROOT / ".githooks/regenerar.sh").read_text(encoding="utf-8")
    for orden in ("tools/generar_c4.py --escribir", "--estado-desde", "exportar-c4.mjs --si-cambia", "git add -- \"$f\""):
        assert orden in gancho, orden
    assert "Aviso: sin Node" in gancho and gancho.rstrip().endswith("exit 0")
    assert "CSG_C4_DESDE=HEAD^1" in (ROOT / ".githooks/post-merge").read_text(encoding="utf-8")
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "tools/generar_c4.py --comprobar-imagenes" in ci
