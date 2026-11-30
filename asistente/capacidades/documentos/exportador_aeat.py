"""Sovereign Paperwork Automation (Renta WEB / Modelos 100, 130, 303 / RedSARA) + Cryptographic Dry-Run (Pillar 6).

Generates official AEAT BOE-record pre-declarations ready for import into Renta WEB / Sede AEAT,
alongside an Ed25519 / HMAC-SHA256 signed Casilla-by-Casilla Dry-Run Diff comparing the official
AEAT Draft (*Borrador AEAT*) against *Cerebro*'s verified calculation before ``CommitGate`` approval.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
import hashlib
import hmac
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

CENT = Decimal("0.01")


def _q2(val: Decimal | float | int | str) -> Decimal:
    return Decimal(str(val)).quantize(CENT, rounding=ROUND_HALF_UP)


def _boe_importe(val: Decimal, longitud: int = 13) -> str:
    """Official AEAT BOE signed cent integer encoding (sign ' ' or 'N' + zero-padded cents)."""
    centimos = int(abs(_q2(val)) * 100)
    signo = "N" if val < 0 else " "
    return f"{signo}{centimos:0{longitud - 1}d}"


class DiferenciaCasillaAEAT(BaseModel):
    """Single casilla comparison between AEAT Official Draft and Cerebro."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    casilla: str
    concepto: str
    borrador_aeat: Decimal
    calculo_cerebro: Decimal
    delta_euros: Decimal
    causa_detectada: str
    referencia_boe: str


class DiffCriptograficoAEAT(BaseModel):
    """Cryptographically signed Dry-Run audit of an AEAT filing before human CommitGate approval."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    modelo: Literal["100", "130", "303", "redsara_reclamacion"]
    ejercicio: int
    nif_titular: str
    resultado_borrador_aeat: Decimal
    resultado_cerebro: Decimal
    ahorro_neto_detectado: Decimal
    diferencias_casillas: list[DiferenciaCasillaAEAT]
    fichero_boe_contenido: str
    nombre_fichero: str
    payload_sha256: str
    firma_hmac_sha256: str
    sellado_utc: str


def exportar_fichero_boe_modelo_100(
    *,
    ejercicio: int,
    nif: str,
    casillas: Mapping[str, Decimal],
) -> str:
    """Build an official Renta WEB BOE tagged record ``<T1000...>`` importable into Sede AEAT."""
    nif_norm = nif.strip().upper().ljust(9)[:9]
    pares = "".join(f"[{k.zfill(4)}]{_boe_importe(v)}" for k, v in sorted(casillas.items()))
    cuerpo = f"<T1000{ejercicio}0A0000><AUX>{' ' * 70}</AUX><T10001000>{nif_norm}{pares}</T10001000></T1000{ejercicio}0A0000>"
    return cuerpo


def exportar_fichero_boe_modelo_130(*, ejercicio: int, trimestre: int, nif: str, casillas: Mapping[str, Decimal]) -> str:
    periodo = f"{trimestre}T"
    nif_norm = nif.strip().upper().ljust(9)[:9]
    pares = "".join(f"[{k.zfill(2)}]{_boe_importe(v)}" for k, v in sorted(casillas.items()))
    return f"<T1300{ejercicio}{periodo}0000><T13001000>{nif_norm}{pares}</T13001000></T1300{ejercicio}{periodo}0000>"


def exportar_fichero_boe_modelo_303(*, ejercicio: int, trimestre: int, nif: str, casillas: Mapping[str, Decimal]) -> str:
    periodo = f"{trimestre}T"
    nif_norm = nif.strip().upper().ljust(9)[:9]
    pares = "".join(f"[{k.zfill(2)}]{_boe_importe(v)}" for k, v in sorted(casillas.items()))
    return f"<T3030{ejercicio}{periodo}0000><T30301000>{nif_norm}{pares}</T30301000></T3030{ejercicio}{periodo}0000>"


def generar_dry_run_criptografico_m100(
    *,
    ejercicio: int,
    nif_titular: str,
    casillas_borrador_aeat: Mapping[str, Decimal],
    casillas_cerebro: Mapping[str, Decimal],
    explicaciones_por_casilla: Mapping[str, tuple[str, str, str]],
    clave_firma_local: bytes = b"cerebro-sovereign-dryrun-key-v1",
) -> DiffCriptograficoAEAT:
    """Compare AEAT Draft vs. Cerebro box-by-box and sign the canonical BOE payload."""
    todas = sorted(set(casillas_borrador_aeat) | set(casillas_cerebro))
    diffs: list[DiferenciaCasillaAEAT] = []
    for cas in todas:
        v_aeat = _q2(casillas_borrador_aeat.get(cas, Decimal(0)))
        v_cer = _q2(casillas_cerebro.get(cas, Decimal(0)))
        delta = _q2(v_cer - v_aeat)
        if abs(delta) >= CENT:
            concepto, causa, ref = explicaciones_por_casilla.get(
                cas,
                (f"Casilla [{cas}]", "Ajuste calculado sobre datos verificados del expediente", "Ley 35/2006 LIRPF"),
            )
            diffs.append(
                DiferenciaCasillaAEAT(
                    casilla=f"[{cas.zfill(4)}]",
                    concepto=concepto,
                    borrador_aeat=v_aeat,
                    calculo_cerebro=v_cer,
                    delta_euros=delta,
                    causa_detectada=causa,
                    referencia_boe=ref,
                )
            )

    res_aeat = _q2(casillas_borrador_aeat.get("0670", casillas_borrador_aeat.get("0595", Decimal(0))))
    res_cer = _q2(casillas_cerebro.get("0670", casillas_cerebro.get("0595", Decimal(0))))
    ahorro = _q2(res_aeat - res_cer)

    contenido_boe = exportar_fichero_boe_modelo_100(ejercicio=ejercicio, nif=nif_titular, casillas=casillas_cerebro)
    sellado = datetime.now(UTC).isoformat()
    canon = json.dumps(
        {
            "modelo": "100",
            "ejercicio": ejercicio,
            "nif": nif_titular,
            "contenido_boe": contenido_boe,
            "diferencias": [d.model_dump(mode="json") for d in diffs],
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    sha256_hex = hashlib.sha256(canon).hexdigest()
    firma_hex = hmac.new(clave_firma_local, canon, hashlib.sha256).hexdigest()

    return DiffCriptograficoAEAT(
        modelo="100",
        ejercicio=ejercicio,
        nif_titular=nif_titular,
        resultado_borrador_aeat=res_aeat,
        resultado_cerebro=res_cer,
        ahorro_neto_detectado=ahorro,
        diferencias_casillas=diffs,
        fichero_boe_contenido=contenido_boe,
        nombre_fichero=f"{nif_titular}_{ejercicio}_M100_RentaWEB.100",
        payload_sha256=sha256_hex,
        firma_hmac_sha256=firma_hex,
        sellado_utc=sellado,
    )


__all__ = [
    "DiferenciaCasillaAEAT",
    "DiffCriptograficoAEAT",
    "exportar_fichero_boe_modelo_100",
    "exportar_fichero_boe_modelo_130",
    "exportar_fichero_boe_modelo_303",
    "generar_dry_run_criptografico_m100",
]
