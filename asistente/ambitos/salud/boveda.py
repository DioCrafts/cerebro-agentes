"""Segregated Clinical Vault (`salud.boveda`) — GDPR Art. 9 special-category storage.

Stores longitudinal blood biomarker measurements, clinical notes, and explicit special-category
consent in an isolated SQLite vault (`BovedaSalud`) separate from general conversational memory
and non-health household domains:
* Refuses writes unless explicit special-category health consent is active for `case_id`.
* Normalizes every lab value via `normalizar_medicion_ucum` while preserving raw lab values,
  laboratory name, and laboratory-specific reference intervals.
* Supports instant atomic right-to-erasure (`borrar_datos_de_caso`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
import sqlite3
import threading
from uuid import uuid4

from asistente.ambitos.salud.ucum import normalizar_medicion_ucum


class ConsentimientoSaludRequeridoError(PermissionError):
    """Raised when attempting to store special-category clinical data without explicit consent."""


@dataclass(frozen=True)
class MedicionClinica:
    id: str
    case_id: str
    biomarcador: str
    codigo_loinc: str
    fecha: date
    valor_canonico: Decimal
    unidad_canonica: str
    valor_original: Decimal
    unidad_original: str
    rango_min: Decimal
    rango_max: Decimal
    laboratorio: str = ""
    notas: str = ""


class BovedaSalud:
    """Thread-safe segregated clinical store for one SQLite vault path."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._inicializar()

    def _conectar(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _inicializar(self) -> None:
        with self._lock, self._conectar() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS salud_consentimiento (
                    case_id TEXT PRIMARY KEY,
                    consentido INTEGER NOT NULL,
                    fecha_iso TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS salud_mediciones (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    biomarcador TEXT NOT NULL,
                    codigo_loinc TEXT NOT NULL,
                    fecha_iso TEXT NOT NULL,
                    valor_canonico TEXT NOT NULL,
                    unidad_canonica TEXT NOT NULL,
                    valor_original TEXT NOT NULL,
                    unidad_original TEXT NOT NULL,
                    rango_min TEXT NOT NULL,
                    rango_max TEXT NOT NULL,
                    laboratorio TEXT NOT NULL,
                    notas TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_salud_case_bio ON salud_mediciones (case_id, biomarcador, fecha_iso)"
            )
            conn.commit()

    def fijar_consentimiento(self, case_id: str, *, consentido: bool, hoy: date) -> None:
        with self._lock, self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO salud_consentimiento (case_id, consentido, fecha_iso)
                VALUES (?, ?, ?)
                ON CONFLICT(case_id) DO UPDATE SET consentido = excluded.consentido, fecha_iso = excluded.fecha_iso
                """,
                (case_id, 1 if consentido else 0, hoy.isoformat()),
            )
            conn.commit()

    def tiene_consentimiento(self, case_id: str) -> bool:
        with self._lock, self._conectar() as conn:
            fila = conn.execute(
                "SELECT consentido FROM salud_consentimiento WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        return bool(fila and fila["consentido"])

    def registrar_medicion(
        self,
        case_id: str,
        *,
        biomarcador: str,
        valor: Decimal | float | int | str,
        unidad: str,
        fecha: date,
        rango_min: Decimal | float | int | str | None = None,
        rango_max: Decimal | float | int | str | None = None,
        laboratorio: str = "",
        notas: str = "",
    ) -> MedicionClinica:
        if not self.tiene_consentimiento(case_id):
            raise ConsentimientoSaludRequeridoError(
                "El almacenamiento de datos clínicos (RGPD art. 9) requiere consentimiento explícito en la Bóveda de Salud."
            )
        valor_orig = valor if isinstance(valor, Decimal) else Decimal(str(valor))
        valor_can, unidad_can, bio = normalizar_medicion_ucum(biomarcador, valor_orig, unidad)
        r_min = Decimal(str(rango_min)) if rango_min is not None else bio.rango_min
        r_max = Decimal(str(rango_max)) if rango_max is not None else bio.rango_max
        med = MedicionClinica(
            id=f"med_{uuid4().hex[:16]}",
            case_id=case_id,
            biomarcador=bio.clave,
            codigo_loinc=bio.codigo_loinc,
            fecha=fecha,
            valor_canonico=valor_can,
            unidad_canonica=unidad_can,
            valor_original=valor_orig,
            unidad_original=unidad.strip(),
            rango_min=r_min,
            rango_max=r_max,
            laboratorio=" ".join(laboratorio.split())[:120],
            notas=" ".join(notas.split())[:300],
        )
        with self._lock, self._conectar() as conn:
            conn.execute(
                """
                INSERT INTO salud_mediciones (
                    id, case_id, biomarcador, codigo_loinc, fecha_iso,
                    valor_canonico, unidad_canonica, valor_original, unidad_original,
                    rango_min, rango_max, laboratorio, notas
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    med.id,
                    med.case_id,
                    med.biomarcador,
                    med.codigo_loinc,
                    med.fecha.isoformat(),
                    str(med.valor_canonico),
                    med.unidad_canonica,
                    str(med.valor_original),
                    med.unidad_original,
                    str(med.rango_min),
                    str(med.rango_max),
                    med.laboratorio,
                    med.notas,
                ),
            )
            conn.commit()
        return med

    def listar_mediciones(
        self,
        case_id: str,
        *,
        biomarcador: str | None = None,
    ) -> list[MedicionClinica]:
        consulta = "SELECT * FROM salud_mediciones WHERE case_id = ?"
        params: list[str] = [case_id]
        if biomarcador:
            consulta += " AND biomarcador = ?"
            params.append(biomarcador)
        consulta += " ORDER BY fecha_iso ASC, id ASC"
        with self._lock, self._conectar() as conn:
            filas = conn.execute(consulta, params).fetchall()
        return [
            MedicionClinica(
                id=str(f["id"]),
                case_id=str(f["case_id"]),
                biomarcador=str(f["biomarcador"]),
                codigo_loinc=str(f["codigo_loinc"]),
                fecha=date.fromisoformat(str(f["fecha_iso"])),
                valor_canonico=Decimal(str(f["valor_canonico"])),
                unidad_canonica=str(f["unidad_canonica"]),
                valor_original=Decimal(str(f["valor_original"])),
                unidad_original=str(f["unidad_original"]),
                rango_min=Decimal(str(f["rango_min"])),
                rango_max=Decimal(str(f["rango_max"])),
                laboratorio=str(f["laboratorio"]),
                notas=str(f["notas"]),
            )
            for f in filas
        ]

    def borrar_datos_de_caso(self, case_id: str) -> int:
        with self._lock, self._conectar() as conn:
            cur = conn.execute("DELETE FROM salud_mediciones WHERE case_id = ?", (case_id,))
            conn.execute("DELETE FROM salud_consentimiento WHERE case_id = ?", (case_id,))
            conn.commit()
            return int(cur.rowcount or 0)


__all__ = [
    "BovedaSalud",
    "ConsentimientoSaludRequeridoError",
    "MedicionClinica",
]
