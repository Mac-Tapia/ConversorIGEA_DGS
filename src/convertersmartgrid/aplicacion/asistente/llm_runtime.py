"""Publicacion secuencial del alumno local; no concede aceptacion ni activa pesos (047)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from .llm_checkpoint import sha256, validar_base_checkpoint, verificar_checkpoint  # noqa: F401 - API pública
from ...dominio.runtime_paths import raiz_programa
from ...dominio.util import publicar_duradero

#: 072:RF-87: el puntero del modelo de redacción en uso, ``redaccion_en_uso.json`` en el almacén del asistente. Hasta el
#: 06-12 no existía: lo que aprobaba ``asistente_qlora.py evaluar`` y publicaba :func:`publicar` no lo usaba nadie.
PUNTERO_REDACCION = 'redaccion_en_uso'
#: El espacio de nombres de los alumnos publicados (047): ningún modelo ajeno se toma por el aprobado.
PATRON_ALUMNO = r'csg-alumno:[a-z0-9][a-z0-9._-]{2,100}'


def _leer(ruta: Path, que: str) -> dict:
    try:
        datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError(f'{que} no se lee: {exc}') from exc
    if not isinstance(datos, dict):
        raise ValueError(f'{que} no es un objeto JSON')
    return datos


def activar_redaccion(evaluacion: Path, runtime: Path, *, candidato: str | None = None) -> dict:
    """072:RF-87: pone en uso el modelo de redacción que aprobó ``asistente_qlora.py evaluar`` redactando con él en
    Ollama (su ``evaluacion_redaccion.json``) y que publicó :func:`publicar` (su ``runtime.json``).

    Solo con los dos del mismo modelo ``csg-alumno:*`` y la misma huella de Ollama: un aprobado con otra huella no es el
    publicado, y un modelo examinado solo por su adaptador no dice qué redactaría Ollama."""
    from . import almacen

    ev, rt = _leer(evaluacion, 'la evaluación'), _leer(runtime, 'la publicación')
    if ev.get('uso') != 'redaccion_pide' or ev.get('aprobado') is not True or ev.get('status') != 'APROBADO':
        raise ValueError('la evaluación no aprobó un modelo de redacción del PIDE')  # 072:RF-53 a RF-57
    examinado = ev.get('ollama') if isinstance(ev.get('ollama'), dict) else {}
    modelo = str(examinado.get('modelo') or '')
    if ev.get('redactado_por') != 'ollama' or not modelo:
        raise ValueError('la evaluación aprobada no redactó con el modelo publicado en Ollama (evaluar --modelo-ollama)')
    if not re.fullmatch(PATRON_ALUMNO, modelo):
        raise ValueError(f'{modelo} no es un alumno publicado (csg-alumno:*)')
    if rt.get('publicado') is not True or rt.get('modelo') != modelo:
        raise ValueError(f'la publicación no es la de {modelo}')
    if not examinado.get('digest') or examinado.get('digest') != rt.get('modelo_digest'):
        raise ValueError(f'la huella de {modelo} examinada ({examinado.get("digest")}) no es la publicada '
                         f'({rt.get("modelo_digest")})')
    puntero = {'modelo': modelo, 'digest': examinado['digest'], 'uso': 'redaccion_pide',
               'dataset_hash': ev.get('dataset_hash'), 'sha256_gguf': rt.get('sha256_gguf'),
               'evaluacion': {'ruta': str(Path(evaluacion).resolve()), 'sha256': sha256(Path(evaluacion))},
               'runtime': {'ruta': str(Path(runtime).resolve()), 'sha256': sha256(Path(runtime))},
               'activado': almacen.ahora(), 'candidato': candidato}
    # 113:RF-159: el mismo puntero que pone la puerta automática, con el anterior para volver atrás.
    from .lenguaje_en_uso import PUNTEROS, poner_en_uso
    assert PUNTEROS['asistente_redaccion'] == PUNTERO_REDACCION
    return poner_en_uso('asistente_redaccion', puntero)


def redactor(*, tiempo_max_s: float = 180.0, abrir=None):
    """072:RF-87, RF-88: el cliente de Ollama que redacta y con qué modelo: el alumno del puntero si sigue en Ollama con
    su huella; si no, el del asistente (``ollama.json``), con el aviso que lo dice. Devuelve ``(cliente, uso)``."""
    from . import almacen
    from .ollama import ClienteOllama, cliente_configurado

    extra = {'abrir': abrir} if abrir is not None else {}
    puntero = almacen.leer_json(PUNTERO_REDACCION)
    motivo = None
    if isinstance(puntero, dict) and puntero.get('modelo'):
        cliente = ClienteOllama(modelo=str(puntero['modelo']), tiempo_max_s=tiempo_max_s, pensar=False, **extra)
        tags = cliente._pedir('/api/tags')
        instalado = next((m for m in (tags or {}).get('models') or [] if m.get('name') == puntero['modelo']), None)
        if instalado is not None and instalado.get('digest') == puntero.get('digest'):
            return cliente, {'modelo': cliente.modelo, 'origen': 'aprobado', 'digest': puntero['digest'], 'aviso': None}
        motivo = ('Ollama no responde' if tags is None else 'no está instalado en Ollama' if instalado is None
                  else f"su huella en Ollama ({instalado.get('digest')}) no es la aprobada ({puntero.get('digest')})")
    cliente = ClienteOllama(modelo=cliente_configurado(tiempo_max_s).modelo, tiempo_max_s=tiempo_max_s, pensar=False,
                            **extra)
    aviso = (f"el modelo de redacción aprobado {puntero['modelo']} no se usa: {motivo}; " if motivo
             else 'no hay modelo de redacción csg-alumno aprobado y publicado; ')
    return cliente, {'modelo': cliente.modelo, 'origen': 'configurado',
                     'aviso': aviso + f'redacta {cliente.modelo}, el del asistente (ollama.json)'}


def redactar(instruccion: str, *, sistema: str | None = None, semilla: int = 0, tiempo_max_s: float = 180.0,
             abrir=None) -> tuple[str | None, dict]:
    """072:RF-87, RF-88: un texto con el redactor de :func:`redactor`, con el prompt sellado de la redacción y su
    decodificación (072:RF-58, RF-59), y el uso que dice con qué modelo se redactó."""
    from .corpus_redaccion import DECODIFICACION, SISTEMA_REDACCION

    cliente, uso = redactor(tiempo_max_s=tiempo_max_s, abrir=abrir)
    texto = cliente.redactar(sistema or SISTEMA_REDACCION, instruccion, semilla=semilla,
                             temperatura=DECODIFICACION['temperature'], top_p=DECODIFICACION['top_p'],
                             repeat_penalty=DECODIFICACION['repeat_penalty'],
                             repeat_last_n=DECODIFICACION['repeat_last_n'])
    return texto, uso


def sha256_en_commit(repo: Path, ruta: str) -> str:
    """La huella del fichero en el commit, no en disco: con ``core.autocrlf`` Windows cambia sus saltos de línea y la
    licencia fijada no coincidía aunque el clon estuviera limpio (publicación del alumno, 2026-11-03)."""
    contenido = subprocess.run(['git', '-C', str(repo), 'show', f'HEAD:{ruta}'], capture_output=True, check=True).stdout
    return hashlib.sha256(contenido).hexdigest()


def texto_modelfile(parametros: dict | None = None) -> str:
    """El Modelfile del alumno: el GGUF, su contexto y los parámetros de decodificación que se pidan (072:RF-59)."""
    lineas = ['FROM ./alumno.Q4_K_M.gguf', 'PARAMETER num_ctx 4096']
    for clave, valor in (parametros or {}).items():
        if not re.fullmatch(r'[a-z_]+', str(clave)) or isinstance(valor, bool) or not isinstance(valor, (int, float)):
            raise ValueError(f'parámetro del Modelfile no admitido: {clave}')
        lineas.append(f'PARAMETER {clave} {valor}')
    return '\n'.join(lineas) + '\n'


def publicar(checkpoint: Path,destino: Path,modelo: str,*,log=print,parametros: dict | None = None) -> dict:
    """Cada proceso termina y se verifica antes de iniciar el siguiente.

    ``parametros`` van al Modelfile (072:RF-59: el modelo de redacción se publica con su penalización de repeticiones).
    """
    modelfile=texto_modelfile(parametros)
    from .ollama import ClienteOllama
    checkpoint=checkpoint.resolve(); destino=destino.resolve()
    estado=verificar_checkpoint(checkpoint)
    from .llm_destilacion import ficha_base
    validar_base_checkpoint(estado,ficha_base())
    if destino.exists():
        raise ValueError('destino existente conservado')
    if not re.fullmatch(PATRON_ALUMNO,modelo):
        raise ValueError('tag nuevo debe usar el espacio csg-alumno:')
    cliente=ClienteOllama()
    tags=cliente._pedir('/api/tags')
    if tags is None or not isinstance(tags.get('models'),list):
        raise RuntimeError('no se puede consultar el inventario Ollama')
    if any(m.get('name')==modelo for m in tags['models']):
        raise ValueError('tag existente conservado')
    raiz=raiz_programa()
    lock=json.loads((raiz/'docs/candados/LLAMA_CPP_RUNTIME_LOCK.json').read_text(encoding='utf-8'))
    quant=raiz/lock['exe_relativo']
    if not quant.is_file() or sha256(quant)!=lock['sha256_quantize_exe']:
        raise ValueError('cuantizador no coincide con el binario fijado')
    upstream=json.loads((raiz/'docs/candados/UPSTREAM_ALUMNO_LLM_LOCK.json').read_text(encoding='utf-8'))['repositorios'][0]
    repo=raiz/'external/upstream/llama_cpp'
    revision=subprocess.run(['git','-C',str(repo),'rev-parse','HEAD'],capture_output=True,text=True,check=True).stdout.strip()
    cambios=subprocess.run(['git','-C',str(repo),'status','--porcelain'],capture_output=True,text=True,check=True).stdout.strip()
    if revision!=upstream['commit'] or cambios or sha256_en_commit(repo,upstream['license_path'])!=upstream['license_sha256']:
        raise ValueError('conversor o licencia difiere de la revision fijada')
    destino.mkdir(parents=True)
    etapas=[]
    def ejecutar(nombre,args):
        log('publicacion: '+nombre,flush=True)
        with (destino/(nombre+'.log')).open('w',encoding='utf-8') as salida:
            r=subprocess.run(args,cwd=raiz,stdout=salida,stderr=subprocess.STDOUT)
        etapas.append({'etapa':nombre,'exit_code':r.returncode,'argv':[str(a) for a in args]})
        publicar_duradero(destino/'etapas.json', json.dumps(etapas,indent=2))   # 001:RF-5
        if r.returncode:
            raise RuntimeError(f'{nombre} fallo con codigo {r.returncode}; ver log local')
    try:
        ejecutar('exportar',[sys.executable,'-X','utf8',str(raiz/'tools/llm_destilar.py'),'exportar',
            '--adaptador',str(checkpoint/'adaptador'),'--destino',str(destino/'fp16')])
        export=json.loads((destino/'fp16/exportacion.json').read_text(encoding='utf-8'))
        # El conversor no abre los pesos hasta que el exportador ha terminado.
        ejecutar('convertir',[sys.executable,'-X','utf8',str(repo/'convert_hf_to_gguf.py'),
            str(destino/'fp16'),'--outfile',str(destino/'alumno.f16.gguf'),'--outtype','f16'])
        temporal=destino/'alumno.Q4_K_M.gguf.incomplete'
        ejecutar('cuantizar',[str(quant),str(destino/'alumno.f16.gguf'),str(temporal),'Q4_K_M','4'])
        if temporal.stat().st_size<1024**3:
            raise ValueError('GGUF cuantizado incompleto')
        huella=sha256(temporal)
        gguf=destino/'alumno.Q4_K_M.gguf';temporal.replace(gguf)
        mf=destino/'Modelfile'
        mf.write_text(modelfile,encoding='utf-8')
        tags_finales=cliente._pedir('/api/tags')
        if tags_finales is None or any(m.get('name')==modelo for m in tags_finales.get('models',[])):
            raise ValueError('tag existente o inventario no disponible antes de importar')
        ejecutar('importar',['ollama','create',modelo,'--file',str(mf)])
        instalado=next((m for m in (cliente._pedir('/api/tags') or {}).get('models',[]) if m.get('name')==modelo),None)
        if not instalado or sha256(gguf)!=huella:
            raise ValueError('falta readback del modelo o el GGUF cambio')
        resultado={'publicado':True,'activado':False,'modelo':modelo,'modelo_digest':instalado['digest'],
            'sha256_gguf':huella,'checkpoint':str(checkpoint),'checkpoint_estado_sha256':sha256(checkpoint/'estado.json'),
            'configuracion':estado['configuracion'],'exportacion':export,'etapas':etapas,'modelfile':modelfile}
        publicar_duradero(destino/'runtime.json', json.dumps(resultado,indent=2))
        return resultado
    except Exception as exc:
        publicar_duradero(destino/'error.json', json.dumps({'publicado':False,'activado':False,'error':str(exc),
            'modelo':modelo,'etapas':etapas},indent=2))
        raise
