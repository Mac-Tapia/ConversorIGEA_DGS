"""Las obras traducidas a módulos estándar del catálogo vigente: una sola función para los agentes, los optimizadores, la
escalera del PIT y la de distribución (114:RF-71 a RF-73, RF-76).

Cómo elige hoy el conversor los módulos (lo que el 2026-12-03 pidió documentar el usuario, «cómo se hace la selección
de módulos en PIT»):

- PIT (``adaptadores/pit/alternativas._inversion``): el operador declara cada alta de una alternativa con su módulo
  (``costo: {codigo, cantidad, unidad}``); ``costos_fuentes.valorar_obra`` lo busca EXACTO en la tabla de transmisión
  (la Base de Datos de Módulos Estándar declarada en ``pit.costos`` del perfil, ``buscar_modulo``) y lo multiplica por su
  metrado; lo que no cruza queda nombrado y la alternativa incompleta. El módulo del libro CAPEX de la empresa
  (``modulo_pit``) entra rotulado «no oficial». El PIT no proponía ningún módulo por sí mismo.
- SET nueva (``aplicacion/set_nueva.elegir_modulo``): el módulo de SET o transformador más chico del libro CAPEX que
  cubre la demanda.
- Distribución (``aplicacion/escalera_optima``): cada escalón (bancos, sección, terna…) se traduce a una alternativa del
  PIDE (``ALTERNATIVA``) y esta a un código del SICODI (perfil ``escalera.costos_osinergmin.codigos``, por sector típico
  y estructura, ``costos_osinergmin``), o al libro CAPEX; ``costo`` suma cantidad × costo unitario.
- Agentes de obras (``presentacion/web/agente_sombra.costos_de_red``): un costo de banco y uno de km de terna sueltos,
  del perfil, el CAPEX o el SICODI, sin el módulo que los da.

Este módulo une esas vías: el catálogo dice qué módulo estándar es cada clase de obra (``pit.modulos_obra`` o
``escalera.modulos_obra`` del perfil) y solo entra lo que está en su tabla vigente; el costo sale de
``costos_fuentes.valorar_obra``, el mismo cálculo del PIT. Una obra cuya clase no tiene módulo en el catálogo se
rechaza con su motivo (114:RF-72): nada se costea con un valor suelto.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from . import costos_fuentes
from .costos_fuentes import TablaCostos
from ..dominio.metodologia_entregables import Metodologia, factor_valor_presente, limites_por_nivel

#: Las clases de obra que se traducen: las de la escalera de distribución y las del PIT (ESCALONES_PIT).
TIPOS_OBRA = ('banco', 'seccion', 'terna', 'regulador', 'traslado', 'compensacion', 'transformador', 'set_nueva')
#: 107:RF-289, RF-290: los módulos que acompañan a una obra y no son una obra por sí solos.
AUXILIARES = ('celda_transformador', 'celda_linea', 'celda_alimentador', 'celda_medicion', 'set_comun')
#: Dónde declara el perfil el módulo de cada clase de obra, por entregable.
CLAVE_DEL_PERFIL = {'pit': ('pit', 'modulos_obra'), 'pide': ('escalera', 'modulos_obra'),
                    'estudios': ('escalera', 'modulos_obra')}


#: 107:RF-248: cuánto puede apartarse la tensión nominal del equipo de la del módulo (los transformadores de 60 kV se
#: fabrican de 58 a 66 kV y los de 220, de 210).
TOLERANCIA_KV = 0.101


class ModuloFueraDeCatalogo(ValueError):
    """Una obra cuya clase no tiene módulo estándar en el catálogo vigente (114:RF-72)."""


@dataclass(frozen=True)
class ModuloDeObra:
    """El módulo estándar de una clase de obra y cómo se busca en su tabla."""

    tipo: str
    codigo: str
    ambito: str
    unidad: str = ''
    zona: str = ''
    sector: str = ''
    estructura: str = ''
    tension: str = ''
    #: La reactiva de un módulo de compensación (Mvar), la que da la Base de Datos para ese código; sin ella la
    #: escalera no plantea la compensación (no se supone un tamaño).
    q_mvar: float | None = None
    #: 107:RF-248: para qué equipo vale la variante: su tensión mayor (kV), su potencia (MVA) y sus devanados. Sin dato,
    #: vale para cualquiera.
    kv: float | None = None
    sn_mva: float | None = None
    devanados: int | None = None

    def elemento(self, cantidad: float, nombre: str = '') -> dict[str, Any]:
        """El elemento que valora ``costos_fuentes.valorar_obra``."""
        e: dict[str, Any] = {'elemento': nombre or self.tipo, 'ambito': self.ambito, 'codigo': self.codigo,
                             'cantidad': float(cantidad)}
        for k in ('unidad', 'zona', 'sector', 'estructura', 'tension'):
            if getattr(self, k):
                e[k] = getattr(self, k)
        return e


@dataclass(frozen=True)
class CatalogoObras:
    """Las clases de obra con su módulo vigente, las tablas de donde salen y lo que quedó fuera."""

    modulos: Mapping[str, ModuloDeObra]
    tablas: Mapping[str, TablaCostos]
    avisos: tuple[str, ...] = field(default_factory=tuple)
    #: 107:RF-248: clase → sus variantes por tensión y tamaño; ``modulos`` lleva la primera de cada clase.
    variantes: Mapping[str, tuple[ModuloDeObra, ...]] = field(default_factory=dict)

    @property
    def tipos(self) -> tuple[str, ...]:
        return tuple(t for t in TIPOS_OBRA if t in self.modulos) + tuple(
            sorted(t for t in self.modulos if t not in TIPOS_OBRA and t not in AUXILIARES))

    def modulo(self, tipo: str) -> ModuloDeObra:
        m = self.modulos.get(tipo)
        if m is None:
            motivo = next((a for a in self.avisos if a.startswith(f'{tipo}:')), '')
            raise ModuloFueraDeCatalogo(
                f'la obra «{tipo}» no tiene módulo estándar en el catálogo vigente'
                + (f' ({motivo})' if motivo else f'; el catálogo trae {", ".join(self.tipos) or "ninguna"}'))
        return m

    def para(self, tipo: str, *, kv: float | None = None, sn_mva: float | None = None,
             devanados: int | None = None) -> ModuloDeObra:
        """107:RF-248: el módulo de ``tipo`` para un equipo: el de su tensión y sus devanados con la menor potencia que
        lo cubre. Con un solo módulo por clase, un transformador de 220 kV costaba lo que uno de 60. Ninguna variante que
        lo cubra es :class:`ModuloFueraDeCatalogo`: no se toma la más parecida."""
        primera = self.modulo(tipo)
        validas = [m for m in self.variantes.get(tipo) or (primera,)
                   if (m.kv is None or kv is None or abs(float(kv) / m.kv - 1.0) <= TOLERANCIA_KV)
                   and (m.devanados is None or devanados is None or m.devanados == devanados)
                   and (m.sn_mva is None or sn_mva is None or m.sn_mva >= float(sn_mva) - 1e-3)]
        if not validas:
            pide = [f'{kv:g} kV'] if kv else []
            pide += [f'{sn_mva:g} MVA'] if sn_mva else []
            pide += [f'{devanados} devanados'] if devanados else []
            raise ModuloFueraDeCatalogo(f'la obra «{tipo}» no tiene módulo declarado para {", ".join(pide)}')
        return min(validas, key=lambda m: (m.sn_mva or 0.0, m.q_mvar or 0.0))

    def pares(self) -> tuple[tuple[str, str], ...]:
        """``(clase, código)`` de cada módulo: lo que lleva ``madrl_obras.ParametrosObras.modulos``."""
        return tuple((t, self.modulos[t].codigo) for t in self.tipos)

    def fuentes(self) -> dict[str, str]:
        return {a: f'{t.fuente.nombre} ({t.fuente.resolucion})' for a, t in self.tablas.items()}


def _en_tabla(m: ModuloDeObra, tabla: TablaCostos) -> tuple[bool, str]:
    if m.ambito == 'transmision':
        if tabla.buscar_modulo(m.codigo, m.zona) is not None:
            return True, ''
        return False, tabla.motivo_sin_modulo(m.codigo, m.zona)
    if tabla.buscar(m.codigo, m.tension, m.estructura, m.sector) is not None:
        return True, ''
    return False, tabla.motivo_sin_costo(m.codigo, m.tension, m.estructura, m.sector)


def catalogo_de_obras(declaracion: Mapping[str, Mapping[str, Any]], tablas: Mapping[str, TablaCostos]) -> CatalogoObras:
    """El catálogo de ``declaracion`` (clase → ``{codigo, ambito, unidad, zona, sector, estructura, tension}``) con solo
    los módulos que están en su tabla vigente; los demás, fuera y con su motivo (114:RF-71, RF-72)."""
    modulos: dict[str, ModuloDeObra] = {}
    variantes: dict[str, tuple[ModuloDeObra, ...]] = {}
    avisos: list[str] = []
    # 107:RF-248: una clase declara un módulo o la lista de sus variantes.
    entradas = [(tipo, x) for tipo, d in sorted((declaracion or {}).items())
                for x in (d if isinstance(d, (list, tuple)) else (d,))]
    for tipo, d in entradas:
        if not isinstance(d, Mapping) or not str(d.get('codigo') or '').strip():
            avisos.append(f'{tipo}: el perfil no declara su código de módulo')
            continue
        ambito = str(d.get('ambito') or 'transmision')
        m = ModuloDeObra(tipo, str(d['codigo']).strip(), ambito,
                         **{k: str(d.get(k) or '') for k in ('unidad', 'zona', 'sector', 'estructura', 'tension')},
                         devanados=int(d['devanados']) if d.get('devanados') is not None else None,
                         **{k: float(d[k]) for k in ('q_mvar', 'kv', 'sn_mva') if d.get(k) is not None})
        tabla = tablas.get(ambito)
        if tabla is None:
            avisos.append(f'{tipo}: sin tabla de costos de {ambito}')
            continue
        ok, motivo = _en_tabla(m, tabla)
        if not ok:
            avisos.append(f'{tipo}: {motivo}')
            continue
        modulos.setdefault(tipo, m)
        variantes[tipo] = (*variantes.get(tipo, ()), m)
    return CatalogoObras(modulos, dict(tablas), tuple(avisos), variantes)


def catalogo_desde_perfil(perfil: Mapping[str, Any], tablas: Mapping[str, TablaCostos], entregable: str
                          ) -> CatalogoObras:
    """El catálogo del entregable con la declaración de su perfil (``pit.modulos_obra`` o ``escalera.modulos_obra``)."""
    seccion, clave = CLAVE_DEL_PERFIL.get(entregable, ('escalera', 'modulos_obra'))
    return catalogo_de_obras(((perfil or {}).get(seccion) or {}).get(clave) or {}, tablas)


def costear_obras(catalogo: CatalogoObras, obras: Iterable[tuple[str, float] | tuple[str, float, str]]) -> dict:
    """``(clase, cantidad[, nombre])`` de cada obra valoradas con ``costos_fuentes.valorar_obra``: el mismo cálculo que la
    inversión de una alternativa del PIT. Una clase sin módulo levanta :class:`ModuloFueraDeCatalogo`."""
    elementos = []
    for o in obras:
        tipo, cantidad = o[0], o[1]
        nombre = o[2] if len(o) > 2 else ''
        elementos.append(catalogo.modulo(tipo).elemento(cantidad, nombre))
    usadas = {e['ambito'] for e in elementos}
    return costos_fuentes.valorar_obra(elementos, {a: t for a, t in catalogo.tablas.items() if a in usadas})


def costo_unitario(catalogo: CatalogoObras, tipo: str) -> tuple[float, str]:
    """El costo de una unidad del módulo de ``tipo`` y su moneda."""
    v = costear_obras(catalogo, [(tipo, 1.0)])
    if not v['valorados']:
        raise ModuloFueraDeCatalogo('; '.join(x['motivo'] for x in v['sin_costo']))
    x = v['valorados'][0]
    return float(x['costo']), str(x['moneda'])


def cambio_pit(catalogo: CatalogoObras, tipo: str, elemento: Mapping[str, Any], cantidad: float = 1.0,
               modulo: ModuloDeObra | None = None) -> dict[str, Any]:
    """El alta de una alternativa del PIT (``adaptadores/pit/alternativas.evaluar``) con el módulo de ``tipo``, o con la
    variante ``modulo`` que ya se eligió para el elemento (:meth:`CatalogoObras.para`)."""
    m = modulo or catalogo.modulo(tipo)
    if m.ambito != 'transmision':
        raise ModuloFueraDeCatalogo(f'la obra «{tipo}» tiene un módulo de {m.ambito}: el PIT valora con transmisión')
    costo = {'codigo': m.codigo, 'cantidad': float(cantidad)}
    if m.unidad:
        costo['unidad'] = m.unidad
    if m.zona:
        costo['zona'] = m.zona
    return {'accion': 'alta', 'elemento': dict(elemento), 'costo': costo, 'tipo_obra': tipo}


def costo_en_valor_presente(catalogo: CatalogoObras, tipo: str, cantidad: float, met: Metodologia,
                            coym_pct: float | None = None) -> dict[str, Any]:
    """La inversión del módulo y su valor presente con el COyM, a la tasa y el horizonte del entregable (114:RF-73):
    lo que cuesta una obra al agente y al optimizador, igual que en el PIT. Sin tasa u horizonte, sin valor presente."""
    v = costear_obras(catalogo, [(tipo, cantidad)])
    if not v['valorados']:
        raise ModuloFueraDeCatalogo('; '.join(x['motivo'] for x in v['sin_costo']))
    inversion = sum(x['costo'] for x in v['valorados'])
    tasa, horizonte = met.valor('tasa_actualizacion'), met.valor('horizonte_alternativas_anios')
    vp = (inversion * factor_valor_presente(float(tasa), int(horizonte), coym_pct)
          if tasa is not None and horizonte is not None else None)
    return {'tipo': tipo, 'codigo': catalogo.modulo(tipo).codigo, 'cantidad': float(cantidad), 'inversion': inversion,
            'moneda': v['valorados'][0]['moneda'], 'valor_presente': vp, 'coym_pct': coym_pct,
            'citas': list(met.citas(('tasa_actualizacion', 'horizonte_alternativas_anios', 'coym')))}


def parametros_con_la_norma(p: Any, met: Metodologia, kv: float, registro: Any, *, ser: bool = False) -> tuple[Any, list[str]]:
    """Los ``escalera_optima.Parametros`` (o cualquier dataclass con ``tasa``, ``vida`` y límites) con la tasa, la vida
    útil y los límites de la metodología del entregable (114:RF-76): lo que la norma da reemplaza al perfil; lo que no
    da se queda del perfil y se avisa."""
    cambios: dict[str, Any] = {}
    avisos: list[str] = []
    for campo, aspecto in (('tasa', 'tasa_actualizacion'), ('vida', 'vida_util_anios')):
        v = met.valor(aspecto)
        if v is None:
            avisos.append(f'{campo}: la metodología de {met.entregable} no trae {aspecto}; se queda la del perfil')
        else:
            cambios[campo] = int(v) if campo == 'vida' else float(v)
    lim = limites_por_nivel(registro, kv, ser=ser, fecha=met.fecha)
    for campo in ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct'):
        v = getattr(lim, campo)
        if v is None:
            avisos.append(f'{campo}: la norma no lo da en {kv:g} kV; se queda el del perfil')
        else:
            cambios[campo] = float(v)
    return replace(p, **cambios), avisos
