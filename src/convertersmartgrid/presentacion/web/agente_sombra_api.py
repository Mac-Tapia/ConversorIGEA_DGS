"""114: rutas del agente de obras en sombra (MAPPO-GAT desde 114:RF-55), montadas en la API única."""
from __future__ import annotations

from fastapi import FastAPI, Path as Ruta, Query

from .api_contract import (
    AgenteSombraEstadoRespuesta,
    AgenteSombraPeticion,
    DecisionAgentePeticion,
    DecisionAgenteRespuesta,
    JobRespuesta,
)


def registrar_rutas_agente(app: FastAPI, *, ws_or_404, submit) -> None:
    """Pedir la propuesta en sombra, leerla con el marcador y confirmarla o deshacerla (114:RF-7, RF-9, RF-11).

    114:RF-45: con las rutas, la escalera de la web deja un episodio por alimentador para los agentes.
    """
    from . import agente_sombra, services

    if agente_sombra.guardar_episodios_de_obras not in services.AL_TERMINAR_ESCALERA:
        services.AL_TERMINAR_ESCALERA.append(agente_sombra.guardar_episodios_de_obras)
    if agente_sombra.guardar_demostraciones not in services.AL_TERMINAR_CALIBRACION:          # 114:RF-110
        services.AL_TERMINAR_CALIBRACION.append(agente_sombra.guardar_demostraciones)
    if agente_sombra.cartera_del_agente_en_el_pide not in services.PROPUESTA_DEL_AGENTE_EN_EL_PIDE:  # 114:RF-120
        services.PROPUESTA_DEL_AGENTE_EN_EL_PIDE.append(agente_sombra.cartera_del_agente_en_el_pide)
    if agente_sombra.obras_del_agente_para_la_escalera not in services.OBRAS_DEL_AGENTE_EN_LA_ESCALERA:  # 114:RF-138
        services.OBRAS_DEL_AGENTE_EN_LA_ESCALERA.append(agente_sombra.obras_del_agente_para_la_escalera)
    if agente_sombra.guardar_propuesta_descartada not in services.AL_DESCARTAR_PROPUESTA_DEL_AGENTE:  # 114:RF-140
        services.AL_DESCARTAR_PROPUESTA_DEL_AGENTE.append(agente_sombra.guardar_propuesta_descartada)
    ruta = '/api/workspaces/{wid}/agente/sombra'

    @app.post(ruta, status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def agente_sombra_pedir(wid: str, body: AgenteSombraPeticion) -> dict:
        """114:RF-7: un trabajo en CPU con el motor abierto, sin DIgSILENT: propone y no aplica."""
        ws = ws_or_404(wid)
        agente_sombra.red_del_proyecto(agente_sombra.exigir_vinculado(ws, body.project), body.caso, body.feeders)
        agente_sombra.exigir_politica_de_obras()         # 114:RF-57: sin política MAPPO-GAT, se dice antes de encolar
        return submit(ws, 'agente_sombra', f'Propuesta del agente (en sombra) · {body.project.strip()}',
                      lambda ctx: agente_sombra.proponer(ws, ctx, body.project, body.feeders, body.caso, body.banco_kvar))

    @app.get(ruta, response_model=AgenteSombraEstadoRespuesta, response_model_exclude_unset=True)
    def agente_sombra_leer(wid: str, project: str = Query(min_length=1, max_length=200)) -> dict:
        """114:RF-7: las propuestas del proyecto y quién acierta frente a la regla actual."""
        return agente_sombra.estado(ws_or_404(wid), project)

    @app.post(ruta + '/decisiones/{ident}', response_model=DecisionAgenteRespuesta)
    def agente_sombra_decidir(wid: str, body: DecisionAgentePeticion,
                              ident: str = Ruta(pattern=r'^[0-9a-f]{32}$')) -> dict:
        """114:RF-9, RF-11: el operador confirma o deshace; queda en el registro y no se aplica nada."""
        return agente_sombra.decidir(ws_or_404(wid), ident, body.accion)
