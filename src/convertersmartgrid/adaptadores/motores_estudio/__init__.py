"""Estudios del motor abierto, en paralelo a DIgSILENT (spec 117).

Cada módulo resuelve un estudio sobre el grafo del gemelo (``nodos`` y ``ramas``, el mismo que leen el oráculo de la
escalera y los agentes) y devuelve ``dominio.motor_estudios.ResultadoEstudio``. Los motores son los que ya están en el
equipo: power-grid-model, OpenDSS, pandapower y el Z-bus con Newton del oráculo (083). Nada de aquí escribe en
DIgSILENT ni en la red de entrada: cada estudio trabaja sobre una copia.
"""
