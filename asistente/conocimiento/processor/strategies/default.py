"""Default Docling-backed strategy — claims every file as a last resort.

This is the strategy the project shipped before the registry existed:
parse with :class:`docling.document_converter.DocumentConverter` and chunk
with the per-worker
:class:`docling.chunking.HybridChunker`. It is the right call for the
overwhelming majority of files in the corpus — small to medium HTMLs /
PDFs where Docling's layout-aware parsing and tokenizer-aware chunking
both pay off.

It is registered **last** in the registry so it catches anything no
specialised strategy claimed.
"""

from __future__ import annotations

from collections.abc import Sequence

from asistente.conocimiento.fragmento import FragmentoRecuperado
from asistente.conocimiento.processor.strategies.base import IngestStrategy


class DefaultDoclingStrategy(IngestStrategy):
    """Catch-all strategy: Docling parse + per-worker HybridChunker.

    Lives one level removed from ``_process_one_file`` in
    ``document_loader.py`` so we can route to a different strategy without
    touching the loader. The actual Docling call is implemented in the
    loader (it owns the per-worker tokenizer state); this strategy is
    intentionally a thin shim that signals **"use the default path"**.
    """

    strategy_id = "default-docling-v1"

    def probe(self, file_path: str) -> bool:  # noqa: ARG002 — interface contract
        # Always wins as the last-registered strategy. Returning True
        # unconditionally is the explicit "I claim everything that fell
        # through" — registration order guarantees no specialised
        # strategy is shadowed.
        return True

    def parse(self, file_path: str) -> Sequence[FragmentoRecuperado]:
        # Concrete parsing lives in ``document_loader._docling_parse_default``
        # because it needs the per-worker ``_WORKER_CHUNKER`` initialised by
        # the multiprocessing pool initialiser. Importing it here avoids a
        # circular import at module load.
        from asistente.conocimiento.processor.document_loader import _docling_parse_default

        return _docling_parse_default(file_path)


__all__ = ["DefaultDoclingStrategy"]
