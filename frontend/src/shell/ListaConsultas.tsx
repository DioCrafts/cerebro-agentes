// The recent conversations (the history in this browser), under the destinations in the sidebar on a computer and
// in a side sheet on a phone: a heading with the primary «Nueva» button, a NavList with the one on screen marked
// (only while «Preguntar» is the destination) and the disclaimer. The ten most recent show; the rest unfold.

import { useState } from "react";

import { relativeTime } from "../lib/presentation";
import type { Conversation } from "../lib/storage";
import { Button, Heading, NavList, VisuallyHidden } from "../ui";
import { CommentDiscussionIcon, InfoIcon, PlusIcon, TrashIcon } from "../ui/iconos";

const RECIENTES = 10;

interface ListaConsultasProps {
  conversations: Conversation[];
  activeId: string;
  /** The conversation is on screen (its item is marked as the current page). */
  enConversacion: boolean;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onNewConsultation: () => void;
}

export function ListaConsultas({ conversations, activeId, enConversacion, onSelect, onDelete, onNewConsultation }: ListaConsultasProps) {
  const [todas, setTodas] = useState(false);
  const visibles = todas ? conversations : conversations.slice(0, RECIENTES);
  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby="titulo-consultas" className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <Heading as="h2" variant="small" id="titulo-consultas">
            Conversaciones recientes
          </Heading>
          <Button variant="primary" size="small" leadingVisual={PlusIcon} onClick={onNewConsultation}>
            Nueva
          </Button>
        </div>
        {conversations.length === 0 ? (
          <p className="m-0 text-fg-muted">Tus conversaciones aparecerán aquí y se guardan en este navegador.</p>
        ) : (
          <NavList aria-labelledby="titulo-consultas">
            {visibles.map((c) => (
              <NavList.Item
                key={c.id}
                as="button"
                aria-current={enConversacion && c.id === activeId ? "page" : undefined}
                onClick={() => onSelect(c.id)}
              >
                <NavList.LeadingVisual>
                  <CommentDiscussionIcon />
                </NavList.LeadingVisual>
                {/* The date inside the label, not as a Description: the item's accessible name must contain all
                    its visible text (WCAG 2.5.3; Primer names it with the label only). */}
                {/* One line with an ellipsis: Primer's label does not wrap inside a button, and a long title
                    widened the pane until it scrolled sideways. */}
                <span className="block truncate">{c.title}</span>
                <span className="block text-xs text-fg-muted">
                  <VisuallyHidden>, </VisuallyHidden>
                  {relativeTime(c.updatedAt)}
                </span>
                <NavList.TrailingAction label={`Eliminar la conversación «${c.title}»`} icon={TrashIcon} onClick={() => onDelete(c.id)} />
              </NavList.Item>
            ))}
          </NavList>
        )}
        {conversations.length > RECIENTES && (
          <Button size="small" variant="invisible" onClick={() => setTodas((v) => !v)} aria-expanded={todas}>
            {todas ? "Ver solo las recientes" : `Ver las ${conversations.length}`}
          </Button>
        )}
        {/* Inside the section, so it belongs to a landmark like the rest of the page. */}
        <p className="m-0 mt-2 flex gap-2 border-t border-border-muted pt-4 text-xs text-fg-muted">
          <InfoIcon className="mt-0.5 shrink-0" />
          <span>
            <strong className="text-fg-default">Herramienta de apoyo.</strong> En decisiones con consecuencias legales, fiscales o de
            salud, contrasta también con un profesional.
          </span>
        </p>
      </section>
    </div>
  );
}
