// «Ajustes» of each area and «Tú › Conexiones»: the part of «Módulos» (ModulosPanel) that belongs there. The
// component is the same; it only receives the modules of that area (src/lib/areas.ts) and their actions. The
// modules no area claims (Gmail, for one) go to Conexiones, as they belong to the account.

import type { ComponentType } from "react";

import type { ModulosResponse } from "../apiModulos";
import { ModulosPanel } from "../components/ModulosPanel";
import { modulosConArea, modulosDeArea } from "./modulosDeArea";
import type { PropsPanel } from "./tipos";

function filtrar(datos: ModulosResponse | null, incluir: (clave: string) => boolean): ModulosResponse | null {
  return datos ? { ...datos, modulos: datos.modulos.filter((m) => incluir(m.clave)) } : null;
}

function ajustes(incluir: (clave: string) => boolean): ComponentType<PropsPanel> {
  return function AjustesDeModulos({ ctx, open }: PropsPanel) {
    return (
      <ModulosPanel
        open={open}
        modulos={filtrar(ctx.modulos.datos, incluir)}
        loading={ctx.modulos.datos === null && ctx.modulos.error === null}
        error={ctx.modulos.error}
        onToggle={ctx.modulos.cambiar}
        caseId={ctx.caso.id}
        facts={ctx.caso.facts}
        onCaseUpdated={(updated) => {
          ctx.aplicarCaso(updated);
          ctx.avisos.recargar();
        }}
        acciones={ctx.acciones.items.filter((a) => incluir(a.modulo))}
        onDecide={ctx.acciones.decidir}
        disabled={ctx.ocupado}
        onRetry={ctx.modulos.recargar}
      />
    );
  };
}

const delArea = (areaId: string) => {
  const claves = modulosDeArea(areaId);
  return (clave: string) => claves.has(clave);
};

export const AjustesDinero = ajustes(delArea("dinero"));
export const AjustesCasa = ajustes(delArea("casa"));
export const AjustesImpuestos = ajustes(delArea("impuestos"));
export const Conexiones = ajustes((clave) => !modulosConArea().has(clave));
