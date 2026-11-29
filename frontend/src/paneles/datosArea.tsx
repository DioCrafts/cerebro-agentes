// «Datos» of an area without a data panel of its own (Dinero y gastos, Casa y suministros): what Cerebro knows for
// that area, read-only, from the facts its modules declare. They are changed in the area's Ajustes, inside each
// module, where the form knows each field's type.

import type { ComponentType } from "react";

import { textoDeValor } from "../lib/guards";
import { Blankslate, Button, Caja, CargandoLista, Label } from "../ui";
import { DatabaseIcon } from "../ui/iconos";
import { modulosDeArea } from "./modulosDeArea";
import type { PropsPanel } from "./tipos";

function datos(areaId: string): ComponentType<PropsPanel> {
  const claves = modulosDeArea(areaId);
  return function DatosDeArea({ ctx }: PropsPanel) {
    const modulos = (ctx.modulos.datos?.modulos ?? []).filter((m) => claves.has(m.clave));
    if (ctx.modulos.datos === null && ctx.modulos.error === null) return <CargandoLista filas={3} etiqueta="Cargando los datos del área" />;
    const valores = new Map(ctx.caso.facts.map((f) => [f.name, f.value]));
    const filas = modulos.flatMap((m) => m.hechos.map((h) => ({ modulo: m.nombre, activo: m.activo, hecho: h, valor: valores.get(h.nombre) })));
    const irAAjustes = () => ctx.abrir(`ajustes-${areaId}`);
    if (filas.length === 0)
      return (
        <Blankslate narrow>
          <Blankslate.Visual>
            <DatabaseIcon size={24} />
          </Blankslate.Visual>
          <Blankslate.Heading as="h3">Esta área todavía no me pide datos</Blankslate.Heading>
          <Blankslate.Description>Cuando enciendas algo en Ajustes, aquí verás lo que sé para ello.</Blankslate.Description>
          <div className="mt-3">
            <Button onClick={irAAjustes}>Ir a Ajustes</Button>
          </div>
        </Blankslate>
      );
    const conValor = filas.filter((f) => f.valor !== undefined && f.valor !== null).length;
    return (
      <Caja as="section" aria-label="Lo que sé para esta área">
        <Caja.Cabecera
          titulo={`${conValor} de ${filas.length} datos rellenos`}
          acciones={
            <Button size="small" onClick={irAAjustes}>
              Cambiar en Ajustes
            </Button>
          }
        />
        <Caja.Lista>
          {filas.map(({ modulo, activo, hecho, valor }) => (
            <Caja.Fila key={hecho.nombre} className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="min-w-0">
                <span className="block font-semibold">{hecho.etiqueta}</span>
                <span className="block text-xs text-fg-muted">
                  {modulo}
                  {!activo && " · apagado"}
                </span>
              </span>
              {valor === undefined || valor === null ? (
                <Label variant="secondary">Sin rellenar</Label>
              ) : (
                <span className="font-semibold tabular-nums">{hecho.sensible ? "Guardado" : textoDeValor(valor)}</span>
              )}
            </Caja.Fila>
          ))}
        </Caja.Lista>
      </Caja>
    );
  };
}

export const DatosDinero = datos("dinero");
export const DatosCasa = datos("casa");
