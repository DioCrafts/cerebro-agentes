// Step 1 of the optimiser, «Tus cifras»: what the account says about the year, each figure with where it came from,
// changed in place («Cambiar» writes to the account at once), and only the figures still missing as boxes.
//
// With the account complete the step is a list and two buttons: three figures in view, «Ver las N cifras» for the
// rest, «Guardar y seguir luego» and «Siguiente». The harness counts those controls (medicion/medir.mjs).

import { useState } from "react";

import type { Fact } from "../../api";
import { ESTADOS, EXTRA, type FieldDef } from "../../lib/optimizador/campos";
import {
  CIFRAS_A_LA_VISTA,
  type Cifra,
  cifrasConocidas,
  cifrasQueFaltan,
  completas,
  definicion,
  etiquetaDe,
  valorAGuardar,
} from "../../lib/optimizador/pasos";
import { COMUNIDADES } from "../../lib/presentation";
import { Button, Caja, Flash, Link } from "../../ui";
import { ArrowRightIcon, CheckIcon } from "../../ui/iconos";
import { CampoCifra, CampoSelector } from "../calculos/piezas";
import { Field } from "./piezas";
import type { Optimizador } from "./useOptimizador";

interface Props {
  o: Optimizador;
  facts: Fact[];
  puedeGuardar: boolean;
  busy: boolean;
  /** «Lo que sé de ti», where the children and the spouse are edited. */
  onAbrirLoQueSe: () => void;
}

const SI_NO = [
  { value: "true", label: "Sí" },
  { value: "false", label: "No" },
];

const TRIBUTACION = [
  { value: "", label: "Aún no lo sé (compararé las dos)" },
  { value: "individual", label: "Cada uno su declaración" },
  { value: "conjunta_biparental", label: "Una declaración conjunta" },
];

function tipoCifra(def: FieldDef): "dinero" | "porcentaje" | "numero" {
  return def.kind === "money" || def.kind === "signed" ? "dinero" : def.kind === "percent" ? "porcentaje" : "numero";
}

/** A figure being changed in place: its box, «Guardar» and «Cancelar». */
function EditorCifra({ cifra, guardando, onGuardar, onCancelar }: { cifra: Cifra; guardando: boolean; onGuardar: (v: string | number | boolean | null) => void; onCancelar: () => void }) {
  const [borrador, setBorrador] = useState(cifra.crudo);
  const id = `opt-cambiar-${cifra.name}`;
  let campo;
  if (cifra.clase === "comunidad") {
    campo = <CampoSelector id={id} etiqueta={cifra.etiqueta} valor={borrador} onCambio={setBorrador} opciones={COMUNIDADES.filter((c) => c.value)} />;
  } else if (cifra.clase === "estado") {
    campo = <CampoSelector id={id} etiqueta={cifra.etiqueta} valor={borrador} onCambio={setBorrador} opciones={ESTADOS.filter((e) => e.value)} />;
  } else if (cifra.def?.kind === "flag") {
    campo = <CampoSelector id={id} etiqueta={cifra.etiqueta} valor={borrador === "true" ? "true" : "false"} onCambio={setBorrador} opciones={SI_NO} />;
  } else {
    campo = (
      <CampoCifra
        id={id}
        etiqueta={cifra.etiqueta}
        tipo={cifra.def ? tipoCifra(cifra.def) : "numero"}
        valor={borrador}
        onCambio={setBorrador}
        ayuda="Si lo borras, deja de constar en tu cuenta y el plan lo tratará como «no lo sé»."
      />
    );
  }
  const guardar = () => {
    if (cifra.clase === "comunidad" || cifra.clase === "estado") onGuardar(borrador);
    else if (cifra.def) onGuardar(borrador.trim() ? valorAGuardar(cifra.def, borrador) : null);
  };
  return (
    // Escape cancels the change only (the page around it stays).
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <form
      aria-label={`Cambiar «${cifra.etiqueta}»`}
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        guardar();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onCancelar();
        }
      }}
    >
      {campo}
      <div className="flex gap-2">
        <Button type="submit" size="small" variant="primary" leadingVisual={CheckIcon} loading={guardando}>
          Guardar
        </Button>
        <Button type="button" size="small" onClick={onCancelar} disabled={guardando}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}

