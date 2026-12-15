"""022:RF-128 — la red de un proyecto de DIgSILENT auditada contra el DGS del archivo: SED, tramos y fuentes que faltan
o sobran, el mismo código en otro sitio, el tipo de catálogo, el largo y las fases, lo que no está dibujado y las SED de
las cargas nuevas frente a las del sistema.

Caso real (2026-12-11): las copias «(1)» de Nasca y Pisco se convirtieron del archivo del 03-08 y el que vale es el de
octubre. La red de estas pruebas es sintética, de tamaño aleatorio."""
from __future__ import annotations

import copy
import os
import random

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion import auditoria_red as ar

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


def _red(n_tramos: int, rnd: random.Random) -> dict:
    """Un alimentador radial: la barra de la SET, ``n_tramos`` tramos, una SED al final de cada uno y una fuente."""
    t: dict[str, list[dict]] = {c: [] for c in ('ElmNet', 'ElmTerm', 'ElmLne', 'ElmTr2', 'ElmXnet', 'StaCubic',
                                                'ElmFeeder', 'TypLne', 'TypTr2', 'ElmCoup')}
    t['ElmNet'].append({'FID': 'N', 'loc_name': 'Red', 'fold_id': ''})
    t['TypLne'] += [{'FID': 'TL1', 'loc_name': 'AAAC_35'}, {'FID': 'TL2', 'loc_name': 'AAAC_70'}]
    t['TypTr2'] += [{'FID': 'TT1', 'loc_name': 'TR_50kVA'}, {'FID': 'TT2', 'loc_name': 'TR_100kVA'}]
    cub = iter(range(1, 10 ** 6))

    def barra(nombre, lat, lon, kv='10'):
        t['ElmTerm'].append({'FID': f'B_{nombre}', 'loc_name': nombre, 'fold_id': 'N', 'uknom': kv,
                             'GPSlat': f'{lat:.7f}', 'GPSlon': f'{lon:.7f}', 'phtech': '0'})
        return f'B_{nombre}'

    def une(barra_fid, elem_fid, lado, fases=('0', '1', '2')):
        t['StaCubic'].append({'FID': f'C{next(cub)}', 'fold_id': barra_fid, 'obj_id': elem_fid, 'obj_bus': str(lado),
                              'it2p1': fases[0], 'it2p2': fases[1], 'it2p3': fases[2]})

    set_ = barra('SET_10', -14.0, -75.0)
    t['ElmXnet'].append({'FID': 'X1', 'loc_name': 'Fuente SET', 'fold_id': 'N'})
    une(set_, 'X1', 0)
    anterior = set_
    for i in range(n_tramos):
        b = barra(f'N{i}', -14.0 - 0.001 * (i + 1), -75.0 + 0.0005 * rnd.random())
        t['ElmLne'].append({'FID': f'L{i}', 'loc_name': f'SEC_{i}', 'fold_id': 'N', 'typ_id': 'TL1',
                            'dline': f'{0.1 + rnd.random():.4f}', 'nlnum': '1'})
        une(anterior, f'L{i}', 0)
        une(b, f'L{i}', 1)
        if i == 0:
            t['ElmFeeder'].append({'FID': 'F1', 'loc_name': 'A101', 'fold_id': 'N',
                                   'obj_id': t['StaCubic'][-2]['FID']})
        bt = barra(f'SE{i}_BT', -14.0 - 0.001 * (i + 1), -75.0, kv='0.22')
        t['ElmTr2'].append({'FID': f'T{i}', 'loc_name': f'TR_SE{i}', 'fold_id': 'N', 'typ_id': 'TT1', 'ntnum': '1'})
        une(b, f'T{i}', 0)
        une(bt, f'T{i}', 1)
        anterior = b
    return {c: {'rows_dict': filas} for c, filas in t.items()}


def _fila(red, clase, nombre):
    return next(r for r in red[clase]['rows_dict'] if r['loc_name'] == nombre)


@pytest.mark.parametrize('k', range(3))
def test_022_rf131_la_misma_red_esta_al_dia(k):
    rnd = random.Random(SEMILLA + k)
    archivo = _red(rnd.randint(3, 40), rnd)
    informe = ar.auditar(copy.deepcopy(archivo), archivo)
    assert informe['al_dia'], SEMILLA
    assert 'al día' in ar.frase(informe)


