"""F-113 del F-100: los usuarios libres con su medición y las demandas incorporadas del bloque (spec 107, RF-229).

Por qué. En la modificación 2025 del área de referencia, el F-113 tiene dos bloques: 271 filas de usuarios con medición
propia (su máxima, sus coincidentes con la máxima de su SET, de su sistema, de su devanado y del SEIN, y su energía del
año) y 62 de demandas incorporadas (la potencia pedida en su factibilidad, con los factores de su barra). Copiarlos del
periodo anterior repetía usuarios que ya no están y medidas de otro año. Aquí salen de lo que el conversor ya tiene:

- **con medición**: los libros mensuales de clientes importantes del año base (``demanda_medida.leer_clientes``: su
  POT y su EA de cada mes; ``curvas_de_clientes``: su curva de 15 minutos). La máxima es la mayor POT del año y la
  energía la suma de las EA, solo con los doce meses. Las coincidentes son su potencia en el instante de la máxima de su
  barra, de su SET y de su sistema, que dan las curvas de «Registros» del mismo libro nuevo, y en el instante de la
  máxima del SEIN que declara el operador en los ajustes;
- **incorporadas**: el libro de cargas nuevas del espacio (``cargas_pf.leer_nuevas``), con los factores de la curva de
  su barra: FPHMS (su valor en la máxima del sistema), FCP (en la de su SET), FS (en la del SEIN) y FC (media sobre
  máxima), todos sobre su máxima. Una ampliación entra como su propia fila con lo que pide, como en el formato entregado.

Cada usuario se casa por su código (NIS o suministro) y se ubica por su alimentador: la estructura da su SET y su
sistema, y el libro de medidores la tensión del alimentador, con la que se elige la barra de «Registros». Lo que no se
puede saber (un alimentador fuera de la estructura, una barra que «Registros» no midió, la máxima del SEIN sin declarar,
un mes sin libro) queda vacío con su motivo, nunca con el valor del periodo anterior. Lo que se escribió y de dónde sale
queda en el informe ``f113.json`` junto al libro.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from . import f100_barras as fb
from . import formatos_plantilla as fp

#: Qué es cada columna de entrada del F-113, por su cabecera (sin tildes, en minúsculas).
COLUMNAS = (('fphms', r'^fphms\b'), ('fcp', r'^fcp\b'), ('fs', r'^fs\b'), ('fc', r'^fc$'),
            ('tension', r'\btension\b'), ('maxima', r'\bmaxima\b'), ('coinc_sein', r'\bmax sein\b'),
            ('coinc_set', r'\bmax set\b'), ('coinc_se', r'\bmax se\b'), ('coinc_dev', r'\bdevanado\b'),
            ('energia', r'\benergia\b'))
#: Las columnas de rótulo de cada fila, por el texto de su cabecera.
ROTULOS = (('sistema', 'sistema'), ('set', 'subestacion'), ('barra', 'barra'), ('nombre', 'nombre'))


def columnas_del_formato(h: fp.Hoja) -> dict[str, int]:
    """Campo → número de columna de entrada, por su cabecera."""
    salida: dict[str, int] = {}
    for col in h.columnas_entrada:
        texto = fp.normal(col.cabecera)
        campo = next((k for k, patron in COLUMNAS if k not in salida and re.search(patron, texto)), None)
        if campo:
            salida[campo] = fp.numero(col.letra)
    return salida


def columnas_de_rotulo(ws: Any, hasta: int) -> dict[str, int]:
    """Campo de rótulo → columna, por los textos de la cabecera (filas anteriores a los datos)."""
    salida: dict[str, int] = {}
    for c in range(1, 8):
        textos = ' '.join(fp.normal(ws.cell(r, c).value) for r in range(1, hasta) if isinstance(ws.cell(r, c).value, str))
        for campo, palabra in ROTULOS:
            if campo not in salida and re.search(rf'\b{palabra}\b', textos):
                salida[campo] = c
                break
    return salida


def _maximo(curva: Mapping[datetime, float]) -> tuple[datetime, float] | None:
    return max(curva.items(), key=lambda kv: (kv[1], -kv[0].timestamp())) if curva else None


def _sumar(curvas: Iterable[Mapping[datetime, float]]) -> dict[datetime, float]:
    total: dict[datetime, float] = defaultdict(float)
    for curva in curvas:
        for t, v in curva.items():
            total[t] += v
    return dict(total)


def _en(curva: Mapping[datetime, float], t: datetime, paso: timedelta) -> float | None:
    """El valor de la curva en el instante, o en el registro más cercano dentro de un intervalo (un libro marca el
    inicio del intervalo y otro su final)."""
    if t in curva:
        return curva[t]
    for d in (paso, -paso):
        if t + d in curva:
            return curva[t + d]
    return None


class Barras:
    """Las barras de «Registros» del libro nuevo: su curva de potencia, sus alimentadores y la máxima de cada barra,
    SET y sistema."""

    def __init__(self, datos: Mapping[str, Any], estructura: Any) -> None:
        self.curvas: dict[str, dict[datetime, float]] = dict(datos.get('curvas_kw') or {})
        self.kv_alimentador: dict[str, float] = dict(datos.get('kv_alimentador') or {})
        self.paso: timedelta = datos.get('paso') or timedelta(minutes=15)
        self.columnas = [c for c in datos.get('columnas') or () if c.get('magnitud') == 'kw']
        self.codigos: dict[str, dict[str, str]] = dict(datos.get('codigos') or {})
        self.sein: datetime | None = datos.get('sein')
        self.estructura = estructura
        self._max: dict[tuple[str, str], tuple[datetime, float] | None] = {}

    def de_alimentador(self, alimentador: str) -> tuple[dict[str, Any] | None, str]:
        """La barra del alimentador: la que lo lista entre los suyos o, si no, la única de su SET con su tensión."""
        a = self.estructura.alimentador(alimentador) if self.estructura is not None else None
        if a is None:
            return None, f'el alimentador {alimentador} no está en la estructura de la empresa'
        propias = [c for c in self.columnas if alimentador in (c.get('alimentadores') or ())]
        if len(propias) == 1:
            return propias[0], ''
        kv = self.kv_alimentador.get(alimentador)
        en_set = [c for c in self.columnas if c.get('set_codigo') == a.set_codigo]
        mismas = [c for c in en_set if kv is not None and c.get('kv') is not None and abs(c['kv'] - kv) < 0.05]
        if len(mismas) == 1:
            return mismas[0], ''
        if len(mismas) > 1:
            # 107:RF-334: sin barra, su demanda no suma en ninguna hoja. Va a la de mayor máxima, y se dice.
            mayor = max(mismas, key=lambda c: ((_maximo(self.curvas.get(c['letra']) or {}) or (None, 0.0))[1], c['letra']))
            return mayor, (f'{alimentador}: {len(mismas)} barras de {a.set_codigo} a {kv:g} kV; va a la de mayor máxima '
                           f'({(self.codigos.get(mayor["letra"]) or {}).get("codigo") or mayor["letra"]}), por confirmar')
        if not en_set:
            return None, f'«Registros» no tiene ninguna barra de la SET {a.set_codigo} ({alimentador})'
        return None, (f'{alimentador}: ninguna barra de {a.set_codigo} a '
                      f'{kv if kv is not None else "¿?"} kV en «Registros»')

    def maxima(self, que: str, clave: str) -> tuple[datetime, float] | None:
        """El instante y el valor de la máxima de una barra (``letra``), una SET (``set``) o un sistema (``sistema``)."""
        if (que, clave) not in self._max:
            if que == 'letra':
                curva = self.curvas.get(clave) or {}
            elif que == 'set':
                curva = _sumar(self.curvas.get(c['letra']) or {} for c in self.columnas if c.get('set_codigo') == clave)
            else:
                sets = {a.set_codigo for a in (self.estructura.alimentadores.values() if self.estructura else ())
                        if a.sistema == clave}
                curva = _sumar(self.curvas.get(c['letra']) or {} for c in self.columnas if c.get('set_codigo') in sets)
            self._max[(que, clave)] = _maximo(curva)
        return self._max[(que, clave)]

    def sistema_de_set(self, set_codigo: Any) -> str | None:
        """El sistema de una SET: el de la mayoría de sus alimentadores."""
        suyos = [a.sistema for a in (self.estructura.alimentadores.values() if self.estructura else ())
                 if a.set_codigo == set_codigo]
        return max(sorted(set(suyos)), key=suyos.count) if suyos else None

    def factores_de_referencia(self, nueva: Mapping[str, Any], sein: datetime | None) -> tuple[dict[str, float], str]:
        """107:RF-344: los factores medios de las barras medidas de la SET de la barra nueva; sin ninguna, los de su sistema,
        y si no, los del área. 107:RF-347: cada factor, del nivel más cercano que lo tiene: la única barra de una SET puede
        no tener el de su sistema."""
        medidas = []
        for c in self.columnas:
            codigo, curva = self.codigos.get(c['letra']), self.curvas.get(c['letra'])
            pico = self.maxima('letra', c['letra']) if curva else None
            if not codigo or not curva or pico is None or pico[1] <= 0:
                continue
            en = {'fphms': self.maxima('sistema', self.sistema_de_set(c.get('set_codigo')) or ''), 'fcp': self.maxima('set', c['set_codigo']),
                  'fs': (sein, 0.0) if sein else None}
            f = {x: v / pico[1] for x, t in en.items() if t and (v := _en(curva, t[0], self.paso)) is not None}
            medidas.append((codigo, {**f, 'fc': sum(curva.values()) / len(curva) / pico[1]}))
        salida: dict[str, float] = {}
        de_donde: list[str] = []
        for que, texto in (('set', 'de su SET'), ('sistema', 'de su sistema'), (None, 'del área')):
            grupo = [f for c, f in medidas if que is None or fp.normal(c[que]) == fp.normal(nueva[que])]
            dados = {x: sum(vs) / len(vs) for x in ('fphms', 'fcp', 'fs', 'fc')
                     if x not in salida and (vs := [f[x] for f in grupo if x in f])}
            if dados:
                salida.update(dados)
                de_donde.append(f'{", ".join(dados) + ": " if len(salida) > len(dados) or len(dados) < 3 else ""}'
                                f'media de {len(grupo)} barras medidas {texto}')
        return salida, '; '.join(de_donde) or 'sin barras medidas'


def _libros_de_clientes(ruta: Path, carpeta: Path, anio: int
                        ) -> tuple[list[tuple[Path, str]], list[Path], list[str]]:
    """Los libros de clientes importantes del año base, con su mes (``AAAA-MM``), y los de suministros que vengan con
    ellos (el alimentador de cada cliente y la tabla de renumeración de sus códigos)."""
    import zipfile

    from ...aplicacion import demanda_medida as dm
    from ...aplicacion.libros_por_anio import arbol_de_libros
    if ruta.suffix.lower() == '.zip':
        with zipfile.ZipFile(ruta) as z:
            for info in z.infolist():
                nombre = Path(info.filename)
                if not info.is_dir() and not nombre.is_absolute() and '..' not in nombre.parts:
                    z.extract(info, carpeta)
        libros = [x.ruta for x in arbol_de_libros(carpeta)]
    elif ruta.is_dir():
        libros = [x.ruta for x in arbol_de_libros(ruta)]
    else:
        libros = [ruta]
    salida, suministros, avisos = [], [], []
    # El mes de cada libro, catalogado por su carpeta: la de un año («2025/0125 Pulso e.xlsx») da el año que el nombre
    # «0125» no dice del todo (025:RF-1).
    mes_de: dict[Path, str | None] = {}
    for padre in sorted({p.parent for p in libros}):
        try:
            for m in dm.catalogar_libros_clientes(padre, None):
                mes_de[Path(m.path).resolve()] = m.mes
        except dm.DemandaError as exc:
            avisos.append(f'{padre.name}: {exc}')
    for p in libros:
        mes = mes_de.get(p.resolve())
        if mes is not None and int(mes[:4]) != anio:
            continue                                   # de otro año: ni se abre (un libro mensual pesa cientos de MB)
        if not dm.es_libro_clientes(p):
            try:
                dm.leer_suministros(p)
                suministros.append(p)
            except dm.DemandaError:
                avisos.append(f'{p.name}: no es un libro de clientes importantes ni de suministros')
            continue
        if mes is None:
            avisos.append(f'{p.name}: no se sabe de qué mes es')
        else:
            salida.append((p, mes))
    return sorted(salida, key=lambda x: x[1]), suministros, avisos


def leer_usuarios(libros: Sequence[tuple[Path, str]], suministros: Sequence[Path] = ()
                  ) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Por cliente: su código vigente, nombre, alimentador, la POT (kW) y la EA (kWh) de cada mes.

    El código se unifica con el libro de suministros: de enero a abril el libro mensual trae el código anterior y de
    mayo en adelante el actual (``demanda_medida.cruzar``), y el mismo cliente no debe salir dos veces."""
    from ...aplicacion import demanda_medida as dm
    tabla: list[Any] = []
    avisos: list[str] = []
    for p in suministros:
        filas, av = dm.leer_suministros(p)
        tabla += filas
        avisos += av
    usuarios: dict[str, dict[str, Any]] = {}
    for p, mes in libros:
        try:
            clientes, av = dm.leer_clientes(p)
        except dm.DemandaError as exc:
            avisos.append(f'{p.name}: {exc}')
            continue
        avisos += av
        if tabla:
            cruzados, sueltos = dm.cruzar(clientes, tabla)
            clientes = [*cruzados, *sueltos]
        for c in clientes:
            codigo = c.suministro_actual or c.codigo
            u = usuarios.setdefault(dm.clave_codigo(codigo), {'codigo': codigo, 'nombre': '', 'alimentador': '',
                                                             'pot': {}, 'ea': {}, 'en_libro': {}})
            u['en_libro'][mes] = c.codigo           # el código con que lo nombra el libro de ese mes
            u['nombre'] = c.nombre or u['nombre']
            u['alimentador'] = c.radial or u['alimentador']
            if c.pot is not None:
                u['pot'][mes] = float(c.pot)
            if c.ea is not None:
                u['ea'][mes] = float(c.ea)
    return usuarios, avisos


