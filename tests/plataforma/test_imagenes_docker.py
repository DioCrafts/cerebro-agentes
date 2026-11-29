"""The example images of ``docs/despliegue/`` are not built by the test suite, so nothing noticed when a ``COPY``
kept naming a package that had been deleted. These tests read the Dockerfiles and check, against the working tree
and ``.dockerignore``, that every origin copied from the build context is really there."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shlex

import pytest

RAIZ = Path(__file__).resolve().parents[2]
DOCKERFILES = ("docs/despliegue/Dockerfile", "docs/despliegue/Dockerfile.web")


def origenes_copiados(texto: str) -> list[str]:
    """The origins of every ``COPY``/``ADD`` that reads from the build context (not from another stage or a URL)."""
    instrucciones: list[str] = []
    pendiente = ""
    for linea in texto.splitlines():
        if linea.lstrip().startswith("#"):
            continue
        pendiente += linea.rstrip()
        if pendiente.endswith("\\"):
            pendiente = pendiente[:-1] + " "
            continue
        instrucciones.append(pendiente.strip())
        pendiente = ""

    origenes: list[str] = []
    for instruccion in instrucciones:
        orden, _, resto = instruccion.partition(" ")
        if orden.upper() not in {"COPY", "ADD"}:
            continue
        resto = resto.strip()
        opciones: list[str] = []
        while resto.startswith("--"):
            opcion, _, resto = resto.partition(" ")
            opciones.append(opcion)
            resto = resto.strip()
        if any(opcion.startswith("--from=") for opcion in opciones):
            continue
        partes = json.loads(resto) if resto.startswith("[") else shlex.split(resto)
        assert len(partes) >= 2, f"instrucción sin destino: {instruccion}"
        origenes.extend(parte for parte in partes[:-1] if not re.match(r"^[a-z]+://", parte))
    return origenes


def _a_regex(patron: str) -> re.Pattern[str]:
    salida = ""
    i = 0
    while i < len(patron):
        if patron.startswith("**/", i):
            salida += "(?:.*/)?"
            i += 3
        elif patron.startswith("**", i):
            salida += ".*"
            i += 2
        elif patron[i] == "*":
            salida += "[^/]*"
            i += 1
        elif patron[i] == "?":
            salida += "[^/]"
            i += 1
        else:
            salida += re.escape(patron[i])
            i += 1
    return re.compile(salida)


def excluido_del_contexto(ruta: str, dockerignore: str) -> bool:
    """Whether ``.dockerignore`` leaves ``ruta`` out of the context: the last pattern that matches the path or one
    of its parent directories decides, and a pattern that starts with ``!`` lets it back in."""
    partes = ruta.strip("/").split("/")
    candidatas = ["/".join(partes[: n + 1]) for n in range(len(partes))]
    excluido = False
    for linea in dockerignore.splitlines():
        patron = linea.strip()
        if not patron or patron.startswith("#"):
            continue
        vuelve = patron.startswith("!")
        regex = _a_regex(patron.lstrip("!").strip("/"))
        if any(regex.fullmatch(candidata) for candidata in candidatas):
            excluido = not vuelve
    return excluido


@pytest.mark.parametrize("dockerfile", DOCKERFILES)
def test_cada_copy_tiene_origen_en_el_contexto(dockerfile: str) -> None:
    origenes = origenes_copiados((RAIZ / dockerfile).read_text(encoding="utf-8"))
    assert origenes, f"{dockerfile} no copia nada del contexto: el lector de COPY ha dejado de entenderlo"
    dockerignore = (RAIZ / ".dockerignore").read_text(encoding="utf-8")

    faltan = []
    for origen in origenes:
        encontrados = sorted(RAIZ.glob(origen.strip("/"))) if re.search(r"[*?\[]", origen) else [RAIZ / origen]
        encontrados = [ruta for ruta in encontrados if ruta.exists()]
        if not encontrados:
            faltan.append(f"{origen}: no existe")
        elif all(excluido_del_contexto(str(ruta.relative_to(RAIZ)), dockerignore) for ruta in encontrados):
            faltan.append(f"{origen}: .dockerignore lo deja fuera del contexto")
    assert not faltan, f"{dockerfile} copia orígenes que la construcción no va a encontrar: {faltan}"


def test_el_lector_de_copy_entiende_las_formas_de_la_instruccion() -> None:
    texto = """
    FROM python:3.14-slim AS base
    # COPY comentado ./no-cuenta
    COPY pyproject.toml uv.lock ./
    COPY --chown=app:app asistente \\
        ./asistente
    COPY ["con espacio", "/destino/"]
    COPY --from=base /app/dist /srv/web
    ADD https://example.com/fichero.tar /tmp/
    """
    assert origenes_copiados(texto) == ["pyproject.toml", "uv.lock", "asistente", "con espacio"]


def test_un_origen_ignorado_se_distingue_del_que_entra_en_el_contexto() -> None:
    dockerignore = "data\n*.md\n!README.md\n**/node_modules\n"
    assert excluido_del_contexto("data/decision_state.sqlite3", dockerignore)
    assert excluido_del_contexto("TODO.md", dockerignore)
    assert excluido_del_contexto("frontend/node_modules/react", dockerignore)
    assert not excluido_del_contexto("README.md", dockerignore)
    assert not excluido_del_contexto("docs/despliegue.md", dockerignore)  # ``*.md`` solo alcanza a la raíz
    assert not excluido_del_contexto("asistente", dockerignore)
