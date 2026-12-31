"""113:RF-94 a RF-98: cuándo conviene reentrenar una familia de modelos, y dónde: en Colab con una H100.

Usuario, 2026-12-06: «cuándo se debería reentrenar no debería ser cada vez que le da la gana: debe haber un requisito
y criterios para reentrenar». Hasta entonces el único criterio era la cuenta de datos nuevos (20 órdenes, 10 episodios,
un candidato de Colab) y la vigilancia de la web entrenaba en la GPU del equipo en cuanto se llegaba a ella: el 06-12 a
las 04:26 entrenó el PINN en la RTX 4060 con 45 órdenes que el operador había confirmado todas, es decir, con el modelo
en uso acertando en todas.

Una familia se recomienda para reentrenar solo si cumple las tres condiciones a la vez:

1. **Volumen**: datos nuevos válidos desde el último entrenamiento, al menos su mínimo y, si ya entrenó con datos, al
   menos la fracción de esos (113:RF-13).
2. **Necesidad**: no hay modelo en uso; o el modelo en uso falla en lo nuevo (su medida de la familia supera su umbral);
   o el modelo en uso tiene más de ``EDAD_MAXIMA_DIAS``. Con volumen y sin necesidad, los datos se acumulan: el modelo
   en uso sigue sirviendo y reentrenar no lo mejoraría.
3. **Espera**: pasaron al menos ``ENFRIAMIENTO_DIAS`` desde que la familia se preparó para Colab por última vez. Sin
   modelo en uso no hay espera.

La decisión no entrena nada: dice si conviene y por qué, con cada medida, para que el operador prepare el paquete de
Colab (113:RF-4) y lo lance en la H100 del cuaderno (113:RF-33).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

#: 113:RF-95: días mínimos entre dos reentrenos de la misma familia.
ENFRIAMIENTO_DIAS = 7
#: 113:RF-95: un modelo en uso más viejo que esto se reentrena con los datos nuevos aunque no falle en ellos: la red y
#: sus clientes cambian en un semestre aunque la medida de la familia no lo vea todavía.
EDAD_MAXIMA_DIAS = 180


@dataclass(frozen=True)
class Criterio:
    """El volumen mínimo y la medida de necesidad de una familia (113:RF-95)."""

    #: Datos nuevos mínimos, en la unidad de la familia.
    minimo: int
    #: Si ya entrenó con datos, la fracción mínima de esos que deben ser nuevos.
    fraccion: float
    #: Qué cuenta como dato nuevo, para el informe.
    unidad: str
    #: Qué mide la necesidad y su umbral; ``None`` si la familia no tiene medida propia (solo cuentan la falta de
    #: modelo en uso y su edad).
    medida: str | None = None
    umbral: float | None = None


#: 113:RF-95: el criterio de cada familia. Los mínimos son los de 026:RF-23 y 050:RF-57 (10 episodios, porque cada uno
#: es un alimentador entero medido por DIgSILENT) y los de 113:RF-13 para los corpus (50 ejemplos y un 20 %).
CRITERIOS: dict[str, Criterio] = {
    'interprete_ordenes': Criterio(50, 0.2, 'órdenes confirmadas o corregidas',
                                   'fracción de las órdenes nuevas que el operador corrigió', 0.10),
    'pinn_gemelo': Criterio(10, 0.2, 'episodios útiles del gemelo',
                            'fracción de los episodios nuevos fuera del dominio del modelo (027:RF-22)', 0.10),
    'madrl_obras': Criterio(10, 0.2, 'episodios de la escalera de obras'),
    'masac_obras': Criterio(10, 0.2, 'episodios de la escalera de obras'),
    'pronostico_demanda': Criterio(1, 0.0, 'libros nuevos o cambiados de la cabecera'),
}
# 113:RF-143, RF-150 (usuario, 2026-12-08: «sí, crea las familias que falten en Colab»): las familias que entrenan en
# Colab desde ese día y las dos del asistente que no tenían criterio, y por eso la vigilancia nunca las recomendaba.
CRITERIOS.update({
    # Un informe corregido es uno que el clasificador en uso puso en otro tipo o subtipo: el mismo umbral que las órdenes.
    'clasificador_informes': Criterio(20, 0.2, 'informes del operador',
                                      'fracción de los informes nuevos que el operador corrigió', 0.10),
    # Los corpus sellados se cuentan enteros: uno nuevo (otra huella) ya es otro contrato o más órdenes revisadas.
    'asistente_ordenes_llm': Criterio(1, 0.0, 'corpus v7 de órdenes sellados nuevos'),
    'asistente_redaccion': Criterio(1, 0.0, 'corpus de redacción sellados nuevos'),
    # Una norma nueva o un PIDE, VAD o VNR vigente cambiado (spec 116) cambian lo que el asistente debe citar.
    'asistente_conocimiento': Criterio(1, 0.0, 'fuentes nuevas o cambiadas de la biblioteca y de los antecedentes'),
    'pinn_fases': Criterio(10, 0.2, 'episodios desequilibrados con la tensión de cada fase'),
    # 118:RF-93: su unidad es una calibración confirmada en DIgSILENT.
    # 113:RF-187: su dato es la duración y el final de cada trabajo; con pocos más, las medianas no cambian.
    'masac_operacion': Criterio(50, 0.5, 'trabajos terminados en la web'),
    'multitarea_red': Criterio(20, 0.2, 'alimentadores calibrados y confirmados en DIgSILENT'),
})


def _fecha(valor: Any) -> datetime | None:
    if isinstance(valor, datetime):
        return valor
    if not valor:
        return None
    try:
        return datetime.fromisoformat(str(valor))
    except ValueError:
        return None


def _misma_zona(a: datetime, b: datetime) -> tuple[datetime, datetime]:
    """Compara fechas con y sin zona sin fallar: sin zona se toman como de la zona de la otra."""
    if (a.tzinfo is None) != (b.tzinfo is None):
        if a.tzinfo is None:
            a = a.replace(tzinfo=b.tzinfo)
        else:
            b = b.replace(tzinfo=a.tzinfo)
    return a, b


def decidir(familia: str, *, nuevos: int, al_entrenar: int = 0, hay_modelo_en_uso: bool,
            medida: float | None = None, en_uso_desde: Any = None, ultimo_entrenamiento: Any = None,
            ahora: datetime | None = None, por_revisar: int = 0) -> dict[str, Any]:
    """113:RF-95: si conviene reentrenar ``familia`` en Colab, con cada criterio, su valor y si se cumple.

    ``medida`` es la de necesidad de la familia (``Criterio.medida``) sobre los datos nuevos; ``None`` si no se pudo
    medir. ``en_uso_desde`` es cuándo se activó el modelo en uso y ``ultimo_entrenamiento`` cuándo se preparó la
    familia para Colab por última vez. ``por_revisar`` (113:RF-185) son los datos que aún no se sabe si enseñan: el
    motivo dice que la cuenta es parcial, sin la cifra, que cambiaría la línea anotada en cada vuelta.
    """
    if familia not in CRITERIOS:
        raise ValueError(f'familia sin criterio de reentreno: {familia} (conocidas: {", ".join(sorted(CRITERIOS))})')
    c = CRITERIOS[familia]
    ahora = ahora or datetime.now().astimezone()
    nuevos, al_entrenar = max(0, int(nuevos)), max(0, int(al_entrenar))

    volumen_ok = nuevos >= c.minimo and (al_entrenar <= 0 or nuevos >= c.fraccion * al_entrenar)
    volumen = {'cumple': volumen_ok, 'nuevos': nuevos, 'al_entrenar': al_entrenar, 'minimo': c.minimo,
               'fraccion': c.fraccion, 'unidad': c.unidad, 'por_revisar': max(0, int(por_revisar))}

    motivos_necesidad = []
    if not hay_modelo_en_uso:
        motivos_necesidad.append('no hay modelo en uso')
    if c.medida and medida is not None and c.umbral is not None and medida >= c.umbral:
        motivos_necesidad.append(f'{c.medida}: {medida:.0%}, umbral {c.umbral:.0%}')
    edad_dias = None
    desde = _fecha(en_uso_desde)
    if hay_modelo_en_uso and desde is not None:
        a, d = _misma_zona(ahora, desde)
        edad_dias = (a - d).days
        if edad_dias >= EDAD_MAXIMA_DIAS:
            motivos_necesidad.append(f'el modelo en uso tiene {edad_dias} días (máximo {EDAD_MAXIMA_DIAS})')
    necesidad = {'cumple': bool(motivos_necesidad), 'motivos': motivos_necesidad, 'medida': c.medida,
                 'valor': medida, 'umbral': c.umbral, 'edad_dias': edad_dias, 'edad_maxima_dias': EDAD_MAXIMA_DIAS}

    dias_desde = None
    ultimo = _fecha(ultimo_entrenamiento)
    if ultimo is not None:
        a, u = _misma_zona(ahora, ultimo)
        dias_desde = (a - u) / timedelta(days=1)
    espera_ok = not hay_modelo_en_uso or dias_desde is None or dias_desde >= ENFRIAMIENTO_DIAS
    espera = {'cumple': espera_ok, 'dias_desde_el_ultimo': None if dias_desde is None else round(dias_desde, 1),
              'minimo_dias': ENFRIAMIENTO_DIAS}

    recomendar = volumen_ok and necesidad['cumple'] and espera_ok
    if recomendar:
        motivo = (f'{nuevos} {c.unidad} nuevos y {"; ".join(motivos_necesidad)}: conviene reentrenarla en Colab '
                  f'(H100)')
    elif not volumen_ok:
        motivo = (f'{nuevos} {c.unidad} nuevos: faltan para el mínimo de {c.minimo}'
                  + (f' y el {c.fraccion:.0%} de los {al_entrenar} con que entrenó' if al_entrenar else ''))
    elif not necesidad['cumple']:
        motivo = (f'{nuevos} {c.unidad} nuevos, pero el modelo en uso sigue sirviendo'
                  + (f' ({c.medida}: {medida:.0%}, umbral {c.umbral:.0%})' if medida is not None and c.umbral else '')
                  + ': los datos se acumulan')
    else:
        motivo = (f'se preparó para Colab hace {dias_desde:.1f} días; el siguiente reentreno espera a los '
                  f'{ENFRIAMIENTO_DIAS} días')
    if por_revisar > 0:
        motivo += ' (cuenta parcial: aún se revisan los datos)'
    return {'familia': familia, 'recomendar': recomendar, 'donde': 'Colab (H100)', 'motivo': motivo,
            'criterios': {'volumen': volumen, 'necesidad': necesidad, 'espera': espera}}


def fraccion_corregidas(filas: list[dict[str, Any]]) -> float | None:
    """113:RF-95: la medida del intérprete: de sus órdenes nuevas, la fracción que el operador corrigió.

    Cada orden corregida es una que el modelo en uso interpretó mal; una confirmada, una que acertó. Sin órdenes nuevas
    no hay medida."""
    if not filas:
        return None
    corregidas = sum(1 for f in filas if str(f.get('origen') or '').startswith('corregid'))
    return corregidas / len(filas)