def cronograma_de(carga: Any, anios: Mapping[int, int], base: int) -> dict[int, float] | None:
    """107:RF-332: por columna de año del formato, la parte de la carga que ya entró (0 a 1), de sus etapas o de su año de
    ingreso; ``None`` si el libro no da ninguno y vale la rampa del formato. Un año del PIDE (menor que 1900) se cuenta
    desde el año base."""
    etapas = carga.etapas or (((carga.anio_ingreso, carga.kw),) if carga.anio_ingreso is not None else ())
    total = sum(kw for _, kw in etapas)
    if not etapas or total <= 0:
        return None
    en = [((a if a >= 1900 else base + a), kw) for a, kw in etapas]
    return {c: round(sum(kw for a, kw in en if a <= y) / total, 6) for c, y in anios.items()}


def anios_de_la_rampa(wb: Any, h: fp.Hoja, fila: int) -> dict[int, int]:
    """Columna → año de las que reparten la energía de una carga nueva por año: las que tienen en ``fila`` una fórmula con
    la rampa del formato («…*S$8»), con el año de su cabecera ya corrido."""
    from .recalculo import Libro
    ws = wb[h.nombre]
    filas_anio = {r for r, _ in h.anios}
    if not filas_anio:
        return {}
    cabecera = Libro({h.nombre: {(r, c): v for r in filas_anio for c in range(1, ws.max_column + 1)
                                 if (v := ws.cell(r, c).value) is not None}})
    salida: dict[int, int] = {}
    for c in range(1, ws.max_column + 1):
        if not _RAMPA(c).search(str(ws.cell(fila, c).value or '')):
            continue
        y = next((v for r in filas_anio if fp.es_anio(v := cabecera.valor(h.nombre, r, c))), None)
        if y is not None:
            salida[c] = int(y)
    return salida


