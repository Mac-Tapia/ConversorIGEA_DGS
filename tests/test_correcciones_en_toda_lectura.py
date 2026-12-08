"""039:RF-56: toda lectura de la hoja de un medidor de cabecera aplica su corrección registrada en la empresa.

Nasca (2026-12-08): la calibración corregía L-LL122, L-LL123, L-LL124 y B-LL1T1 (Llipata), pero el pronóstico, el
crecimiento, el valle y el instante del sistema leían esas hojas en crudo. Los demás medidores se leen tal cual.
"""
from __future__ import annotations

import ast
from pathlib import Path

from convertersmartgrid.aplicacion.demanda_medida import Cabecera
from convertersmartgrid.dominio import correcciones_empresa as ce

RAIZ = Path(__file__).resolve().parents[1]
LL = {'medidor': 'L-LL122', 'factor': 0.1, 'absoluto': True, 'desde': '', 'motivo': 'prueba',
      'registrada': '2026-12-08T07:00:00'}


def test_039_rf56_cabecera_sin_correcciones_aplica_las_de_la_empresa(tmp_path):
    libro = tmp_path / 'cabecera.xlsx'
    libro.write_bytes(b'')
    ce.al_registro('correcciones_cabecera', LL)
    cab = Cabecera([libro])
    assert [c['medidor'] for c in cab.correcciones] == ['L-LL122']
    # Una lista vacía explícita es «ninguna» a propósito.
    assert Cabecera([libro], correcciones=()).correcciones == []


def test_039_rf56_solo_los_medidores_registrados_se_corrigen():
    ce.al_registro('correcciones_cabecera', LL)
    vigentes = ce.correcciones_de_la_empresa()
    assert {c['medidor'] for c in vigentes} == {'L-LL122'}


def test_039_rf56_la_huella_cambia_con_una_correccion_nueva_y_no_al_repetirla():
    vacia = ce.huella_de_correcciones()
    ce.al_registro('correcciones_cabecera', LL)
    una = ce.huella_de_correcciones()
    assert una != vacia
    ce.al_registro('correcciones_cabecera', {**LL, 'registrada': '2026-12-08T08:00:00'})
    assert ce.huella_de_correcciones() == una
    ce.al_registro('correcciones_cabecera', {**LL, 'medidor': 'L-LL124', 'desde': '2026-01'})
    assert ce.huella_de_correcciones() != una


def _vacia(nodo: ast.AST) -> bool:
    return isinstance(nodo, (ast.Tuple, ast.List)) and not nodo.elts


def test_039_rf56_ningun_lector_del_conversor_salta_las_correcciones():
    """Comprobación permanente (081): ni ``Cabecera``, ni ``maximas``, ni ``maximas_por_barra`` con una lista vacía."""
    malas = []
    for carpeta in ('src', 'tools'):
        for py in (RAIZ / carpeta).rglob('*.py'):
            arbol = ast.parse(py.read_text(encoding='utf-8'))
            for n in ast.walk(arbol):
                if not isinstance(n, ast.Call):
                    continue
                nombre = getattr(n.func, 'id', None) or getattr(n.func, 'attr', None)
                if nombre not in ('Cabecera', 'maximas', 'maximas_por_barra'):
                    continue
                kw = {k.arg: k.value for k in n.keywords}
                if _vacia(kw.get('correcciones')) or (nombre == 'Cabecera' and len(n.args) >= 3 and _vacia(n.args[2])):
                    malas.append(f'{py.relative_to(RAIZ)}:{n.lineno}')
    assert not malas, f'lecturas de medidor sin sus correcciones: {malas}'