@pytest.mark.parametrize('k', range(3))
def test_022_rf131_dice_lo_que_falta_sobra_cambia_y_se_movio(k):
    rnd = random.Random(SEMILLA + k)
    n = rnd.randint(6, 40)
    archivo = _red(n, rnd)
    proyecto = copy.deepcopy(archivo)
    i_falta, i_tipo, i_mueve, i_fases = rnd.sample(range(1, n - 1), 4)
    # La SED del archivo que el proyecto no trae, el tramo con otro tipo, la barra en otro sitio y un tramo bifásico.
    proyecto['ElmTr2']['rows_dict'] = [r for r in proyecto['ElmTr2']['rows_dict'] if r['loc_name'] != f'TR_SE{i_falta}']
    _fila(proyecto, 'ElmLne', f'SEC_{i_tipo}')['typ_id'] = 'TL2'
    _fila(proyecto, 'ElmTerm', f'N{i_mueve}')['GPSlat'] = str(float(_fila(archivo, 'ElmTerm', f'N{i_mueve}')['GPSlat'])
                                                              + 0.001)
    for c in proyecto['StaCubic']['rows_dict']:
        if c['obj_id'] == f'L{i_fases}':
            c['it2p3'] = '-1'
    # Lo que sobra: una SED que el archivo ya no tiene.
    proyecto['ElmTr2']['rows_dict'].append({'FID': 'TX', 'loc_name': 'TR_VIEJA', 'fold_id': 'N', 'typ_id': 'TT1',
                                            'ntnum': '1'})
    informe = ar.auditar(proyecto, archivo)
    assert not informe['al_dia']
    assert informe['clases']['ElmTr2']['faltan'] == [f'TR_SE{i_falta}'], SEMILLA
    assert informe['clases']['ElmTr2']['sobran'] == ['TR_VIEJA']
    assert informe['clases']['ElmLne']['cambian'][f'SEC_{i_tipo}']['tipo'] == ('AAAC_70', 'AAAC_35')
    assert 'fases' in informe['clases']['ElmLne']['cambian'][f'SEC_{i_fases}']
    movida = next(m for m in informe['movidas'] if m['barra'] == f'N{i_mueve}')
    assert 100 < movida['metros'] < 120 and movida['alimentadores'] == ['A101']
    assert f'N{i_mueve}' not in informe['clases']['ElmTerm']['faltan']
    assert f'TR_SE{i_falta}' in informe['por_alimentador']['A101']['faltan']['ElmTr2']
    texto = ar.frase(informe)
    assert 'SED: 1 faltan, 1 sobran' in texto and '1 barras con el mismo código en otro sitio' in texto


def test_022_rf131_lo_que_no_esta_dibujado():
    rnd = random.Random(SEMILLA)
    archivo = _red(5, rnd)
    proyecto = copy.deepcopy(archivo)
    todos = {r['FID'] for c in ar.CLASES_DIBUJADAS for r in proyecto[c]['rows_dict']}
    informe = ar.auditar(proyecto, archivo, dibujados=todos - {'T2', 'L3'})
    assert informe['sin_dibujo'] == {'ElmLne': ['SEC_3'], 'ElmTr2': ['TR_SE2']}
    assert 'sin dibujar' in ar.frase(informe)


def test_022_rf131_las_sed_de_las_cargas_nuevas_como_las_del_sistema():
    nuevas = [
        {'sed': 'SE_CLIENTE_1', 'tipo_tr': 'TR_100kVA', 'tipos_lne': ['AAAC_35'], 'barras_mt': ['M1'],
         'barras_bt': ['B1'], 'dibujada': True},
        {'sed': 'SE_CLIENTE_2', 'tipo_tr': 'TR_X', 'tipos_lne': ['CABLE_RARO'], 'barras_mt': ['M2'], 'barras_bt': [],
         'dibujada': False},
    ]
    r = ar.auditar_nuevas(nuevas, tipos_tr={'TR_100kVA'}, tipos_lne={'AAAC_35'})
    assert r[0]['como_el_sistema'] and not r[0]['faltas']
    assert not r[1]['como_el_sistema']
    assert r[1]['faltas'] == ['sin barra de baja', 'transformador con un tipo fuera del catálogo (TR_X)',
                              'tramo con un tipo fuera del catálogo (CABLE_RARO)', 'no está dibujada']


