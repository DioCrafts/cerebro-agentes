// Step 2 of the optimiser, «Qué estás dispuesto a hacer»: the spouse's figures (to compare the joint return), what
// the person accepts to do before 31 December (pension contributions, donations) and, folded, the rest (latent
// gains and losses, the date of the plan). What is chosen here goes to the account on «Calcular mi plan».

import { stated } from "../../lib/formulario";
import { type LimitName, SPOUSE } from "../../lib/optimizador/campos";
import { Button, Flash, FormControl, Radio, RadioGroup, TextInput } from "../../ui";
import { ArrowLeftIcon, GraphIcon } from "../../ui/iconos";
import { Plegable, SeccionFormulario } from "../calculos/piezas";
import { EditorPosiciones } from "./EditorPosiciones";
import { Field } from "./piezas";
import type { Optimizador } from "./useOptimizador";
import type { Iliquidez } from "../../lib/optimizador/campos";

interface Props {
  o: Optimizador;
  /** Whether saving to the account is offered (an account and a way to write its facts). */
  puedeGuardar: boolean;
  busy: boolean;
}

const ILIQUIDEZ: Array<[Iliquidez, string]> = [
  ["si", "Sí, acepto que el dinero quede inmovilizado hasta la jubilación"],
  ["no", "No: necesito poder disponer de ese dinero (no se proponen planes de pensiones)"],
  ["", "Aún no lo sé (el plan supondrá que sí y te lo dirá)"],
];

// The spouse's figures in view; the rest, folded.
const CONYUGE_A_LA_VISTA = new Set(["rendimiento_trabajo_bruto", "retenciones", "edad"]);