def test_039_rf56_el_dataset_leido_con_otras_correcciones_queda_desactualizado():
    from convertersmartgrid.presentacion.web.libros_nuevos import VigilanciaLibros

    estado = {'dataset': {'estado': 'al_dia', 'huella_correcciones': ce.huella_de_correcciones()}}

    class Falso:
        def ahora(self):
            return 1.0

        def _modificar(self, _ws, f):
            return f(estado)

    assert VigilanciaLibros._correcciones_al_dia(Falso(), None, estado)['dataset']['estado'] == 'al_dia'
    ce.al_registro('correcciones_cabecera', LL)
    salida = VigilanciaLibros._correcciones_al_dia(Falso(), None, estado)
    assert salida['dataset']['estado'] == 'desactualizado'
    assert 'correcciones de medidor' in salida['dataset']['motivo']


def test_039_rf56_el_objetivo_de_la_calibracion_lleva_la_correccion_aplicada():
    from convertersmartgrid.dominio.ajuste_cabecera import Objetivo

    plan = {'kw': 929.6, 'kvar': 180.0, 'medidor': 'L-LL122', 'alimentador': 'LL202', 'fecha': '2026-01-09 20:30:00',
            'correccion': 'corrección del medidor L-LL122 (factor 0.1 y valor absoluto de P, Q y S)'}
    assert Objetivo(**plan).correccion.startswith('corrección del medidor L-LL122')
    fuente = (RAIZ / 'src/convertersmartgrid/presentacion/web/services.py').read_text(encoding='utf-8')
    assert "**({'correccion': c} if (c := next((str(a) for a in fila.get('avisos') or []" in fuente

def test_039_rf57_la_regla_del_prefijo_por_defecto_factor_1(monkeypatch):
    reglas = [{'prefijo': 'XA', 'factor': 0.1, 'absoluto': True}, {'prefijo': 'XA9', 'factor': 0.5, 'absoluto': False}]
    assert ce.correccion_por_regla('XA101', 'M-1', reglas)['factor'] == 0.1
    assert ce.correccion_por_regla('Central XA101', 'M-1', reglas)['absoluto'] is True
    assert ce.correccion_por_regla('XA905', 'M-2', reglas)['factor'] == 0.5, 'manda el prefijo más largo'
    assert ce.correccion_por_regla('NB101', 'M-3', reglas) is None, 'sin regla, factor 1'
    assert ce.correccion_por_regla('XA101', 'M-1', []) is None


def test_039_rf57_cabecera_aplica_la_regla_y_la_registrada_manda(tmp_path, monkeypatch):
    from convertersmartgrid.aplicacion import demanda_medida as dm

    libro = tmp_path / 'cabecera.xlsx'
    libro.write_bytes(b'')
    monkeypatch.setattr(ce, 'reglas_por_alimentador',
                        lambda: [{'prefijo': 'XA', 'factor': 0.1, 'absoluto': True}])
    cab = dm.Cabecera([libro], correcciones=())

    def registros():
        return [dm.Registro(fecha='2026-01-01 00:15:00', valores={'kw': -1000.0, 'kvar': -200.0, 'kva': None})]

    res = dm.MaximaCabecera(medidor='M-1', alimentador='XA101')
    regs = registros()
    cab._medir(regs, res, None, None)
    assert regs[0].valores['kw'] == 100.0 and any(a.startswith('corrección del medidor') for a in res.avisos)
    otro = dm.MaximaCabecera(medidor='M-2', alimentador='NB101')
    regs = registros()
    cab._medir(regs, otro, None, None)
    assert regs[0].valores['kw'] == -1000.0, 'otro alimentador: factor 1'
    cab.correcciones = [{'medidor': 'M-1', 'factor': 1.0, 'absoluto': False}]
    regs = registros()
    cab._medir(regs, dm.MaximaCabecera(medidor='M-1', alimentador='XA101'), None, None)
    assert regs[0].valores['kw'] == -1000.0, 'la registrada del medidor manda sobre la regla'


def test_039_rf57_ninguna_empresa_ni_alimentador_en_el_codigo():
    fuente = (RAIZ / 'src/convertersmartgrid/dominio/correcciones_empresa.py').read_text(encoding='utf-8')
    codigo = '\n'.join(l for l in fuente.splitlines() if not l.lstrip().startswith(('#', '"', "'")))
    assert "'LL'" not in codigo and '"LL"' not in codigo