# ------------------------------------------------------------------ la lectura de DIgSILENT
class _O:
    def __init__(self, nombre, clase, padre=None, **attrs):
        self.loc_name, self._clase, self._padre, self._hijos = nombre, clase, padre, []
        self.__dict__.update(attrs)
        if padre is not None:
            padre._hijos.append(self)

    def GetClassName(self):
        return self._clase

    def GetParent(self):
        return self._padre

    def GetFullName(self):
        return (self._padre.GetFullName() + '\\' if self._padre else '\\') + f'{self.loc_name}.{self._clase}'

    def GetContents(self, patron='*', recursivo=0):
        clase = patron.split('.', 1)[1] if '.' in patron else None
        out = []
        for h in self._hijos:
            if clase is None or h._clase == clase:
                out.append(h)
            if recursivo:
                out += h.GetContents(patron, 1)
        return out


class _App:
    def __init__(self, prj):
        self.prj = prj

    def GetCalcRelevantObjects(self, patron):
        return [o for o in self.prj.GetContents(patron, 1) if self._en_red(o)]

    @staticmethod
    def _en_red(o):
        p = o.GetParent()
        while p is not None:
            if p.GetClassName() in ('IntSstage', 'IntScheme'):
                return False
            p = p.GetParent()
        return True


def test_022_rf131_la_lectura_de_digsilent_se_compara_como_un_dgs():
    """La red leída por la API (``tools/auditar_red_pf.py``) tiene la forma del DGS: la misma red en el archivo y en el
    proyecto sale al día, y lo que está en una variación no cuenta como de la red base."""
    guion = cargar_herramienta('auditar_red_pf.py', 'auditar_red_pf_131', tools_en_path=True)
    prj = _O('Sistema', 'IntPrj')
    red = _O('Red', 'ElmNet', _O('Network Data', 'IntPrjfolder', prj))
    tl = _O('AAAC_35', 'TypLne', _O('Tipos', 'IntPrjfolder', prj))
    b0 = _O('SET_10', 'ElmTerm', red, uknom=10.0, GPSlat=-14.0, GPSlon=-75.0, phtech=0, outserv=0)
    b1 = _O('N0', 'ElmTerm', red, uknom=10.0, GPSlat=-14.001, GPSlon=-75.0, phtech=0, outserv=0)
    lne = _O('SEC_0', 'ElmLne', red, typ_id=tl, dline=0.2, nlnum=1)
    c0 = _O('C0', 'StaCubic', b0, obj_id=lne, obj_bus=0, it2p1=0, it2p2=1, it2p3=2)
    _O('C1', 'StaCubic', b1, obj_id=lne, obj_bus=1, it2p1=0, it2p2=1, it2p3=2)
    _O('A101', 'ElmFeeder', red, obj_id=c0)
    # Una barra de una variación del operador: no es de la red base.
    _O('EN_VARIACION', 'ElmTerm', _O('Etapa', 'IntSstage', _O('Var', 'IntScheme', prj)), uknom=10.0)
    grafico = _O('Unifilar', 'IntGrfnet', prj)
    for o in (b0, b1, lne):
        _O(f'G_{o.loc_name}', 'IntGrf', grafico, pDataObj=o)
    inv = guion.inventario(_App(prj), prj)
    assert sorted(r['loc_name'] for r in inv['ElmTerm']['rows_dict']) == ['N0', 'SET_10']
    assert inv['TypLne']['rows_dict'][0]['loc_name'] == 'AAAC_35'
    informe = ar.auditar(inv, copy.deepcopy(inv), dibujados=guion.dibujados(prj))
    assert informe['al_dia'] and not informe['sin_dibujo'], informe['conteo']
    from convertersmartgrid.aplicacion.actualizacion_red import alimentadores_de

    assert alimentadores_de(inv)[('ElmLne', 'SEC_0')] == {'A101'}