def _RAMPA(c: int) -> re.Pattern[str]:
    return re.compile(rf'(?<![A-Z$]){fp.letra(c)}\$\d+')


def _trasladar(formula: str, c: int, de: int, a: int) -> str:
    from openpyxl.formula.translate import Translator
    return Translator(formula, origin=f'{fp.letra(c)}{de}').translate_formula(f'{fp.letra(c)}{a}')


def rampa_propia(formula: Any, c: int, parte: float, de: int, a: int) -> str | None:
    """La fórmula de la fila ``de``, llevada a la fila ``a``, con la parte propia de la carga en lugar de la rampa común;
    ``None`` si no la tiene."""
    if not isinstance(formula, str) or not _RAMPA(c).search(formula):
        return None
    return _RAMPA(c).sub(repr(float(parte)), _trasladar(formula, c, de, a))


def filas_de_reserva(ws: Any, ultima: int, anios: Mapping[int, int]) -> list[int]:
    """Las filas que el formato deja preparadas debajo de las demandas incorporadas: con la rampa puesta y sin usuario.
    Las hojas siguientes ya las leen."""
    salida, r = [], ultima + 1
    while anios and all(_RAMPA(c).search(str(ws.cell(r, c).value or '')) for c in anios):
        if any(ws.cell(r, c).value not in (None, '') for c in range(1, min(anios))):
            break
        salida.append(r)
        r += 1
    return salida


def copiar_formulas(ws: Any, modelo: int, r: int, celdas: dict[tuple[int, int], Any]) -> None:
    """Las fórmulas que una fila de reserva no trae (energía y factor de pérdidas), como en la última fila usada."""
    for c in range(1, ws.max_column + 1):
        f = ws.cell(modelo, c).value
        if isinstance(f, str) and f.startswith('=') and ws.cell(r, c).value is None:
            celdas[(r, c)] = _trasladar(f, c, modelo, r)


