"""108 T72 y T74 (RF-96 a RF-108): las tablas de la Guía del VNR (RCD 232-2017-OS/CD) que el inventario, su validación y
las instalaciones no eléctricas necesitan, del texto oficial a ``config/vnr/guia_tablas.json``, sin tocar el registro.

- Lee la copia de texto que dejó ``generar_guia_vnr_232.py`` junto al PDF y comprueba su huella contra la que guarda
  ``config/vnr/anexo5_formatos.json``: con otra copia no escribe nada.
- Anexo 3: los grupos, componentes y subcomponentes de las Tablas N° 1 a 5 (con su unidad de metrado y su unidad de
  costo, «-» cuando la Guía no le da costo propio) y las listas de códigos complementarios de las Tablas N° 7 a 31. La
  Tabla N° 6 (empresas) no se copia: la declara cada perfil, como en el registro (108:RF-80).
- Anexo 4: cada tabla con sus campos (tipo, ancho y decimales), para validar los identificadores (art. 9.3).
- Anexo 1, numeral 2: la tolerancia y las distancias máximas de los puntos, con su cita.
- Arts. 45 a 49: las Tablas N° 19 a 36 de las INE adaptadas, cada cifra comprobada literal en su cita.
- Art. 19.1: el corte y el plazo por el año en que se fijan las tarifas.

Una tabla o una cifra que el texto no trae como se espera detiene el generador (``GuiaError``): nada se rellena a mano.

Uso: python -I -X utf8 tools/normativa/generar_vnr_anexo3_ine.py --fuentes <carpeta de fuentes> --destino <repo>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generar_guia_vnr_232 import ACTO, SUBCARPETA, TXT, GuiaError, Texto, _exigir  # noqa: E402

SALIDA = Path('config') / 'vnr' / 'guia_tablas.json'
ESQUEMA = 'vnr_guia_tablas_v1'

#: Tablas N° 1 a 5 del Anexo 3: el grupo y los subcomponentes que deben salir del texto, en su orden. El E5 está dos
#: veces en el texto oficial (radios portátiles y otros equipos de comunicación): se conservan las dos filas.
GRUPOS = {
    1: ('1', 'MEDIA TENSIÓN', ['A1', 'A2', 'B1', 'C1', 'C2', 'C3', 'C4', 'D1']),
    2: ('2', 'SUBESTACIONES', ['A1', 'A2', 'A3', 'A4', 'A5', 'B1', 'B2']),
    3: ('3', 'BAJA TENSIÓN', ['A1.1', 'A1.2', 'A1.3', 'A2', 'A3', 'A4', 'A5', 'A6.1', 'A6.2', 'B1.1', 'B1.2', 'B2',
                              'B3', 'B4', 'B5', 'B6']),
    4: ('4', 'CONEXIONES', ['A1', 'A2']),
    5: ('5', 'INSTALACIONES NO ELÉCTRICAS', ['A1', 'A2', 'A3', 'A4', 'A5', 'B1', 'B2', 'B3', 'B4', 'B5', 'C1', 'C2',
                                            'C3', 'C4', 'D1', 'D2', 'D3', 'D4', 'E1', 'E2', 'E3', 'E4', 'E5', 'E5',
                                            'F1', 'F2', 'F3', 'G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7', 'G8', 'G9',
                                            'G10', 'H1']),
}
_SECUNDARIOS = ('Tensión/Estructura', 'Tipo de Instalación', 'Instalación', 'Tensión', 'Estructura', 'ESTRUCTURA',
                'Pastoral', 'Región', '-')
_SUB = re.compile(r'(?:^|\s)([A-H]\d+(?:\.\d)?) (.+?) (?:(' + '|'.join(re.escape(s) for s in _SECUNDARIOS)
                  + r') )?(km|Unidad|m2) (US\$|-)\s*$')

#: Tablas N° 7 a 31 del Anexo 3: los códigos que debe traer cada una (la descripción sale del texto).
COMPLEMENTARIAS = {
    7: ['CT', 'CG', 'AS', 'SER'], 8: ['A', 'B', 'T'],
    9: ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'X', 'Y', 'Z'],
    10: ['N', 'E', 'X', 'M', 'P'], 11: ['A', 'B', 'C', 'D', 'E', 'F', 'X'],
    12: list('ABCDEFGHIJKLMNOPQRS'), 13: ['JR', 'AV', 'VE', 'AU', 'CA', 'CR', 'PS', 'OV', 'MA', 'AL'],
    14: ['RE', 'SR', 'EX', 'AR', 'CO', 'LR', 'LC', 'LU', 'PP'], 15: ['1', '2', '3', '4', '5'],
    16: ['D', 'M', 'C'], 17: ['Z', 'M', 'L', 'P'], 18: ['HW', 'SO', 'BD', 'SA'],
    19: ['FV', 'EO', 'MH', 'GN', 'OT'], 20: ['A', 'S'], 21: ['DI', 'AP', 'AC', 'LI'], 22: ['NA', 'NC'],
    23: ['I', 'T', 'H', 'F'], 24: ['GE', 'SU', 'JE', 'PR', 'TE', 'AS'], 25: ['SC', 'UN', 'SE'],
    26: ['IN', 'RE', 'SL', 'SC', 'SF', 'FU', 'SE', 'PA', 'BC', 'BR', 'DB', 'DP', 'CA', 'CE', 'OT'],
    27: ['IN', 'CO', 'GO', 'SA', 'ED'], 28: ['SC', 'PE', 'PU', 'GP', 'RF'], 29: ['CO', 'SI', 'SE'],
    30: ['MA', '1N', '1C', '2N', '2C', 'MN', 'MC', 'BN', 'BC', 'ZN', 'ZC'],
    31: ['CMS0', 'CMS1', 'CMS2', 'CMS3', 'CMS4', 'CMS5', 'CMS6', 'CMS7', 'CMS8', 'DMS0', 'DMS1', 'DMS2', 'DMS3',
         'DMS4', 'DMS5', 'EAM0', 'EAM1', 'EAM2', 'SCD0', 'ERP0', 'ERP1', 'ERP2', 'ERP3', 'ERP4', 'OFC0', 'OFC1',
         'OFC2', 'OFC3', 'OFC4', 'OTR0'],
}
_NIVEL = re.compile(r'^(?:MEDIA TENSIÓN|ALTA TENSIÓN|MUY ALTA TENSIÓN|BAJA TENSIÓN) ')
_PIE = ('División de Distribución', 'Anexo 3', 'CÓDIGO DESCRIPCIÓN', 'NIVEL DE TENSIÓN')

_CAMPO = re.compile(r'^\s*(\d+)\s+(CARACTER|NUMERICO)\s+(\d+)(?:\s+(\d+))?\s+(\D.*?)\s*$')


def _cita_lineas(t: Texto, a: int, b: int) -> dict:
    """La cita de las líneas ``a`` a ``b`` (base 1, inclusive), con los espacios normalizados."""
    texto = '\n'.join(t.lineas[a - 1:b])
    paginas = sorted({t.pagina_de[k] for k in range(a - 1, b)})
    return {'cita_literal': re.sub(r'\s+', ' ', texto.replace('\f', ' ')).strip(), 'lineas': f'{a}-{b}',
            'pagina': str(paginas[0]) if len(paginas) == 1 else f'{paginas[0]}-{paginas[-1]}'}


def anexo3_grupos(t: Texto) -> list[dict]:
    """Tablas N° 1 a 5 del Anexo 3: cada subcomponente con su componente, su código secundario, su unidad de metrado
    y su unidad de costo («-»: la Guía no le da costo propio)."""
    ini = t.texto.find('LISTA DE CÓDIGOS DE GRUPOS')
    fin = t.texto.find('LISTA DE CÓDIGOS COMPLEMENTARIOS', ini)
    if ini < 0 or fin < 0:
        raise GuiaError(f'{ACTO}: no está la lista de grupos del Anexo 3')
    salida = []
    for n, (grupo, nombre, esperados) in GRUPOS.items():
        i = t.texto.find(f'Tabla N° {n}', ini)
        j = t.texto.find(f'Tabla N° {n + 1}', i) if n < 5 else fin
        if not 0 <= i < j <= fin or nombre not in t.texto[max(ini, i - 200):i]:
            raise GuiaError(f'{ACTO}: no está la Tabla N° {n} del Anexo 3 ({nombre})')
        a, b = t.texto.count('\n', 0, i) + 1, t.texto.count('\n', 0, j)
        componente, subs = '', []
        for linea in t.lineas[a:b]:
            limpia = re.sub(r'\s+', ' ', linea.replace('\f', '')).strip()
            m = _SUB.search(limpia)
            if not m:
                continue
            delante = limpia[:m.start(1)].strip()
            if delante and re.match(r'^[A-H] ', delante):
                componente = delante[0]
            subs.append({'componente': componente or m.group(1)[0], 'codigo': m.group(1), 'nombre': m.group(2),
                         'secundario': m.group(3) or '', 'unidad_metrado': m.group(4), 'unidad_costo': m.group(5)})
        if [s['codigo'] for s in subs] != esperados:
            raise GuiaError(f'{ACTO}: Tabla N° {n} del Anexo 3 leída con otros subcomponentes: '
                            f'{[s["codigo"] for s in subs]}')
        cita = _cita_lineas(t, a, b)
        salida.append({'tabla': n, 'grupo': grupo, 'nombre': nombre, 'lineas': cita['lineas'], 'pagina': cita['pagina'],
                       'subcomponentes': subs})
    return salida


def anexo3_complementarias(t: Texto) -> dict:
    """Tablas N° 7 a 31 del Anexo 3: código → descripción, con sus líneas. Las descripciones partidas en varias líneas
    (Tabla N° 8 con su relé, Tabla N° 30 con su sector) se unen a la fila de su código."""
    ini = t.texto.find('LISTA DE CÓDIGOS COMPLEMENTARIOS')
    fin = t.texto.find('ANEXO 4', ini)
    salida = {}
    for n, esperados in COMPLEMENTARIAS.items():
        i = t.texto.find(f'Tabla N° {n}', ini)
        j = t.texto.find(f'Tabla N° {n + 1}', i + 5) if n < 31 else fin
        if not ini < i < j <= fin:
            raise GuiaError(f'{ACTO}: no está la Tabla N° {n} del Anexo 3')
        a, b = t.texto.count('\n', 0, i) + 1, t.texto.count('\n', 0, j)
        lineas = [re.sub(r'\s+', ' ', x.replace('\f', '')).strip() for x in t.lineas[a:b]]
        lineas = [x for x in lineas if x and not x.startswith(_PIE) and not x.startswith('Página')]
        titulo, filas, ultimo = lineas[0], {}, None
        pendientes = list(esperados)
        for x in lineas[1:]:
            x = _NIVEL.sub('', x)
            cab = pendientes[0] if pendientes else None
            if cab is not None and (x == cab or x.startswith(cab + ' ')):
                filas[cab] = x[len(cab):].strip()
                ultimo = cab
                pendientes.pop(0)
            elif ultimo is not None and not x.startswith('(*)'):
                filas[ultimo] = f'{filas[ultimo]} {x}'.strip()
        if pendientes:
            raise GuiaError(f'{ACTO}: Tabla N° {n} del Anexo 3 sin los códigos {pendientes}')
        cita = _cita_lineas(t, a, b)
        salida[str(n)] = {'titulo': titulo, 'codigos': filas, 'lineas': cita['lineas'], 'pagina': cita['pagina']}
    return salida


def anexo4(t: Texto) -> dict:
    """Anexo 4: cada tabla (N° 1 a 54) con su título y sus campos (número, tipo, ancho y decimales)."""
    ini = t.texto.find('ESTRUCTURA DE DATOS')
    fin = t.texto.find('FORMATOS DE VALORACI', ini)
    a, b = t.texto.count('\n', 0, ini) + 1, t.texto.count('\n', 0, fin)
    tablas: dict[str, dict] = {}
    actual = None
    for k in range(a, b):
        linea = t.lineas[k].replace('\f', '')
        m = re.match(r'^\s*Tabla N° (\d+)\s*$', linea)
        if m:
            titulo = re.sub(r'\s+', ' ', t.lineas[k + 1]).strip()
            actual = {'titulo': titulo, 'linea': k + 1, 'pagina': str(t.pagina_de[k]), 'campos': []}
            tablas[m.group(1)] = actual
            continue
        m = _CAMPO.match(linea)
        if m and actual is not None:
            actual['campos'].append({'campo': int(m.group(1)), 'tipo': m.group(2), 'ancho': int(m.group(3)),
                                     'decimales': int(m.group(4) or 0), 'descripcion': m.group(5)})
    if sorted(map(int, tablas)) != list(range(1, 55)):
        raise GuiaError(f'{ACTO}: Anexo 4 leído con otras tablas: {sorted(map(int, tablas))}')
    for n, tab in tablas.items():
        numeros = [c['campo'] for c in tab['campos']]
        if not numeros or numeros != list(range(1, len(numeros) + 1)):
            raise GuiaError(f'{ACTO}: Tabla N° {n} del Anexo 4 con campos {numeros}')
    if tablas['11']['campos'][0]['ancho'] != 12 or tablas['1']['campos'][0]['ancho'] != 4:
        raise GuiaError(f'{ACTO}: Anexo 4 con anchos inesperados')
    return tablas


def anexo1_puntos(t: Texto) -> dict:
    """Anexo 1, numeral 2: la tolerancia (2.2) y las distancias máximas de los puntos (2.7, 2.10, 2.12 y 2.16)."""
    def c(ini, fin, *lits):
        return _exigir(t.cita(ini, fin), *lits)
    return {
        'tolerancia_m': {'valor': 0.10, **c('2.2. Dos coordenadas', '2.3.', 'valor máximo de 10 cm')},
        'salida_mt_m': {'valor': 50.0, 'sin_restriccion': ['AS', 'SER'],
                        **c('2.7. Salida de Media', '2.8.', 'no debe estar a más de 50 m',
                            'AS (alimentador secundario) y SER (sistema eléctrico rural) no se aplica')},
        'nodo_enlace_m': {'valor': 5.0, **c('2.10. Nodo de Enlace', '2.11.', 'no debe estar a más de 5 m')},
        'salida_bt_m': {'valor': 6.0, **c('2.12. Salida de Baja', '2.13.', 'no debe estar a más de 6 m')},
        'luminaria_m': {'valor': 2.0, **c('2.16. Equipo de Alumbrado', '2.17.', 'no debe estar a más de 2 m')},
    }


def ine(t: Texto) -> dict:
    """Arts. 45 a 49: las Tablas N° 19 a 36, cada cifra comprobada literal en la cita de su artículo."""
    tras = '45.1 El dimensionamiento'
    a46 = _exigir(t.cita('Artículo 46.-', 'Artículo 47.-', despues=tras),
                  'Montacargas 6 200 Camión Grúa 40', 'Automóvil 15 150 Camioneta 15',
                  'Se comparten las áreas de maniobra con el almacén de equipos',
                  'Sede empresarial 1400 Unidad de Negocio 700 Servicio Eléctrico 300',
                  'se considera un 30% del área destinada como terreno para oficinas',
                  'Cada 200 Tipo 1 – 200 m2', 'De 100 a 199 Tipo 2 – 100 m2', 'De 0 a 100 Tipo 3 – 60 m2',
                  'Materiales 400 200 100 Desechos 100 50 20')
    a47 = _exigir(t.cita('Artículo 47.-', 'Artículo 48.-', despues=tras),
                  'Montacargas 6 Camión Grúa 40', 'Automóvil 15 Camioneta 15',
                  'Oficinas 20 15 15 3 2 por empleado', 'Sala de reunión 30 20 20 por funcionario',
                  '5 4 3 por funcionario', 'De 1 a 6 empleados', 'De 7 a 20 empleados 1L + 1U + 1I 1L + 1I 12',
                  'De 21 a 60 empleados 2L + 2U + 2I 2L + 2I 18', 'De 61 a 150 empleados 3L + 3U + 3I 3L + 3I 24',
                  'adicionales 1L + 1U + 1I 1L + 1I 12', 'Atención al público 2 4 por empleado 6 4 total',
                  'Recepción 20 total', 'Áreas de tránsito 2,50 por empleado', 'Laboratorio de medidores 50 total',
                  'Centro de Control 50 total', 'Comedor 20 m2 + (1,25 m2 por comensal) máximo 40 comensales',
                  'Servicios médicos asistenciales 12 total', 'Ascensores 12 m2 por piso a partir del 5° piso',
                  'se considera un 30% del área destinada como edificación para áreas de tránsito',
                  'Área total requerida (m2) 200', 'Área total requerida (m2) 100', 'Área total requerida (m2) 60',
                  'Materiales 200 100 50')
    a48 = _exigir(t.cita('Artículo 48.-', 'Artículo 49.-', despues=tras),
                  'Automóvil 1 1 por funcionario', 'Camioneta pick up 1 por gerencia de línea',
                  'Camioneta pick up 4x2 1 <10000 clientes', 'Camioneta pick up 4x4 1 >10000 - <25000 clientes',
                  '1 1 >25000 - <50000 clientes', '1 1 1 >50000 - <100000 clientes', '2 1 2 Cada 100000 clientes',
                  '1 >10000 - < 50000 clientes 1 cada 50000 clientes adicionales',
                  '1 >30000 - < 100000 clientes 1 cada 100000 clientes adicionales',
                  'Se reconoce siempre y cuando la empresa haya adquirido el vehículo',
                  'Montacargas 1 Cada 100000 clientes', 'la empresa demuestre la existencia de los mismos')
    a49 = _exigir(t.cita('Artículo 49.-', 'Tabla N° 37', despues=tras),
                  'Gerente 1 1 1 1 por cada recurso humano Sub gerente 1 1 1 1 Jefe de área 1 1 Profesional 1 '
                  'Técnico 1 Asistente administrativo 1 1',
                  'Laptop PC Monitor 24” Teléfono Móvil Impresora multifuncional',
                  'Gerente 1 1 1 1 por cada recurso humano Sub gerente 1 1 1 1 Jefe de área 1 1 1 1 Cada 15 '
                  'trabajadores Profesional 1 1 Técnico 1 1 Asistente administrativo 1 1',
                  'se reconocen siempre y cuando la empresa demuestre la existencia',
                  'se evalúan en base a la información presentada por las empresas')
    a45 = _exigir(t.cita('45.1 El dimensionamiento', 'Artículo 46.-'),
                  'se realizará a nivel de Unidades de Gestión', 'En ningún caso, este dimensionamiento debe exceder los metrados de las INE reportadas',
                  'a partir de la revisión de la información reportada por las empresas')
    cargos = ('GE', 'SU', 'JE', 'PR', 'TE', 'AS')
    return {
        'art_45': {k: a45[k] for k in ('cita_literal', 'lineas', 'pagina')},
        'art_46': {
            'cita': {k: a46[k] for k in ('lineas', 'pagina')},
            'tabla_19': {'estacionamiento_m2': {'montacargas': 6.0, 'camion_grua': 40.0}, 'maniobra_max_m2': 200.0},
            'tabla_20': {'estacionamiento_m2': {'automovil': 15.0, 'camioneta': 15.0}, 'maniobra_max_m2': 150.0,
                         'maniobra_compartida_con': 'A1'},
            'tabla_21': {'piso_max_m2': {'SC': 1400.0, 'UN': 700.0, 'SE': 300.0}, 'areas_libres': 0.30},
            'tabla_22': {'tipo_1': {'cada_miles': 200, 'm2': 200.0}, 'tipo_2': {'desde_miles': 100, 'm2': 100.0},
                         'tipo_3': {'hasta_miles': 100, 'm2': 60.0}, 'areas_libres': 0.30},
            'tabla_23': {'materiales_m2': {'SC': 400.0, 'UN': 200.0, 'SE': 100.0},
                         'desechos_m2': {'SC': 100.0, 'UN': 50.0, 'SE': 20.0}},
        },
        'art_47': {
            'cita': {k: a47[k] for k in ('lineas', 'pagina')},
            'tabla_24': {'montacargas': 6.0, 'camion_grua': 40.0},
            'tabla_25': {'automovil': 15.0, 'camioneta': 15.0},
            'tabla_26': {'oficina_por_empleado_m2': dict(zip(cargos, (20.0, 15.0, 15.0, 3.0, 2.0, 2.0))),
                         'sala_reunion_por_funcionario_m2': {'GE': 30.0, 'SU': 20.0, 'JE': 20.0},
                         'bano_por_funcionario_m2': {'GE': 5.0, 'SU': 4.0, 'JE': 3.0},
                         'banos_comunes_m2': [[6, 6.0], [20, 12.0], [60, 18.0], [150, 24.0]],
                         'banos_por_cada_60_adicionales_m2': 12.0},
            'tabla_27': {'cobranza_por_empleado_m2': 2.0, 'atencion_presencial_por_empleado_m2': 4.0,
                         'atencion_banos_m2': 6.0, 'atencion_almacen_m2': 4.0, 'recepcion_m2': 20.0,
                         'transito_por_empleado_m2': 2.5, 'laboratorio_medidores_m2': 50.0,
                         'centro_control_m2': 50.0, 'comedor_base_m2': 20.0, 'comedor_por_comensal_m2': 1.25,
                         'comedor_max_comensales': 40, 'servicios_medicos_m2': 12.0, 'ascensor_por_piso_m2': 12.0,
                         'ascensor_desde_piso': 5, 'transito_interior': 0.30},
            'tablas_28_30': {'tipo_1': 200.0, 'tipo_2': 100.0, 'tipo_3': 60.0},
            'tabla_31': {'materiales_m2': {'SC': 200.0, 'UN': 100.0, 'SE': 50.0}},
        },
        'art_48': {
            'cita': {k: a48[k] for k in ('lineas', 'pagina')},
            'tabla_32': {'automovil_por_funcionario': {'GE': 1, 'SU': 1}, 'pickup_por_gerencia_de_linea': 1},
            # Columnas: operaciones de distribución, ingeniería y obras, actividades comerciales.
            'tabla_33': {'pickup_4x2': [[0, 10000, [1, 0, 0]]],
                         'pickup_4x4': [[10000, 25000, [1, 0, 0]], [25000, 50000, [1, 0, 1]],
                                        [50000, 100000, [1, 1, 1]]],
                         'pickup_4x4_cada_100000': [2, 1, 2],
                         'grua_ap': {'desde': 10000, 'primera_hasta': 50000, 'una_cada_adicionales': 50000},
                         'tct': {'desde': 30000, 'primera_hasta': 100000, 'una_cada_adicionales': 100000,
                                 'solo_si_adquirido': True}},
            'tabla_34': {'montacargas_cada_clientes': 100000},
        },
        'art_49': {
            'cita': {k: a49[k] for k in ('lineas', 'pagina')},
            # escritorio gama alta, escritorio simple, mesa de reuniones, kit de 2 sillas, credenza
            'tabla_35': {'GE': [1, 0, 1, 1, 1], 'SU': [1, 0, 1, 1, 1], 'JE': [0, 1, 0, 1, 0], 'PR': [0, 1, 0, 0, 0],
                         'TE': [0, 1, 0, 0, 0], 'AS': [0, 1, 0, 1, 0]},
            # laptop, PC, monitor 24", teléfono móvil, impresora multifuncional
            'tabla_36': {'GE': [1, 0, 1, 1, 1], 'SU': [1, 0, 1, 1, 1], 'JE': [1, 0, 1, 1, 0], 'PR': [0, 1, 1, 0, 0],
                         'TE': [0, 1, 1, 0, 0], 'AS': [0, 1, 1, 0, 0]},
            'impresora_cada_trabajadores': 15,
        },
    }


def art_19_1(t: Texto) -> dict:
    return _exigir(t.cita('19.1 La información', '19.2'),
                   'al 31 de diciembre del año anterior a aquel en que se fijan las tarifas',
                   'último día hábil del mes de febrero del año en que se fijan las tarifas')


def generar(texto: str) -> dict:
    t = Texto(texto)
    return {'esquema': ESQUEMA, 'acto': ACTO, 'sha256_texto': hashlib.sha256(texto.encode('utf-8')).hexdigest(),
            'generado_por': 'tools/normativa/generar_vnr_anexo3_ine.py',
            'nota': 'La Tabla N° 6 del Anexo 3 (empresas) no se copia: la declara cada perfil.',
            'anexo3': {'grupos': anexo3_grupos(t), 'tablas': anexo3_complementarias(t)},
            'anexo4': anexo4(t), 'anexo1_puntos': anexo1_puntos(t), 'ine': ine(t), 'art_19_1': art_19_1(t)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--fuentes', required=True, help='carpeta raíz de las fuentes oficiales (fuera de git)')
    ap.add_argument('--destino', required=True, help='raíz del repositorio')
    a = ap.parse_args()
    destino = Path(a.destino)
    texto = (Path(a.fuentes) / SUBCARPETA / TXT).read_text(encoding='utf-8')
    registrada = json.loads((destino / 'config' / 'vnr' / 'anexo5_formatos.json').read_text(encoding='utf-8'))
    huella = hashlib.sha256(texto.encode('utf-8')).hexdigest()
    if huella != registrada['sha256_texto']:
        raise GuiaError(f'{ACTO}: la copia de texto ({huella[:16]}) no es la registrada '
                        f'({registrada["sha256_texto"][:16]}): regenérela con generar_guia_vnr_232.py')
    datos = generar(texto)
    (destino / SALIDA).write_text(json.dumps(datos, ensure_ascii=False, indent=1) + '\n', encoding='utf-8',
                                  newline='\n')
    print(f'{ACTO}: Anexo 3 con {sum(len(g["subcomponentes"]) for g in datos["anexo3"]["grupos"])} subcomponentes y '
          f'{len(datos["anexo3"]["tablas"])} tablas complementarias; Anexo 4 con {len(datos["anexo4"])} tablas')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
