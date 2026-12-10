"""089:RF-138 — el pronóstico compite en Colab todos sus candidatos, y los candidatos cuentan en la huella del paquete."""
import pytest

from convertersmartgrid.adaptadores import pronostico_demanda as pd_
from convertersmartgrid.aplicacion import entrenamiento_remoto as er


def _modelos(orden: str) -> set[str]:
    partes = orden.split('--modelos ')
    return set(partes[-1].split()[0].split(',')) if len(partes) > 1 else set()


def test_089_rf138_compiten_todos_los_candidatos():
    """Las once: las univariantes y LightGBM en todas las clases, las multivariantes solo en la cabecera (el 09-12 eran
    cinco)."""
    familia = er.FAMILIAS['pronostico_demanda']
    base = _modelos(familia['entrenar'])
    assert base == set(pd_.CANDIDATOS) - set(pd_.ModeloRed.MULTIVARIANTES)
    cabecera = _modelos(familia['variantes']['cabecera_kW'])
    assert cabecera == set(pd_.CANDIDATOS)
    assert _modelos(familia['variantes']['cliente_kW']) == set()      # sin --modelos propio: hereda la base
    assert set(familia['candidatos'].split(',')) == set(pd_.CANDIDATOS)


def _dataset(carpeta):
    carpeta.mkdir()
    (carpeta / 'dataset.json').write_text('{"huella": "abc"}', encoding='utf-8')


def test_089_rf138_los_candidatos_cambian_la_huella_y_el_mismo_paquete_no_sale_otra_vez(tmp_path, monkeypatch):
    """Con el mismo dataset: otros candidatos dan otra huella; los mismos, la misma, y no sale (113:RF-155)."""
    datos = tmp_path / 'datos'
    _dataset(datos)
    destino = tmp_path / 'drive' / 'paquetes'
    m = er.preparar_paquete(datos, familia='pronostico_demanda', revision='a' * 40, destino=destino,
                            repositorio='usuario/repo')
    assert m['candidatos'] == er.FAMILIAS['pronostico_demanda']['candidatos'].split(',')
    anterior = {'huella': m['huella'], 'revision': 'a' * 40, 'ejemplos': 0}
    with pytest.raises(er.DatasetRepetido):
        er.preparar_paquete(datos, familia='pronostico_demanda', revision='b' * 40, destino=destino,
                            repositorio='usuario/repo', anterior=anterior)
    monkeypatch.setitem(er.FAMILIAS['pronostico_demanda'], 'candidatos', 'nhits,lightgbm')
    otro = er.preparar_paquete(datos, familia='pronostico_demanda', revision='b' * 40, destino=destino,
                               repositorio='usuario/repo', anterior=anterior)
    assert otro['huella'] != m['huella']