export function PasoDispuesto({ o, puedeGuardar, busy }: Props) {
  const { vista, base, peticion, problemIds, stale, today, year, conExpediente, state, acciones } = o;
  const { married, iliquidez, spouseValue, limitValue } = vista;
  const { spouseBaseline, limitsBaseline, storedSpouse } = base;
  const { problems } = peticion;
  const { form, computed, loading, error, saving, saveError, paraLuego } = state;
  const { fechaEdit } = form;
  const { calcular, setForm } = acciones;
  const invalid = problemIds.length > 0;
  const fecha = fechaEdit ?? today;
  const fechaPasada = fecha > `${year}-12-31`;
  const limitDirty = (name: LimitName) => conExpediente && stated("money", limitValue(name)) !== stated("money", limitsBaseline[name]);

  const limitField = (name: LimitName, label: string, hint: string, className?: string) => (
    <Field
      id={`opt-${name}`}
      def={{ name, label, kind: "money", hint }}
      value={limitValue(name)}
      onChange={(raw) => acciones.setLimit(name, raw)}
      problem={problems[`opt-${name}`]}
      dirty={limitDirty(name)}
      className={className}
    />
  );
  const spouseField = (def: (typeof SPOUSE)[number]) => (
    <Field
      key={def.name}
      id={`opt-conyuge-${def.name}`}
      def={def}
      value={spouseValue(def.name)}
      onChange={(raw) => acciones.setSpouseEdit(def.name, raw)}
      problem={problems[`opt-conyuge-${def.name}`]}
      dirty={conExpediente && stated(def.kind, spouseValue(def.name)) !== stated(def.kind, spouseBaseline[def.name])}
    />
  );
  // With figures stored, every box that holds one is in view (folding it would hide a figure the plan uses).
  const conyugeVisible = SPOUSE.filter((d) => CONYUGE_A_LA_VISTA.has(d.name) || spouseBaseline[d.name] !== undefined);
  const conyugeMas = SPOUSE.filter((d) => !conyugeVisible.includes(d));
  const masProblema = Object.keys(problems).some((id) => id === "opt-donativo_recurrente_importe_anterior" || id === "opt-fecha" || id.startsWith("opt-pos-"));

  return (
    <form id="opt-form" onSubmit={(e) => void calcular(e)} noValidate className="flex flex-col gap-6">
      {married && (
        <SeccionFormulario
          titulo="Las cifras de tu cónyuge"
          nota={
            "Para comparar la declaración conjunta con las individuales hacen falta sus cifras por separado." +
            (storedSpouse ? " Las que ya constan en tu cuenta aparecen rellenas." : " Las que escribas se guardan en tu cuenta, en «Lo que sé de ti».")
          }
        >
          {conyugeVisible.map(spouseField)}
          {conyugeMas.length > 0 && (
            <Plegable titulo="Más cifras de tu cónyuge (opcional)" className="sm:col-span-2">
              <div className="grid gap-4 sm:grid-cols-2">{conyugeMas.map(spouseField)}</div>
            </Plegable>
          )}
        </SeccionFormulario>
      )}

      <SeccionFormulario titulo="Planes de pensiones">
        {limitField(
          "aportacion_maxima_pensiones",
          "Lo que aún puedes aportar a tu plan",
          "Este año, además de lo ya aportado. Vacío si no lo sabes: el plan supone que puedes llegar al máximo que reduce tu impuesto, y te lo dice.",
        )}
        {married && limitField("aportacion_maxima_pensiones_conyuge", "Y al plan de tu cónyuge", "Igual: vacío si no lo sabes.")}
        <div className="sm:col-span-2">
          <RadioGroup name="opt-iliquidez">
            <RadioGroup.Label>¿Aceptas que el dinero quede inmovilizado hasta la jubilación?</RadioGroup.Label>
            <RadioGroup.Caption>Lo aportado a un plan de pensiones solo se puede rescatar en la jubilación y en otros supuestos tasados.</RadioGroup.Caption>
            {ILIQUIDEZ.map(([v, label]) => (
              <FormControl key={v || "nose"} id={v === "si" ? "opt-acepta_iliquidez" : `opt-iliquidez-${v || "nose"}`}>
                <Radio value={v} checked={iliquidez === v} onChange={() => setForm((f) => ({ ...f, iliquidezEdit: v }))} />
                <FormControl.Label className="font-normal">{label}</FormControl.Label>
              </FormControl>
            ))}
          </RadioGroup>
        </div>
      </SeccionFormulario>

      <SeccionFormulario titulo="Donativos">
        {limitField(
          "donativo_previsto",
          "Donativo que harás de todos modos",
          "El plan elige a qué tipo de entidad conviene hacerlo (y, si sois matrimonio, quién lo hace); no te propone donar más.",
        )}
        {limitField(
          "presupuesto_donativos",
          "Presupuesto máximo (opcional)",
          "Si lo indicas, el plan puede proponerte donar algo más, nunca por encima de este importe. Donar siempre cuesta dinero: verás su coste neto.",
        )}
      </SeccionFormulario>

      <Plegable
        titulo="Más opciones: ventas con pérdidas o ganancias, donativo recurrente y fecha del plan"
        abierto={acciones.section("mas", masProblema || form.positionsEdit !== null || base.positionsBaseline.length > 0)}
        onAlternar={() => acciones.toggleSection("mas", masProblema || form.positionsEdit !== null || base.positionsBaseline.length > 0)}
      >
        <div className="flex flex-col gap-6 py-1">
          <SeccionFormulario titulo="Donativo recurrente">
            {limitField(
              "donativo_recurrente_importe_anterior",
              "Lo que donaste el año pasado a la misma entidad (opcional)",
              "Solo si le donas desde hace al menos dos años y el año pasado no le diste menos que el anterior: parte del donativo deduce más (art. 19.1 Ley 49/2002).",
              "sm:col-span-2",
            )}
          </SeccionFormulario>
          <EditorPosiciones o={o} />
          <SeccionFormulario titulo="Fecha del plan">
            <div className="flex flex-wrap items-end gap-2 sm:col-span-2">
              <FormControl id="opt-fecha">
                <FormControl.Label>Día para el que se hace el plan</FormControl.Label>
                <TextInput
                  type="date"
                  value={fecha}
                  onChange={(e) => setForm((f) => ({ ...f, fechaEdit: e.target.value }))}
                  validationStatus={problems["opt-fecha"] ? "error" : undefined}
                  className={!problems["opt-fecha"] && fechaEdit && fechaEdit !== today ? "!border-border-accent" : undefined}
                />
                <FormControl.Caption>
                  Por defecto, hoy. Hasta el 31 de diciembre de {year} aún puedes aportar, vender o donar; después solo quedan las opciones de la declaración (conjunta o individual).
                </FormControl.Caption>
                {problems["opt-fecha"] && <FormControl.Validation variant="error">{problems["opt-fecha"]}</FormControl.Validation>}
              </FormControl>
              {fechaEdit !== null && fechaEdit !== today && (
                <Button variant="invisible" onClick={() => setForm((f) => ({ ...f, fechaEdit: null }))}>
                  Volver a hoy
                </Button>
              )}
            </div>
            {fechaPasada && <Flash className="sm:col-span-2">Con esta fecha el ejercicio {year} ya ha terminado: solo se valoran las opciones de la declaración.</Flash>}
          </SeccionFormulario>
        </div>
      </Plegable>

      <div className="sticky bottom-0 z-10 flex flex-col gap-2 border-t border-border-default bg-canvas-default py-3">
        {error && (
          <Flash id="opt-error" variant="danger" role="alert">
            {error}
          </Flash>
        )}
        {saveError && (
          <Flash variant="danger" role="alert">
            {saveError}
          </Flash>
        )}
        {invalid ? (
          <p role="status" className="m-0 text-sm font-semibold text-fg-danger">
            Hay {problemIds.length === 1 ? "un dato" : `${problemIds.length} datos`} que revisar (en rojo).
          </p>
        ) : stale ? (
          <p role="status" className="m-0 text-sm font-semibold text-fg-attention">
            Has cambiado datos: el plan calculado ya no corresponde a lo que has escrito.
          </p>
        ) : (
          paraLuego && (
            <p role="status" className="m-0 text-sm text-fg-success">
              Guardado. Lo tienes en Hoy › En marcha.
            </p>
          )
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="invisible" leadingVisual={ArrowLeftIcon} onClick={() => acciones.showTab("cifras")}>
            Tus cifras
          </Button>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {puedeGuardar && (
              <Button onClick={() => void acciones.seguirLuego()} disabled={busy || saving || invalid}>
                Guardar y seguir luego
              </Button>
            )}
            <Button type="submit" variant="primary" leadingVisual={GraphIcon} loading={loading || saving} aria-describedby={error ? "opt-error" : undefined}>
              {computed ? "Recalcular mi plan" : "Calcular mi plan"}
            </Button>
          </div>
        </div>
      </div>
    </form>
  );
}
