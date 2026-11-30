"""Open-web multimodal snapshot & transactional `CommitGate` for the browser capability.

Upgrades the browser agent from «GET-only on pre-registered government portals» to safe
open-web exploration (real estate portals, energy tariff comparators, travel/appointment
portals) while keeping hard deterministic guarantees:
1. **SSRF & Local-Network Shield (`es_url_publica_segura`)**: Rejects `file://`, `javascript:`,
   loopback (`127.0.0.0/8`, `::1`, `localhost`), RFC1918 private networks, link-local
   cloud metadata (`169.254.169.254`), and `.local` / `.internal` hosts.
2. **Semantic Transactional `CommitGate` (`clasificar_accion_transaccional`)**: Distinguishes
   harmless interactive SPA `POST`/filter/search/pagination controls («Buscar», «Filtrar»,
   «Ver resultados», «Calcular cuota», «Siguiente página») from irreversible transactional
   commits («Pagar», «Contratar», «Firmar», «Presentar declaración», «Comprar», «Reservar»,
   «Transferir», «Eliminar cuenta», «Autorizar cargo»), forcing `detener` + owner confirmation
   on any commit control.
3. **Multimodal Set-of-Marks Snapshot (`MarcaVisual`, `InstantaneaMultimodal`)**: Fuses the
   ARIA accessibility tree with numbered visual bounding boxes (`[som=m1]`) for canvas/map
   or poorly-labelled portal widgets.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import ipaddress
import re
from typing import Any, Literal
from urllib.parse import urlparse

from asistente.capacidades.navegador.guion import normalizar_texto

ClaseTransaccional = Literal["exploracion_segura", "busqueda_interactiva", "commit_irreversible"]

_HOSTS_INTERNOS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
        "ip6-localhost",
    }
)

_VERBOS_BUSQUEDA_SEGURA = re.compile(
    r"\b(?:buscar|filtrar|aplicar\s+filtros|ordenar|ver\s+\d*\s*inmuebles|ver\s+resultados|"
    r"ver\s+ofertas|calcular|simular|siguiente|anterior|mostrar\s+mas|cargar\s+mas|aceptar\s+cookies|"
    r"rechazar\s+cookies|configurar\s+cookies|cerrar)\b"
)

_VERBOS_COMMIT_IRREVERSIBLE = re.compile(
    r"\b(?:pagar|comprar|contratar|firmar|presentar|confirmar\s+pedido|confirmar\s+pago|"
    r"confirmar\s+contratacion|confirmar\s+reserva|reservar\s+ahora|transferir|autorizar|"
    r"domiciliar|suscribir(?:se|me)?|eliminar\s+cuenta|borrar\s+definitivamente|"
    r"enviar\s+solicitud|formalizar)\b"
)


@dataclass(frozen=True)
class MarcaVisual:
    """One Set-of-Marks bounding box over the rendered viewport."""

    marca_id: str  # "m1", "m2"...
    ref_aria: str
    rol: str
    etiqueta: str
    x: float
    y: float
    ancho: float
    alto: float


@dataclass(frozen=True)
class InstantaneaMultimodal:
    """Combined ARIA accessibility snapshot + Set-of-Marks visual annotations."""

    texto_aria: str
    marcas: tuple[MarcaVisual, ...] = ()
    captura_png: bytes | None = None

    def bloque_marcas(self) -> str:
        if not self.marcas:
            return ""
        lineas = ["MARCAS VISUALES (Set-of-Marks):"]
        for m in self.marcas[:80]:
            lineas.append(
                f"- [{m.marca_id}] ref={m.ref_aria} ({m.rol}): {m.etiqueta[:80]} "
                f"@({int(m.x)},{int(m.y)} {int(m.ancho)}x{int(m.alto)})"
            )
        return "\n".join(lineas)


@dataclass(frozen=True)
class VeredictoCommitGate:
    """Deterministic decision of `CommitGate` before clicking or submitting an element."""

    permitido: bool
    clase: ClaseTransaccional
    requiere_detener: bool = False
    motivo: str = ""
    dry_run_sha256: str | None = None
    firma_verificada: bool = False


def es_url_publica_segura(url: str) -> tuple[bool, str]:
    """Verify `url` is an HTTPS (or explicit public HTTP) public internet target free of SSRF risks."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False, "URL mal formada"

    if parsed.scheme not in {"https", "http"}:
        return False, f"esquema no permitido ({parsed.scheme or 'vacío'})"
    if parsed.username or parsed.password:
        return False, "no se admiten credenciales embebidas en la URL"

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return False, "URL sin host"
    if host in _HOSTS_INTERNOS or host.endswith((".localhost", ".local", ".internal", ".home.arpa")):
        return False, f"host interno bloqueado ({host})"

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # Domain name (not an IP literal)
        if "." not in host:
            return False, f"nombre de red local no cualificado ({host})"
        return True, ""

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False, f"dirección IP privada o reservada bloqueada ({ip})"
    return True, ""