def unir(grupo: Sequence[Any], base: int) -> Any:
    """Varias cargas de una barra como una sola fila: su potencia sumada y su cronograma conjunto (la que no dice año
    entra en el año base)."""
    from types import SimpleNamespace
    mayor = max(grupo, key=lambda c: c.kw)
    etapas = tuple(e for c in grupo for e in (c.etapas or ((c.anio_ingreso if c.anio_ingreso is not None else base, c.kw),)))
    return SimpleNamespace(alimentador=mayor.alimentador, kw=sum(c.kw for c in grupo), etapas=etapas, anio_ingreso=None,
                           sed=mayor.sed, tipo_solicitud='',
                           descripcion=f'{len(grupo)} cargas nuevas: ' + ', '.join(c.descripcion or c.sed for c in grupo))


def agrupar_las_que_no_caben(cargas: Sequence[Any], filas: int, barra_de: Any) -> list[list[Any]]:
    """107:RF-333: las cargas en tantas filas como tiene el formato, sin perder ninguna: si no caben una a una, las
    menores de una misma barra comparten fila. Cada grupo es de una sola barra; si ni así caben, las que sobran quedan en
    grupos de más y quien llama lo dice."""
    grupos: dict[Any, list[list[Any]]] = defaultdict(list)
    for x in cargas:
        grupos[barra_de(x)].append([x])
    exceso = len(cargas) - filas
    while exceso > 0:
        # Se unen las dos filas menores de una barra: el menor total resultante, para no esconder a un cliente grande.
        candidatos = []
        for b, gs in grupos.items():
            if len(gs) > 1:
                gs.sort(key=lambda g: sum(c.kw for c in g))
                candidatos.append((sum(c.kw for g in gs[:2] for c in g), str(b), b))
        if not candidatos:
            break
        b = min(candidatos, key=lambda x: x[:2])[2]
        grupos[b][:2] = [grupos[b][0] + grupos[b][1]]
        exceso -= 1
    return [g for gs in grupos.values() for g in gs]


def clave_de_carga(nombre: Any) -> frozenset[str]:
    """Las palabras del nombre de una carga, sin «S.U.» (sistema de utilización), que unos libros ponen y otros no."""
    texto = re.sub(r'\bs\s*[./]?\s*u\b\.?', ' ', fp.normal(nombre))
    return frozenset(re.findall(r'[a-z0-9]+', texto))


def barras_publicadas(ws: Any, rot: Mapping[str, int], col: Mapping[str, int], filas: Sequence[int]
                      ) -> tuple[dict[frozenset[str], str], dict[str, dict[str, Any]]]:
    """107:RF-341: del bloque de demandas incorporadas que la plantilla publica, el código de barra de cada carga y, por
    barra, su sistema, su SET, su tensión y los factores que repite más de la mitad de sus filas (una carga puede llevar un
    factor de carga propio; si ninguno es el habitual, no se elige)."""
    de_carga: dict[frozenset[str], set[str]] = defaultdict(set)
    vistos: dict[str, dict[str, list[Any]]] = {}
    for r in filas:
        codigo, nombre = (str(ws.cell(r, rot[x]).value or '').strip() if x in rot else '' for x in ('barra', 'nombre'))
        if not codigo or codigo.startswith('='):
            continue
        if clave_de_carga(nombre):
            de_carga[clave_de_carga(nombre)].add(codigo)
        fila = {x: ws.cell(r, rot[x]).value if x in rot else None for x in ('sistema', 'set')}
        for x in ('tension', 'fphms', 'fcp', 'fs', 'fc'):
            v = ws.cell(r, col[x]).value if x in col else None
            fila[x] = round(float(v), 9) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        for x, v in fila.items():
            vistos.setdefault(codigo, {}).setdefault(x, []).append(v)
    por_barra: dict[str, dict[str, Any]] = {}
    for codigo, campos in vistos.items():
        por_barra[codigo] = {'codigo': codigo}
        for x, vs in campos.items():
            habitual = max(vs, key=vs.count)
            por_barra[codigo][x] = habitual if 2 * vs.count(habitual) > len(vs) else None
    return {k: next(iter(v)) for k, v in de_carga.items() if len(v) == 1}, por_barra