export function PasoCifras({ o, facts, puedeGuardar, busy, onAbrirLoQueSe }: Props) {
  const { base, vista, peticion, state, acciones, year } = o;
  const { cambiando, saving, saveError, paraLuego, form } = state;
  const [todas, setTodas] = useState(false);
  const conocidas = cifrasConocidas(facts, base);
  const faltan = cifrasQueFaltan(base);
  const { tiene, de } = completas(base);
  const visibles = todas ? conocidas : conocidas.slice(0, CIFRAS_A_LA_VISTA);
  const ocultas = conocidas.length - visibles.length;
  // Figures of «Más datos» the account does not have, offered once the whole list is open.
  const conocidasSet = new Set(conocidas.map((c) => c.name));
  const anadibles = EXTRA.filter((f) => !conocidasSet.has(f.name) && !faltan.includes(f.name) && !form.extraFields.includes(f.name) && !(base.caseChildren !== null && f.name.startsWith("num_descendientes")));
  const anadidas = form.extraFields.map(definicion).filter((d): d is FieldDef => d !== undefined && !conocidasSet.has(d.name));
  const preguntaConjunta = vista.married && !base.storedPrefs?.tributacion_prevista;
  const pedidas = faltan.length + anadidas.length + (preguntaConjunta ? 1 : 0);

  function fila(c: Cifra) {
    if (cambiando === c.name) {
      return (
        <Caja.Fila key={c.name}>
          <EditorCifra cifra={c} guardando={saving} onGuardar={(v) => void acciones.guardarCifra(c.name, v)} onCancelar={() => acciones.cambiar(null)} />
        </Caja.Fila>
      );
    }
    return (
      <Caja.Fila key={c.name} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 sm:grid-cols-[minmax(0,1fr)_auto_auto]">
        <div className="min-w-0">
          <p className="m-0 text-sm">{c.etiqueta}</p>
          <p className="m-0 text-xs text-fg-muted">{c.origen}</p>
        </div>
        <p className="m-0 text-right font-semibold tabular-nums">{c.valor}</p>
        {puedeGuardar && (
          <Button
            size="small"
            variant="invisible"
            className="col-span-2 justify-self-end sm:col-span-1"
            aria-label={`Cambiar ${c.etiqueta.toLowerCase()}`}
            disabled={busy || saving}
            onClick={() => (c.clase === "hijos" ? onAbrirLoQueSe() : acciones.cambiar(c.name))}
          >
            Cambiar
          </Button>
        )}
      </Caja.Fila>
    );
  }

  function campoQueFalta(name: string) {
    if (name === "comunidad_autonoma") {
      return (
        <CampoSelector
          key={name}
          id="opt-comunidad_autonoma"
          etiqueta="Comunidad autónoma"
          valor={vista.comunidad}
          onCambio={(v) => acciones.setForm((f) => ({ ...f, comunidadEdit: v }))}
          opciones={COMUNIDADES}
          falta={!vista.comunidad}
        />
      );
    }
    if (name === "estado_civil") {
      return (
        <CampoSelector
          key={name}
          id="opt-estado_civil"
          etiqueta="Estado civil"
          valor={vista.estado}
          onCambio={(v) => acciones.setForm((f) => ({ ...f, estadoEdit: v }))}
          opciones={ESTADOS}
          ayuda="Si estás casado o casada, el plan compara la declaración conjunta."
          falta={!vista.estado}
        />
      );
    }
    const def = definicion(name);
    if (!def) return null;
    return (
      <Field
        key={name}
        id={`opt-${name}`}
        def={{ ...def, label: etiquetaDe(name) }}
        value={vista.value(name)}
        onChange={(raw) => acciones.setEdit(name, raw)}
        problem={peticion.problems[`opt-${name}`]}
        dirty={name in peticion.datos}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Caja as="section" aria-labelledby="opt-conocidas">
        <Caja.Cabecera>
          <h3 id="opt-conocidas" className="m-0 flex-1 text-sm font-semibold">
            Esto es lo que sé de tu {year}
          </h3>
          <span className="text-xs text-fg-muted">
            {tiene} de {de} completas
          </span>
        </Caja.Cabecera>
        {conocidas.length === 0 ? (
          <Caja.Cuerpo>
            <p className="m-0 text-sm text-fg-muted">Tu cuenta aún no tiene cifras de este año. Escribe abajo las que sepas, o adjunta tu certificado de retenciones desde la caja de texto.</p>
          </Caja.Cuerpo>
        ) : (
          <Caja.Lista>{visibles.map(fila)}</Caja.Lista>
        )}
        {(ocultas > 0 || todas) && (
          <Caja.Pie>
            <Button size="small" variant="invisible" aria-expanded={todas} onClick={() => setTodas(!todas)}>
              {todas ? "Ver menos" : `Ver las ${conocidas.length} cifras`}
            </Button>
          </Caja.Pie>
        )}
      </Caja>

      {saveError && (
        <Flash variant="danger" role="alert">
          {saveError}
        </Flash>
      )}

      {pedidas > 0 && (
        <section aria-labelledby="opt-faltan" className="flex flex-col gap-3">
          <div>
            <h3 id="opt-faltan" className="m-0 text-base font-semibold">
              {pedidas === 1 ? "Me falta una cosa" : `Me faltan ${pedidas} cosas`}
            </h3>
            <p className="m-0 mt-1 text-sm text-fg-muted">Si no sabes una cifra, déjala vacía: el plan supondrá 0 € y te lo dirá. Un 0 escrito cuenta como cero.</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {faltan.map(campoQueFalta)}
            {anadidas.map((d) => campoQueFalta(d.name))}
            {preguntaConjunta && (
              <CampoSelector
                id="opt-tributacion-actual"
                etiqueta="¿Declaráis juntos tu cónyuge y tú?"
                valor={form.tributacionEdit ?? ""}
                onCambio={(v) => acciones.setForm((f) => ({ ...f, tributacionEdit: v === "individual" || v === "conjunta_biparental" ? v : null }))}
                opciones={TRIBUTACION}
                ayuda="Para comparar me hacen falta sus cifras: te las pediré en el paso 2."
              />
            )}
          </div>
        </section>
      )}

      {todas && anadibles.length > 0 && (
        <CampoSelector
          id="opt-add-extra"
          etiqueta="Añadir otro dato que puede cambiar tus deducciones"
          valor=""
          onCambio={(v) => {
            if (v) acciones.addExtra(v);
          }}
          opciones={[{ value: "", label: "Guardería, alquiler, ascendientes…" }, ...anadibles.map((f) => ({ value: f.name, label: f.label }))]}
        />
      )}

      {base.caseChildren === null && todas && (
        <p className="m-0 text-sm text-fg-muted">
          El detalle de cada hijo y las cifras de tu cónyuge se editan en{" "}
          <Link as="button" type="button" inline onClick={onAbrirLoQueSe}>
            Lo que sé de ti
          </Link>
          .
        </p>
      )}

      <div className="flex flex-col gap-2 border-t border-border-default pt-3">
        {paraLuego && (
          <p role="status" className="m-0 text-sm text-fg-success">
            Guardado. Lo tienes en Hoy › En marcha.
          </p>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {puedeGuardar && (
            <Button onClick={() => void acciones.seguirLuego()} disabled={busy || saving}>
              Guardar y seguir luego
            </Button>
          )}
          <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => void acciones.siguiente()} loading={saving && cambiando === null} disabled={busy}>
            Siguiente: qué estás dispuesto a hacer
          </Button>
        </div>
      </div>
    </div>
  );
}