def clasificar_accion_transaccional(
    info_elemento: Mapping[str, Any],
    *,
    url_destino: str = "",
) -> VeredictoCommitGate:
    """Classify a live DOM control into safe exploration, interactive search, or irreversible commit."""
    if url_destino:
        segura, motivo = es_url_publica_segura(url_destino)
        if not segura:
            return VeredictoCommitGate(
                permitido=False,
                clase="commit_irreversible",
                requiere_detener=False,
                motivo=f"destino bloqueado por seguridad de red: {motivo}",
            )

    partes = [
        str(info_elemento.get("texto") or ""),
        str(info_elemento.get("etiqueta") or ""),
        str(info_elemento.get("aria_label") or ""),
        str(info_elemento.get("nombre") or ""),
        str(info_elemento.get("id") or ""),
    ]
    normal = normalizar_texto(" ".join(partes))

    # 1. Irreversible legal/financial/contractual commits ALWAYS stop at CommitGate
    if _VERBOS_COMMIT_IRREVERSIBLE.search(normal):
        return VeredictoCommitGate(
            permitido=False,
            clase="commit_irreversible",
            requiere_detener=True,
            motivo=(
                f"CommitGate detuvo la acción transaccional «{partes[0][:60] or normal[:60]}»: "
                "requiere usar «detener» y confirmación explícita del usuario."
            ),
        )

    es_submit = info_elemento.get("tipo_efectivo") in {"submit", "image"} and bool(info_elemento.get("en_formulario"))
    metodo = str(info_elemento.get("metodo_formulario") or "get").lower()

    # 2. Explicit search / filter / simulator controls are allowed in open-web mode even if SPA uses POST
    if _VERBOS_BUSQUEDA_SEGURA.search(normal):
        return VeredictoCommitGate(
            permitido=True,
            clase="busqueda_interactiva",
            requiere_detener=False,
            motivo="control de búsqueda, filtro o simulación sin compromiso transaccional",
        )

    # 3. Unknown non-GET form submission without an explicit safe-search label stays blocked
    if es_submit and metodo != "get":
        return VeredictoCommitGate(
            permitido=False,
            clase="commit_irreversible",
            requiere_detener=True,
            motivo="envío de formulario POST ambiguo sin etiqueta de búsqueda: detenido por CommitGate",
        )

    return VeredictoCommitGate(permitido=True, clase="exploracion_segura")


def construir_instantanea_multimodal(
    texto_aria: str,
    cajas_dom: Sequence[Mapping[str, Any]] = (),
    *,
    captura_png: bytes | None = None,
) -> InstantaneaMultimodal:
    """Build a multimodal snapshot pairing ARIA refs with Set-of-Marks visual bounding boxes."""
    marcas: list[MarcaVisual] = []
    for idx, caja in enumerate(cajas_dom, start=1):
        ancho = float(caja.get("width") or caja.get("ancho") or 0.0)
        alto = float(caja.get("height") or caja.get("alto") or 0.0)
        if ancho <= 1.0 or alto <= 1.0:
            continue
        marcas.append(
            MarcaVisual(
                marca_id=f"m{idx}",
                ref_aria=str(caja.get("ref") or f"e{idx}"),
                rol=str(caja.get("role") or caja.get("tag") or "elemento"),
                etiqueta=" ".join(str(caja.get("label") or caja.get("texto") or "").split())[:120],
                x=float(caja.get("x") or 0.0),
                y=float(caja.get("y") or 0.0),
                ancho=ancho,
                alto=alto,
            )
        )
    return InstantaneaMultimodal(texto_aria=texto_aria, marcas=tuple(marcas), captura_png=captura_png)


def verificar_commit_con_dry_run(
    veredicto: VeredictoCommitGate,
    *,
    payload_sha256: str,
    firma_valida: bool,
    aprobado_por_humano: bool,
) -> VeredictoCommitGate:
    """Unlock an irreversible AEAT/RedSARA commit ONLY when both cryptographic Dry-Run signature and human approval pass."""
    if not firma_valida or not payload_sha256:
        return VeredictoCommitGate(
            permitido=False,
            clase="commit_irreversible",
            requiere_detener=True,
            motivo="CommitGate bloqueado: firma criptográfica del Dry-Run ausente o inválida.",
            dry_run_sha256=payload_sha256 or None,
            firma_verificada=False,
        )
    if not aprobado_por_humano:
        return VeredictoCommitGate(
            permitido=False,
            clase="commit_irreversible",
            requiere_detener=True,
            motivo="Dry-Run verificado criptográficamente; esperando confirmación explícita del titular.",
            dry_run_sha256=payload_sha256,
            firma_verificada=True,
        )
    return VeredictoCommitGate(
        permitido=True,
        clase="commit_irreversible",
        requiere_detener=False,
        motivo="Autorizado con Dry-Run criptográfico verificado y firma explícita del titular.",
        dry_run_sha256=payload_sha256,
        firma_verificada=True,
    )


__all__ = [
    "ClaseTransaccional",
    "InstantaneaMultimodal",
    "MarcaVisual",
    "VeredictoCommitGate",
    "clasificar_accion_transaccional",
    "construir_instantanea_multimodal",
    "es_url_publica_segura",
    "verificar_commit_con_dry_run",
]