def asignar_por_lo_publicado(cargas: Sequence[Any], barras: Barras, de_carga: Mapping[frozenset[str], str],
                             por_barra: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """107:RF-341: alimentador → código de barra, para los que la estructura no ubica: el de la misma carga en el F-100
    publicado. La barra que se deduce así para una SET vale también para sus demás alimentadores de esa tensión."""
    pendientes: dict[str, tuple[Any, float | None]] = {}
    propias: dict[str, set[str]] = defaultdict(set)
    de_set: dict[Any, set[str]] = defaultdict(set)
    for c in cargas:
        a = barras.estructura.alimentador(c.alimentador) if barras.estructura is not None and c.alimentador else None
        if a is None or barras.de_alimentador(c.alimentador)[0] is not None:
            continue
        pendientes[c.alimentador] = (a.set_codigo, barras.kv_alimentador.get(c.alimentador))
        codigo = de_carga.get(clave_de_carga(c.descripcion or c.sed))
        if codigo:
            propias[c.alimentador].add(codigo)
            de_set[a.set_codigo].add(codigo)
    salida = {}
    for a, (st, kv) in pendientes.items():
        # Sin su misma carga publicada, la barra de su SET que tenga su tensión.
        suyas = propias.get(a) or {b for b in de_set[st] if kv is not None
                                   and abs(((por_barra.get(b) or {}).get('tension') or 0.0) - kv) < 0.05}
        if len(suyas) == 1:
            salida[a] = next(iter(suyas))
    return salida


def cuenta_escrita(v: Any) -> float | None:
    """El valor de una celda que es una cuenta escrita a mano, sin ninguna referencia («=2.14*0»); si no lo es, ``None``."""
    from .recalculo import Libro
    if not isinstance(v, str) or not re.fullmatch(r'=[\d.+\-*/() ]+', v):
        return None
    x = Libro({'H': {(1, 1): v}}).valor('H', 1, 1)
    return float(x) if isinstance(x, (int, float)) else None


def usuarios(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """107:RF-229: el productor del F-113."""
    entorno = entorno if entorno is not None else {}

    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], dict[str, str]]:
        ws = wb[h.nombre]
        anio = int(clas.anio_base) + int(delta)
        col = columnas_del_formato(h)
        if 'maxima' not in col:
            raise PitError(f'{h.nombre}: sin la columna de la máxima demanda')
        tope = min(h.fila_datos.values(), default=1)
        rot = columnas_de_rotulo(ws, tope)
        filas_libres = sorted(h.celdas.get(col.get('coinc_set', 0)) or ())
        filas_incorp = sorted(set(h.celdas.get(col.get('fphms', 0)) or ()) - set(filas_libres))
        # 107:RF-346: una cuenta escrita a mano es un dato, no una fórmula del formato. Tres cargas nuevas caían en filas que el
        # F-100 publicado había anulado con «=2.14*0» y quedaban en cero sin aviso.
        cuentas = {(r, c): x for r in (*filas_libres, *filas_incorp) for c in col.values()
                   if (x := cuenta_escrita(ws.cell(r, c).value)) is not None}
        for r, c in cuentas:
            if r not in h.celdas.setdefault(c, []):
                h.celdas[c].append(r)
        fuentes = entorno.get('fuentes') or {}
        motivos_fuente = entorno.get('motivos') or {}
        contexto = entorno.get('contexto') or {}
        estructura = contexto.get('estructura')
        barras = Barras(entorno.get('barras') or {}, estructura)
        sein = (entorno.get('ajustes') or {}).get('sein_maxima')
        sein = datetime.fromisoformat(sein) if sein else barras.sein
        # 107:RF-330: con el mismo año base, un bloque sin fuente conserva lo publicado; no se toca ni su rótulo.
        publica = bool(entorno.get('conservar')) and not delta
        celdas: dict[tuple[int, int], Any] = {}
        sin: dict[int, set[str]] = defaultdict(set)
        informe: dict[str, Any] = {'anio': anio, 'libres': [], 'incorporadas': [], 'avisos': []}

        de_carga, por_barra = barras_publicadas(ws, rot, col, filas_incorp)
        declaradas = dict((entorno.get('ajustes') or {}).get('barras') or {})
        asignadas: dict[str, str] = {}
        base = fb.hoja_de_barras(wb, {*por_barra, *(c['codigo'] for c in barras.codigos.values())})
        catalogo = dict(base.barras) if base else {}
        nuevas: dict[str, dict[str, Any]] = {}

        def rotular(r: int, fila: Mapping[str, Any] | None) -> None:
            for campo, c in rot.items():
                celdas[(r, c)] = None if fila is None else fila.get(campo)

        def poner(r: int, campo: str, valor: float | None, motivo: str) -> None:
            c = col.get(campo)
            if c is None or r not in (h.celdas.get(c) or ()):
                return
            celdas[(r, c)] = valor
            if valor is None:
                sin[c].add(motivo)

        def ubicar(alimentador: str) -> tuple[dict[str, Any], dict[str, Any] | None, str]:
            a = estructura.alimentador(alimentador) if estructura is not None and alimentador else None
            st = estructura.sets.get(a.set_codigo) if a is not None else None
            sis = estructura.sistemas.get(a.sistema) if a is not None else None
            barra, motivo = barras.de_alimentador(alimentador) if alimentador else (None, 'sin alimentador en la fuente')
            if estructura is None:
                motivo = 'sin la estructura de la empresa no se ubica al usuario'
            lugar = {'sistema': (sis.nombre if sis else (a.sistema if a else None)) or None,
                     'set': (st.nombre if st else None), 'set_codigo': a.set_codigo if a else None,
                     'sistema_codigo': a.sistema if a else None,
                     'barra': (f'{barra["set_texto"]} {barra["barra_texto"]}'.strip() if barra else None),
                     'tension': barras.kv_alimentador.get(alimentador) or (barra or {}).get('kv')}
            # 107:RF-334: las hojas siguientes suman por el código de la barra y por su sistema y SET tal como los
            # escribe el formato; con otro texto, el usuario se veía aquí y no llegaba al F-121.
            codigo = barras.codigos.get(barra['letra']) if barra else None
            # 107:RF-341: manda lo que declara el operador; sin barra por la estructura, la del F-100 publicado.
            otra = declaradas.get(alimentador) or (asignadas.get(alimentador) if barra is None else None)
            if otra:
                letra_ = next((x for x, c in barras.codigos.items() if c['codigo'] == otra), None)
                barra = next((c for c in barras.columnas if c['letra'] == letra_), None)
                codigo = (barras.codigos[letra_] if letra_ else None) or por_barra.get(otra) or catalogo.get(otra)
                if codigo is None:
                    return lugar, None, f'la barra declarada {otra} ({alimentador}) no está en el F-100'
                motivo = ''
                lugar['tension'] = lugar['tension'] or (catalogo.get(otra) or codigo).get('tension')
                if barra is not None:
                    # Sus factores son los de la barra donde suma: los de la SET y el sistema de esa barra.
                    lugar['set_codigo'] = barra.get('set_codigo')
                    lugar['sistema_codigo'] = barras.sistema_de_set(barra.get('set_codigo'))
            if codigo:
                lugar.update(barra=codigo['codigo'], sistema=codigo['sistema'], set=codigo['set'])
            elif barra:
                aviso = f'la barra {lugar["barra"]} no tiene código en el pie de «Registros»: sus usuarios no suman en el F-121'
                if aviso not in informe['avisos']:
                    informe['avisos'].append(aviso)
            return lugar, barra, motivo

        def instantes(lugar: Mapping[str, Any], barra: Mapping[str, Any] | None) -> dict[str, tuple[datetime, float] | None]:
            return {'coinc_dev': barras.maxima('letra', barra['letra']) if barra else None,
                    'coinc_set': barras.maxima('set', lugar['set_codigo']) if lugar.get('set_codigo') else None,
                    'coinc_se': barras.maxima('sistema', lugar['sistema_codigo']) if lugar.get('sistema_codigo') else None,
                    'coinc_sein': (sein, 0.0) if sein else None}
        sin_instante = {'coinc_dev': 'sin la curva de su barra en «Registros»',
                        'coinc_set': 'sin la máxima de su SET en «Registros»',
                        'coinc_se': 'sin la máxima de su sistema en «Registros»',
                        'coinc_sein': 'falta declarar en los ajustes del F-100 el instante de la máxima del SEIN'}

        # --- Usuarios con medición propia ---
        carpeta = Path(tempfile.mkdtemp(prefix='csg_f100_clientes_'))
        try:
            ruta = fuentes.get('clientes')
            if filas_libres and not ruta:
                falta = motivos_fuente.get('clientes') or 'faltan los libros de clientes importantes del año base'
                for c in {col[x] for x in col}:
                    sin[c].add(falta)
                for r in filas_libres if not publica else ():
                    rotular(r, None)
                    for campo in col:
                        poner(r, campo, None, falta)
            elif filas_libres:
                libros, suministros, avisos = _libros_de_clientes(Path(ruta), carpeta, anio)
                informe['avisos'] += avisos
                # Sin libro de suministros en la fuente, el del espacio (el de la calibración de la demanda).
                if not suministros and contexto.get('suministros') and Path(contexto['suministros']).is_file():
                    suministros = [Path(contexto['suministros'])]
                lista, avisos = leer_usuarios(libros, suministros)
                informe['avisos'] += avisos
                # Los usuarios libres en AT que no están en los libros de clientes de MT (en la modificación 2025, los
                # de 60 y 220 kV: 15 de 271 filas, con la mayor parte de la demanda): los declara el perfil en
                # «pit.usuarios_libres» (107:RF-9) con su máxima, y lo que su medición daría queda vacío con su motivo.
                for i, x in enumerate(contexto.get('usuarios_perfil') or ()):
                    lista[f'perfil:{i}'] = {'codigo': f'perfil:{x["nombre"]}', 'nombre': x['nombre'],
                                            'alimentador': x.get('alimentador') or '', 'pot': {'perfil': float(x['kw'])},
                                            'ea': {}, 'en_libro': {}, 'perfil': True}
                meses = [m for _, m in libros]
                todos = len(set(meses)) == 12
                ubicados = []
                for clave, u in lista.items():
                    lugar, barra, motivo = ubicar(u['alimentador'])
                    ubicados.append((lugar.get('sistema') or '~', lugar.get('set') or '~', u['nombre'], clave,
                                     u, lugar, barra, motivo))
                # Las filas de la plantilla son las que son (sus fórmulas no se tocan): si no caben todos, entran
                # primero los que tuvieron demanda en el año, de mayor a menor. Con los libros de 2025, 332 usuarios
                # para 271 filas, y 49 de ellos sin consumo en todo el año.
                def demanda(x: tuple) -> float:
                    return max(x[4]['pot'].values(), default=0.0)
                elegidos = sorted(ubicados, key=lambda x: (-demanda(x), x[3]))[:len(filas_libres)]
                fuera = [x for x in ubicados if x not in elegidos]
                if fuera:
                    informe['avisos'].append(
                        f'{len(ubicados)} usuarios con medición y {len(filas_libres)} filas en la plantilla: no caben '
                        f'{len(fuera)} ({sum(1 for x in fuera if not demanda(x))} sin demanda en el año): '
                        + ', '.join(f'{x[4]["codigo"]} ({demanda(x) / 1000:.3f} MW)' for x in fuera[:20])
                        + ('…' if len(fuera) > 20 else ''))
                ubicados = sorted(elegidos, key=lambda x: (x[0], x[1], x[2], x[3]))
                # Las potencias en los instantes de las máximas: un solo paso por cada libro mensual que hace falta.
                pedidos: dict[str, dict[str, set[datetime]]] = defaultdict(lambda: defaultdict(set))
                planes = []
                for r, (_, _, _, clave, u, lugar, barra, motivo) in zip(filas_libres, ubicados):
                    ins = instantes(lugar, barra)
                    planes.append((r, clave, u, lugar, barra, motivo, ins))
                    for campo, x in ins.items():
                        mes_x = f'{x[0]:%Y-%m}' if x is not None else ''
                        if x is not None and mes_x in u['en_libro']:
                            pedidos[mes_x][u['en_libro'][mes_x]].add(x[0])
                kw_en: dict[tuple[str, datetime], float] = {}
                from ...aplicacion import demanda_medida as dm
                avisar = entorno.get('progreso') or (lambda _m: None)
                for p, mes in libros:
                    if mes not in pedidos:
                        continue
                    avisar(f'F-113: curvas de {len(pedidos[mes])} usuarios en {p.name}')
                    # Con su mes: los libros de enero a abril traen hojas «día, hora» que sin él no son fechas
                    # (089:RF-14). El 09-12, sin el mes, el libro de febrero de 2025 daba 0 curvas de 327 clientes.
                    curvas, av = dm.curvas_de_clientes(p, list(pedidos[mes]), mes=mes)
                    informe['avisos'] += av
                    por_clave = {dm.clave_codigo(k): ts for k, ts in pedidos[mes].items()}
                    for codigo, pares in curvas.items():
                        curva = {t: kw for t, kw, _ in pares}
                        for t in por_clave.get(dm.clave_codigo(codigo), ()):
                            v = _en(curva, t, barras.paso)
                            if v is not None:
                                kw_en[(dm.clave_codigo(codigo), t)] = v
                for r, clave, u, lugar, barra, motivo, ins in planes:
                    rotular(r, {**lugar, 'nombre': u['nombre']})
                    poner(r, 'tension', lugar.get('tension'), motivo or 'sin la tensión de su alimentador')
                    pots = list(u['pot'].values())
                    maxima = max(pots) / 1000 if pots else None
                    poner(r, 'maxima', maxima, 'sin POT en los libros del año')
                    energia = sum(u['ea'].values()) / 1000 if todos and len(u['ea']) == 12 else None
                    del_perfil = 'declarado en el perfil (pit.usuarios_libres), sin medición propia en las fuentes'
                    poner(r, 'energia', energia, del_perfil if u.get('perfil') else
                          f'la EA de {12 - len(u["ea"])} meses no está en los libros del año')
                    fila_inf = {'fila': r, 'codigo': u['codigo'], 'nombre': u['nombre'],
                                'alimentador': u['alimentador'], **lugar, 'maxima_mw': maxima, 'energia_mwh': energia,
                                'barra_letra': barra['letra'] if barra else None, 'motivo': motivo}
                    for campo, x in ins.items():
                        if u.get('perfil'):
                            poner(r, campo, None, del_perfil)
                        elif x is None:
                            poner(r, campo, None, motivo or sin_instante[campo])
                            continue
                        v = kw_en.get((dm.clave_codigo(u['en_libro'].get(f'{x[0]:%Y-%m}', '')), x[0]))
                        poner(r, campo, None if v is None else v / 1000,
                              f'su curva no tiene el registro de {x[0]:%Y-%m-%d %H:%M}')
                        fila_inf[campo] = {'instante': f'{x[0]:%Y-%m-%d %H:%M}', 'mw': None if v is None else v / 1000}
                    informe['libres'].append(fila_inf)
                for r in filas_libres[len(ubicados):]:
                    rotular(r, None)
                    for campo in col:
                        poner(r, campo, None, f'fila sin usuario: las fuentes traen {len(ubicados)}')
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)

        # --- Demandas incorporadas ---
        if filas_incorp:
            ruta = fuentes.get('cargas_nuevas')
            cargas: list[Any] = []
            falta = None
            avisos_carga: list[str] = []
            if not ruta:
                falta = motivos_fuente.get('cargas_nuevas') or 'falta el libro de cargas nuevas del espacio'
            else:
                from ...aplicacion import cargas_pf
                try:
                    lectura = cargas_pf.leer_nuevas(ruta, source_crs=str(contexto.get('source_crs') or ''))
                    cargas = sorted(lectura.filas, key=lambda c: (c.alimentador, c.descripcion or c.sed, c.sed))
                    avisos_carga = [str(e) for e in lectura.errores]
                    informe['avisos'] += avisos_carga
                    if not cargas and avisos_carga:
                        falta = (f'el libro de cargas nuevas no da ninguna válida: {len(avisos_carga)} filas con error '
                                 f'({avisos_carga[0]})')
                except Exception as exc:  # noqa: BLE001 - un libro que no se lee deja el bloque vacío con su motivo
                    falta = f'el libro de cargas nuevas no se lee ({exc})'
            anios = anios_de_la_rampa(wb, h, filas_incorp[-1])
            reserva = filas_de_reserva(ws, filas_incorp[-1], anios) if cargas else []
            sitio = [*filas_incorp, *reserva]
            asignadas.update(asignar_por_lo_publicado(cargas, barras, de_carga, por_barra))
            publicadas = set(asignadas)
            # 107:RF-343, RF-344: lo que ni la estructura ni una carga publicada ubican, por los nombres; lo que no está, nueva.
            for a in sorted({c.alimentador for c in cargas if c.alimentador} - set(asignadas) - set(declaradas)) if base else ():
                if barras.de_alimentador(a)[0] is not None:
                    continue
                b, es_nueva, porque = fb.resolver(a, estructura, barras.kv_alimentador, catalogo)
                if b is None:
                    informe['avisos'].append(porque)
                    continue
                asignadas[a] = b['codigo']
                if es_nueva:
                    nuevas[b['codigo']] = catalogo[b['codigo']] = b
                informe['avisos'].append(f'{a}: su barra es {b["codigo"]} ({b["set"]}, {b["tension"]:g} kV), {porque}')
            for a, b in sorted(asignadas.items()):
                if a in publicadas and a not in declaradas:
                    kv, suya = barras.kv_alimentador.get(a), (por_barra.get(b) or {}).get('tension')
                    distinta = f'; el alimentador es de {kv:g} kV y la barra de {suya:g} kV, por confirmar' \
                        if kv and suya and abs(kv - suya) >= 0.05 else ''
                    informe['avisos'].append(f'{a}: su barra es {b}, la que el F-100 publicado da a la misma carga o a su SET'
                                             f'{distinta}')

            def barra_de(c: Any) -> str:
                lugar, barra, _motivo = ubicar(c.alimentador)
                return lugar['barra'] if barra or c.alimentador in asignadas or c.alimentador in declaradas else c.alimentador
            grupos = agrupar_las_que_no_caben(cargas, len(sitio), barra_de)
            if len(grupos) < len(cargas):
                informe['avisos'].append(f'{len(cargas)} cargas nuevas y {len(sitio)} filas en la plantilla: las menores de '
                                         f'una misma barra comparten fila ({len(cargas) - len(grupos)} de menos)')
            if len(grupos) > len(sitio):
                fuera = sorted(grupos, key=lambda g: sum(c.kw for c in g))[:len(grupos) - len(sitio)]
                grupos = [g for g in grupos if g not in fuera]
                informe['avisos'].append(f'no caben {sum(map(len, fuera))} cargas nuevas ({sum(c.kw for g in fuera for c in g) / 1000:.3f} '
                                         'MW): ' + ', '.join(c.descripcion or c.sed for g in fuera for c in g))
            # Las demandas incorporadas que la plantilla publicaba y el libro nuevo no trae dejan de sumar: se nombran, para
            # que el operador diga si ya están conectadas o si faltan en su libro.
            if cargas and 'nombre' in rot:
                nuevos = {clave_de_carga(c.descripcion or c.sed) for c in cargas}
                fuera_pub = [str(v) for r in filas_incorp if (v := ws.cell(r, rot['nombre']).value)
                             and clave_de_carga(v) not in nuevos and cuentas.get((r, col['maxima'])) != 0]
                if fuera_pub:
                    informe['avisos'].append(f'{len(fuera_pub)} demandas incorporadas de la plantilla no están en el libro de '
                                             'cargas nuevas y dejan de sumar, por confirmar: ' + ', '.join(fuera_pub))
            modelo = filas_incorp[-1]
            for r, grupo in zip(sitio, grupos):
                carga = grupo[0] if len(grupo) == 1 else unir(grupo, anio)
                if r in reserva:
                    copiar_formulas(ws, modelo, r, celdas)
                    for campo in ('tension', 'maxima', 'fphms', 'fcp', 'fs', 'fc'):
                        if campo in col:
                            h.celdas.setdefault(col[campo], []).append(r)
                lugar, barra, motivo = ubicar(carga.alimentador)
                rotular(r, {**lugar, 'nombre': carga.descripcion or carga.sed})
                poner(r, 'tension', lugar.get('tension'), motivo or 'sin la tensión de su alimentador')
                celdas[(r, col['maxima'])] = carga.kw / 1000
                partes = cronograma_de(carga, anios, anio)
                for c, parte in (partes or {}).items():
                    nueva = rampa_propia(ws.cell(modelo if r in reserva else r, c).value, c, parte,
                                         modelo if r in reserva else r, r)
                    if nueva:
                        celdas[(r, c)] = nueva
                curva = barras.curvas.get(barra['letra']) if barra else None
                pico = barras.maxima('letra', barra['letra']) if barra else None
                fila_inf = {'fila': r, 'sed': carga.sed, 'nombre': carga.descripcion or carga.sed,
                            'alimentador': carga.alimentador, 'kw': carga.kw, 'anio_ingreso': carga.anio_ingreso,
                            'cargas': [{'nombre': c.descripcion or c.sed, 'kw': c.kw} for c in grupo],
                            'cronograma': {str(anios[c]): x for c, x in (partes or {}).items()} or 'rampa del formato',
                            'tipo_solicitud': carga.tipo_solicitud, **lugar, 'motivo': motivo}
                # Lo que «Registros» no permite calcular usa el factor publicado de su barra, solo si es del mismo año base.
                publicados = por_barra.get(lugar['barra']) if not delta else None
                factores = {'fphms': 'coinc_se', 'fcp': 'coinc_set', 'fs': 'coinc_sein'}
                ins = instantes(lugar, barra)
                for campo, de in factores.items():
                    x = ins.get(de)
                    v = _en(curva, x[0], barras.paso) if curva and pico and pico[1] and x else None
                    f = None if v is None else v / pico[1]
                    f = publicados.get(campo) if publicados and f is None else f
                    poner(r, campo, f, (motivo or sin_instante[de]) if x is None or not curva else
                          f'la curva de su barra no tiene el registro de {x[0]:%Y-%m-%d %H:%M}')
                    fila_inf[campo] = f
                fc = (sum(curva.values()) / len(curva) / pico[1]) if curva and pico and pico[1] else None
                fc = publicados.get('fc') if publicados and fc is None else fc
                fila_inf['fc'] = fc
                if lugar['barra'] and (lugar['barra'] in nuevas or fila_inf['fphms'] is None or fc is None):
                    # 107:RF-344, RF-347: una barra nueva no tiene medición, y a una publicada le puede faltar un factor (la única
                    # barra de un sistema sin máxima medida): los de las barras de su SET, su sistema o el área.
                    ref, de_donde = barras.factores_de_referencia(nuevas.get(lugar['barra']) or lugar, sein)
                    f_ref = {x: ref[x] for x in (*factores, 'fc') if fila_inf.get(x) is None and ref.get(x) is not None}
                    for campo, f in f_ref.items():
                        celdas[(r, col[campo])] = fila_inf[campo] = f
                    fc = fila_inf.get('fc', fc)
                    fila_inf['factores_de'] = de_donde
                    if f_ref and lugar['barra'] not in nuevas:
                        informe['avisos'].append(f'{carga.sed}: a su barra {lugar["barra"]} le falta {", ".join(f_ref)}: {de_donde}')
                poner(r, 'fc', fc, motivo or 'sin la curva de su barra en «Registros»')
                fila_inf['fc'] = fc
                informe['incorporadas'].append(fila_inf)
            fuera = [i for i in informe['incorporadas'] if not i['barra'] or i['fphms'] is None or i['fc'] is None]
            if fuera:
                informe['avisos'].append(f'{sum(len(i["cargas"]) for i in fuera)} cargas nuevas '
                                         f'({sum(i["kw"] for i in fuera) / 1000:.3f} MW) no suman en los totales: '
                                         + '; '.join(sorted({i['motivo'] or f'{i["barra"]}: sin factores' for i in fuera})))
            for c in ({col[x] for x in col} if falta else ()):
                sin[c].add(falta or '')
            for r in filas_incorp[len(grupos):] if not (falta and publica) else ():
                rotular(r, None)
                for campo in col:
                    poner(r, campo, None, falta or f'fila sin carga nueva: el libro trae {len(cargas)}')
        informe['barras_nuevas'] = list(nuevas.values())
        entorno['barras_nuevas'] = (base, informe['barras_nuevas'])
        entorno.setdefault('informes', {})['f113'] = informe
        motivos = {}
        for c, que in sin.items():
            lista = sorted(x for x in que if x)
            if lista:
                motivos[fp.letra(c)] = '; '.join(lista[:3]) + (f' (y {len(lista) - 3} más)' if len(lista) > 3 else '')
        return celdas, motivos
    # 107:RF-332: el cronograma de cada carga nueva cambia la rampa de su fila; queda anotado en el estado del libro.
    producir.sustituye_formulas = True  # type: ignore[attr-defined]
    return producir
