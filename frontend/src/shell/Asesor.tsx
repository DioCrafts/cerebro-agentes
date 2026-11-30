// The advisor's shell, laid out like a GitHub page: the global header (CabeceraGlobal), then a PageLayout with the
// navigation in the pane (the five destinations and the recent conversations) and, in the content, the place the
// URL names (docs/ui/arbol-navegacion.md): Hoy, a conversation, Encargos, an area or Tú. On a phone the pane goes
// and a bottom bar holds the destinations.
//
// Panels of the registry (src/paneles/registro.ts) live under a destination: an area's calculators, Datos and
// Ajustes, the kinds of encargo, the sections of Tú. PanelHost mounts the one the path names (destinos.ts,
// panelDeRuta) under the destination's own content, and keeps it mounted when the user goes elsewhere.

import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { getCase } from "../api";
import { AvisoInstalar } from "../components/AvisoInstalar";
import { Composer } from "../components/Composer";
import { PanelHost } from "../components/PanelHost";
import { Portada } from "../components/Portada";
import type { SimulatorSeed } from "../components/SimulatorPanel";
import type { AccionRespuesta } from "../lib/accionesRespuesta";
import { useCalculosEnMarcha } from "../lib/enMarcha";
import { newId } from "../lib/id";
import { useNavegadorActivo } from "../lib/navegador";
import { sincronizarPush } from "../lib/push";
import { admiteServiceWorker } from "../lib/pwa";
import type { Ruta } from "../lib/rutas";
import { navegar, rutaAHref, useRuta, volver } from "../lib/rutas";
import { useTheme } from "../lib/theme";
import { modulosActivos, panelesVisibles, rutaDePanel } from "../paneles/registro";
import type { CalculadoraConSemilla, ContextoPanel, Insignias } from "../paneles/tipos";
import type { Comando, ItemNavegacion } from "../ui";
import { BarraInferior, Button, CargandoTexto, Flash, HuecoBarraInferior, NavegacionLateral, PageLayout } from "../ui";
import { CommentDiscussionIcon, MoonIcon, PlusIcon, SunIcon } from "../ui/iconos";
import { Areas } from "./Areas";
import { CabeceraGlobal } from "./CabeceraGlobal";
import {
  AREAS_NAV,
  DESTINOS,
  NOMBRE_LO_QUE_SE,
  NOMBRE_PESTANA,
  NOMBRE_SECCION_TU,
  TIPOS_ENCARGO,
  hrefDestino,
  panelDeRuta,
  rutaCanonica,
  tituloDeRuta,
} from "./destinos";
import { Encargos } from "./Encargos";
import { Hoy } from "./Hoy";
import { ListaConsultas } from "./ListaConsultas";
import { cargarHilo } from "./precargas";
import { EnlaceCalidad, Tu } from "./Tu";
import { useAvisos } from "./useAvisos";
import { useBandeja } from "./useBandeja";
import { useConsulta } from "./useConsulta";
import { useModulos } from "./useModulos";

// The conversation's turns (answers, sources, checks, the council…) are out of the first load: Hoy and an empty
// conversation do not need them. The chunk downloads with the first keystroke in the question box (the answer takes
// longer than the chunk), or straight away when a conversation with turns is on screen (main.tsx asks for it even
// earlier, see precargas.ts). Not when the browser is idle: on a deep-linked panel the browser is idle while the
// panel's chunk arrives, and the turns then competed with it.
const Hilo = lazy(() => cargarHilo().then((m) => ({ default: m.Hilo })));
const precargarHilo = () => void cargarHilo().catch(() => undefined);
// The phone menu (the conversations) is a Primer Dialog, out of the first load until it opens.
const Dialog = lazy(() => import("../ui/DialogoMenu"));

// The signed-in account, when the backend has accounts.
export interface AccountControls {
  email: string;
  onOpenPrivacy: () => void;
  onLogout: () => void;
}

/** The place `id` of the registry lives at (Hoy for an unknown id). */
function irAPanel(id: string) {
  navegar(rutaDePanel(id) ?? "/hoy");
}

export function Asesor({ account }: { account?: AccountControls }) {
  const [theme, toggleTheme] = useTheme();
  const [menuOpen, setMenuOpen] = useState(false);
  // Figures the optimiser hands to the simulator ("Usar este plan en el simulador"): the simulator is
  // remounted with them, for the conversation they were computed in.
  const [simulatorSeed, setSimulatorSeed] = useState<{
    id: number;
    conversationId: string;
    seed: SimulatorSeed;
  } | null>(null);
  // Figures an answer hands to the optimiser or to Autónomos («Abrir en … con estas cifras»): that calculator is
  // remounted with them, for the conversation the answer is in.
  const [semillaCalculo, setSemillaCalculo] = useState<{ id: number; conversationId: string; calculadora: CalculadoraConSemilla; cifras: Record<string, string> } | null>(null);
  // «Calidad del asistente» unfolded (it stays folded until asked for, once per visit).
  const [calidadVisible, setCalidadVisible] = useState(false);
  // A question asked from Hoy while another conversation was open: it goes to a new conversation, sent once
  // that conversation is the active one.
  const envioPendiente = useRef<{ id: string; texto: string } | null>(null);
  const { ruta, conocida } = useRuta();

  const consulta = useConsulta({
    alCambiarDeConversacion: () => {
      setSimulatorSeed(null);
      setSemillaCalculo(null);
      setMenuOpen(false);
    },
    alPrepararAcciones: () => modulos.recargarAcciones(),
  });
  const { active, activeId } = consulta;
  const avisos = useAvisos(active.caseId, active.facts);
  const modulos = useModulos(active.caseId, {
    aplicarCaso: consulta.applyCase,
    alCambiar: avisos.recargar,
  });
  const navegadorActivo = useNavegadorActivo(true);

  useEffect(() => {
    void sincronizarPush();
  }, []);

  // An unknown path goes to Hoy; `/tu`, `/areas/<área>` and `/c` to their canonical form. Without a history entry.
  const canonica = conocida ? rutaAHref(rutaCanonica(ruta, activeId)) : "/hoy";
  useEffect(() => {
    if (canonica !== window.location.pathname) navegar(`${canonica}${window.location.search}`, { reemplazar: true });
  }, [canonica]);

  // The conversation in the path and the active one agree. A new path (a link, Back) chooses the conversation; a
  // change of conversation from inside (one deleted, «Nueva») moves the path.
  const vistos = useRef({ ruta: ruta.destino === "preguntar" ? ruta.conversacion : null, activa: activeId });
  const conversacionEnRuta = ruta.destino === "preguntar" ? ruta.conversacion : null;
  const switchTo = consulta.switchTo;
  useEffect(() => {
    const antes = vistos.current;
    vistos.current = { ruta: conversacionEnRuta, activa: activeId };
    if (conversacionEnRuta === null) return;
    if (conversacionEnRuta !== antes.ruta) {
      if (conversacionEnRuta !== activeId) switchTo(conversacionEnRuta);
    } else if (activeId !== antes.activa && conversacionEnRuta !== activeId) {
      navegar(`/c/${encodeURIComponent(activeId)}`, { reemplazar: true });
    }
  }, [conversacionEnRuta, activeId, switchTo]);

  // A question asked from Hoy, sent once its new conversation is on screen.
  const submit = consulta.submit;
  useEffect(() => {
    const pendiente = envioPendiente.current;
    if (pendiente && activeId === pendiente.id) {
      envioPendiente.current = null;
      void submit(pendiente.texto);
    }
  }, [activeId, submit]);

  const paneles = useMemo(
    () =>
      panelesVisibles({
        modulosActivos: modulosActivos(modulos.datos),
        flags: { navegador: navegadorActivo, pwa: admiteServiceWorker() },
        conCuenta: account !== undefined,
      }),
    [modulos.datos, navegadorActivo, account],
  );
  // The panel the path names, if it is offered now (a module off, a flag off: the destination says so instead).
  const panelRuta = panelDeRuta(ruta);
  const ocultoPorCalidad = panelRuta === "revision" && !calidadVisible;
  const abierto = panelRuta !== null && !ocultoPorCalidad && paneles.some((p) => p.id === panelRuta) ? panelRuta : null;

  // Ajustes re-reads the modules and actions each time it opens (a change made elsewhere shows up).
  const recargarModulos = modulos.recargar;
  const enAjustes = abierto !== null && (abierto.startsWith("ajustes-") || abierto === "conexiones");
  useEffect(() => {
    if (enAjustes) recargarModulos();
  }, [enAjustes, abierto, recargarModulos]);

  const visibleFactCount = active.facts.filter(
    (f) => f.name !== "periodo_fiscal" && f.name !== "menciona_ingresos" && !modulos.hechos.has(f.name),
  ).length;
  const insignias: Insignias = {
    avisosSinLeer: avisos.sinLeer,
    accionesPendientes: modulos.pendientes,
    datosEnExpediente: visibleFactCount,
  };

  const irAConversacion = useCallback(
    (id: string) => {
      switchTo(id);
      navegar(`/c/${encodeURIComponent(id)}`);
    },
    [switchTo],
  );
  const preguntarAqui = (texto: string) => {
    navegar(`/c/${encodeURIComponent(activeId)}`);
    void consulta.submit(texto);
  };
  // From Hoy (or an area's example): the active conversation if it is still empty, a new one otherwise.
  const preguntarNuevo = (texto: string) => {
    if (active.turns.length === 0 && !consulta.busy) {
      preguntarAqui(texto);
      return;
    }
    const id = newId();
    envioPendiente.current = { id, texto };
    irAConversacion(id);
  };
  const nuevaConversacion = () => irAConversacion(newId());

  const ctx: ContextoPanel = {
    conversacionId: activeId,
    caso: {
      id: active.caseId,
      facts: active.facts,
      taxPeriod: active.taxPeriod,
      obligations: active.obligations,
    },
    ocupado: consulta.busy,
    cambiarDato: consulta.changeFact,
    guardandoDato: consulta.removingFact,
    errorCaso: consulta.caseError,
    datosDeModulos: modulos.hechos,
    aplicarCaso: consulta.applyCase,
    recargarCaso: () => {
      if (active.caseId) void getCase({ caseId: active.caseId }).then(consulta.applyCase, () => undefined);
    },
    modulos: {
      datos: modulos.datos,
      error: modulos.error,
      cambiar: modulos.cambiar,
      nombres: modulos.nombres,
      recargar: modulos.recargar,
    },
    acciones: {
      items: modulos.acciones,
      decidir: modulos.decidir,
      recargar: modulos.recargarAcciones,
    },
    avisos: {
      items: avisos.items,
      cargando: avisos.cargando,
      error: avisos.error,
      marcarLeido: avisos.marcarLeido,
      recargar: avisos.recargar,
    },
    preguntar: preguntarAqui,
    abrir: irAPanel,
    semillaSimulador:
      simulatorSeed?.conversationId === activeId ? { id: simulatorSeed.id, seed: simulatorSeed.seed } : null,
    usarEnSimulador: (seed) => {
      setSimulatorSeed((prev) => ({ id: (prev?.id ?? 0) + 1, conversationId: activeId, seed }));
      irAPanel("simulador");
    },
    semillaCalculo:
      semillaCalculo?.conversationId === activeId ? { id: semillaCalculo.id, calculadora: semillaCalculo.calculadora, cifras: semillaCalculo.cifras } : null,
    abrirConCifras: (calculadora, cifras) => {
      setSemillaCalculo((prev) => ({ id: (prev?.id ?? 0) + 1, conversationId: activeId, calculadora, cifras }));
      irAPanel(calculadora);
    },
  };

  /** An answer's «Abrir en … con estas cifras». */
  const abrirCalculadora = (accion: AccionRespuesta) => {
    if (accion.destino === "simulador") {
      ctx.usarEnSimulador({
        edits: accion.cifras,
        comunidad: accion.comunidad ?? null,
        tributacion: accion.tributacion ?? null,
        note: "Cifras de la respuesta cargadas sobre los datos de tu cuenta. Lo que cambies aquí no se guarda hasta que pulses «Guardar en mi cuenta».",
      });
    } else if (accion.destino === "planificar") irAPanel("planificar");
    else ctx.abrirConCifras(accion.destino, accion.cifras);
  };

  const calculosEnMarcha = useCalculosEnMarcha();
  const bandeja = useBandeja({
    avisos: ctx.avisos,
    acciones: ctx.acciones,
    respondiendo: consulta.busy ? { id: activeId, titulo: active.title } : null,
    calculos: calculosEnMarcha,
  });

  const conversaciones = consulta.conversations.filter((c) => c.turns.length > 0);
  const hayAvisos = paneles.some((p) => p.id === "avisos");
  const hrefAvisos = hayAvisos ? "/hoy/avisos" : null;

  // --- navigation -------------------------------------------------------------------------------------
  const destino = ruta.destino;
  const items: ItemNavegacion[] = DESTINOS.map((d) => {
    const href = hrefDestino(d.id, activeId);
    const hijos =
      d.id === "areas"
        ? AREAS_NAV.map((a) => {
            const hrefArea = rutaAHref({ destino: "areas", area: a.id, pestana: "resumen", calculadora: null });
            return {
              id: `area-${a.id}`,
              etiqueta: a.nombre,
              href: hrefArea,
              actual: ruta.destino === "areas" && ruta.area === a.id,
              alElegir: () => navegar(hrefArea),
            };
          })
        : undefined;
    const contiene = d.id === destino && hijos?.some((h) => h.actual);
    return {
      id: d.id,
      etiqueta: d.etiqueta,
      href,
      icono: d.icono,
      actual: d.id === destino && !contiene,
      contiene,
      atajo: `g ${d.atajo}`,
      contador: d.id === "hoy" ? bandeja.vistoBueno.length : undefined,
      contadorEtiqueta:
        d.id === "hoy" ? (bandeja.vistoBueno.length === 1 ? "1 espera tu visto bueno" : `${bandeja.vistoBueno.length} esperan tu visto bueno`) : undefined,
      hijos,
      alElegir: () => {
        if (d.id === "preguntar") irAConversacion(activeId);
        else navegar(href);
      },
    };
  });

  const ir = (r: Ruta) => () => navegar(r);
  const comandos: Comando[] = [
    { id: "nueva", grupo: "Acciones", etiqueta: "Nueva conversación", icono: PlusIcon, palabras: "empezar pregunta", ejecutar: nuevaConversacion },
    {
      id: "tema",
      grupo: "Acciones",
      etiqueta: theme === "dark" ? "Cambiar a tema claro" : "Cambiar a tema oscuro",
      icono: theme === "dark" ? SunIcon : MoonIcon,
      palabras: "tema oscuro claro modo",
      ejecutar: toggleTheme,
    },
    ...DESTINOS.map((d) => ({
      id: `destino-${d.id}`,
      grupo: "Ir a",
      etiqueta: d.etiqueta,
      icono: d.icono,
      palabras: d.palabras,
      ejecutar: () => (d.id === "preguntar" ? irAConversacion(activeId) : navegar(hrefDestino(d.id, activeId))),
    })),
    ...AREAS_NAV.flatMap((a) =>
      (["resumen", "datos", "ajustes"] as const).map((p) => ({
        id: `area-${a.id}-${p}`,
        grupo: "Áreas",
        etiqueta: p === "resumen" ? a.nombre : `${a.nombre} › ${NOMBRE_PESTANA[p]}`,
        icono: a.icono,
        palabras: "área",
        ejecutar: ir({ destino: "areas", area: a.id, pestana: p, calculadora: null }),
      })),
    ),
    ...paneles
      .filter((p) => p.ruta.includes("/calcular/"))
      .map((p) => ({
        id: `calcular-${p.id}`,
        grupo: "Calculadoras",
        etiqueta: p.titulo,
        descripcion: p.descripcion,
        icono: p.icono,
        palabras: `${p.etiqueta} calcular ${p.palabras ?? ""}`,
        ejecutar: () => navegar(p.ruta),
      })),
    ...TIPOS_ENCARGO.flatMap((t) => {
      const p = paneles.find((x) => x.id === t.id);
      return p
        ? [{ id: `encargo-${t.id}`, grupo: "Encargos", etiqueta: t.nombre, descripcion: t.detalle, icono: p.icono, palabras: `encargo ${p.etiqueta} ${p.palabras ?? ""}`, ejecutar: () => navegar(p.ruta) }]
        : [];
    }),
    ...paneles
      .filter((p) => p.ruta.startsWith("/tu/") && (p.id !== "revision" || calidadVisible))
      .map((p) => {
        const sub = p.ruta.split("/")[3] as keyof typeof NOMBRE_LO_QUE_SE | undefined;
        const seccion = p.ruta.split("/")[2] as keyof typeof NOMBRE_SECCION_TU;
        return {
          id: `tu-${p.id}`,
          grupo: "Tú",
          etiqueta: sub ? `Lo que sé de ti › ${NOMBRE_LO_QUE_SE[sub]}` : NOMBRE_SECCION_TU[seccion],
          icono: p.icono,
          palabras: `${p.titulo} ${p.palabras ?? ""}`,
          ejecutar: () => navegar(p.ruta),
        };
      }),
    ...(hrefAvisos
      ? [{ id: "avisos", grupo: "Hoy", etiqueta: "Todos los avisos", icono: DESTINOS[0]!.icono, palabras: "avisos notificaciones plazos", ejecutar: () => navegar(hrefAvisos) }]
      : []),
    ...conversaciones.map((c) => ({
      id: `consulta-${c.id}`,
      grupo: "Conversaciones",
      etiqueta: c.title,
      icono: CommentDiscussionIcon,
      ejecutar: () => irAConversacion(c.id),
    })),
  ];
  const atajos = DESTINOS.map((d) => ({ letra: d.atajo, ir: () => (d.id === "preguntar" ? irAConversacion(activeId) : navegar(hrefDestino(d.id, activeId))) }));

  const lista = (alElegir?: () => void) => (
    <ListaConsultas
      conversations={conversaciones}
      activeId={activeId}
      enConversacion={destino === "preguntar"}
      onSelect={(id) => {
        alElegir?.();
        irAConversacion(id);
      }}
      onDelete={consulta.remove}
      onNewConsultation={() => {
        alElegir?.();
        nuevaConversacion();
      }}
    />
  );

  const enConversacion = destino === "preguntar";
  const vacia = active.turns.length === 0 && !consulta.busy;
  const titulo = tituloDeRuta(ruta, active.turns.length > 0 ? active.title : "Conversación nueva");

  useEffect(() => {
    document.title = `${titulo} · Cerebro`;
  }, [titulo]);

  // «Saltar a la caja de mensajes»: straight to the question box (on Hoy or in the conversation, where it is shown).
  const saltarALaConsulta = (e: { preventDefault: () => void }) => {
    e.preventDefault();
    requestAnimationFrame(() => document.getElementById("consulta")?.focus());
  };

  const caja = (
    <Composer
      key={`${activeId}-${consulta.composerSeed.id}`}
      initialValue={consulta.composerSeed.text}
      onSubmit={(text) => (enConversacion ? void consulta.submit(text) : preguntarNuevo(text))}
      onStop={() => consulta.stop()}
      alEscribir={precargarHilo}
      busy={consulta.busy}
      adjuntar={{ caso: consulta.asegurarCaso, onApply: (nombre, valor, origen, caseId) => consulta.changeFact(nombre, valor, origen, caseId) }}
    />
  );
  const portada = (saludo: boolean) => (
    <Portada
      saludo={saludo}
      onPick={saludo ? (pregunta) => void consulta.submit(pregunta) : preguntarNuevo}
      onAbrir={irAPanel}
      onIrAAreas={() => navegar("/areas")}
      paneles={paneles}
      modulos={modulos.datos?.modulos ?? null}
    />
  );

  return (
    <div className="flex min-h-dvh flex-col">
      {/* Only where the question box is (Hoy and the conversation): elsewhere the link would point at nothing. */}
      {(destino === "hoy" || destino === "preguntar") && (
        <a href="#consulta" className="saltar-enlace" onClick={saltarALaConsulta}>
          Saltar a la caja de mensajes
        </a>
      )}
      <CabeceraGlobal
        titulo={titulo}
        theme={theme}
        onToggleTheme={toggleTheme}
        comandos={comandos}
        atajos={atajos}
        avisos={hrefAvisos ? { abrir: () => navegar(hrefAvisos), sinLeer: avisos.sinLeer } : null}
        onAbrirConsultas={() => setMenuOpen(true)}
        account={account ? { ...account, onOpenPrivacy: () => navegar("/tu/privacidad") } : undefined}
      />
      <AvisoInstalar />
      <PageLayout containerWidth="xlarge" padding="normal" columnGap="normal" className="flex-1">
        <PageLayout.Pane position="start" width="medium" sticky hidden={{ narrow: true }} aria-label="Navegación" divider="none">
          <div className="flex flex-col gap-6">
            <NavegacionLateral aria-label="Destinos" items={items} />
            <div className="border-t border-border-muted pt-4">{lista()}</div>
          </div>
        </PageLayout.Pane>
        <PageLayout.Content as="main" width="large">
          <div id="contenido" tabIndex={-1} className="outline-none" />
          {destino === "hoy" && (
            <Hoy
              bandeja={bandeja}
              nombresModulos={modulos.nombres}
              caja={caja}
              vacio={portada(false)}
              ocupado={consulta.busy}
              onDecidir={modulos.decidir}
              onMarcarLeido={avisos.marcarLeido}
              onPreguntar={preguntarNuevo}
              onAbrirConversacion={irAConversacion}
              hrefAvisos={hrefAvisos}
            />
          )}
          {ruta.destino === "areas" && (
            <Areas
              ruta={ruta}
              paneles={paneles}
              modulos={modulos.datos?.modulos ?? null}
              avisos={avisos.items}
              acciones={modulos.acciones}
              onPreguntar={preguntarNuevo}
              onIr={navegar}
            />
          )}
          {ruta.destino === "encargos" && <Encargos ruta={ruta} paneles={paneles} onIr={navegar} />}
          {ruta.destino === "tu" && (
            <Tu
              ruta={ruta}
              paneles={paneles}
              insignias={insignias}
              conCuenta={account !== undefined}
              calidadVisible={calidadVisible}
              onMostrarCalidad={() => setCalidadVisible(true)}
              onAbrirPrivacidad={() => navegar("/tu/privacidad")}
              onIr={navegar}
            />
          )}
          {/* Always mounted: a panel left keeps what was typed in it. */}
          <div className={abierto !== null && destino !== "hoy" ? "mt-4" : undefined}>
            <PanelHost
              zona="pagina"
              paneles={paneles}
              abierto={destino === "hoy" || destino === "preguntar" ? null : abierto}
              ctx={ctx}
              onClose={() => navegar(hrefDestino(destino, activeId))}
            />
          </div>
          {ruta.destino === "tu" && ruta.seccion !== "calidad" && paneles.some((p) => p.id === "revision") && <EnlaceCalidad />}
          {/* The conversation stays mounted while the user is elsewhere (its scroll and what it shows survive). */}
          <div hidden={!enConversacion} className="flex flex-col gap-4">
            {vacia ? (
              enConversacion && portada(true)
            ) : (
              <>
                {/* The level between the page's h1 (the breadcrumb) and each comment's h3. */}
                <h2 className="sr-only">Conversación</h2>
                <Suspense fallback={<CargandoTexto lineas={3} etiqueta="Cargando la conversación" />}>
                  <Hilo
                    active={active}
                    turno={consulta.turno}
                    busy={consulta.busy}
                    highlightedId={consulta.highlightedId}
                    onSubmit={(text, replaceTurnId) => void consulta.submit(text, replaceTurnId)}
                    onCite={consulta.handleCite}
                    lastTurnRef={consulta.lastTurnRef}
                    bottomRef={consulta.bottomRef}
                    onAbrirCalculadora={abrirCalculadora}
                  />
                </Suspense>
              </>
            )}
            {enConversacion && (
              <div
                className={`sticky z-[1] -mx-2 flex flex-col gap-2 bg-canvas-default px-2 pb-[max(env(safe-area-inset-bottom),16px)] pt-2 ${vacia ? "" : "md:ml-14"}`}
                style={{ bottom: "var(--alto-barra-inferior, 0px)" }}
              >
                {bandeja.vistoBueno.length > 0 && (
                  <Flash variant="warning" role="status">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span>
                        {bandeja.vistoBueno.length === 1
                          ? "Una cosa espera tu visto bueno."
                          : `${bandeja.vistoBueno.length} cosas esperan tu visto bueno.`}{" "}
                        No hago nada hasta que lo apruebes.
                      </span>
                      <Button size="small" onClick={() => navegar("/hoy")}>
                        Ver en Hoy
                      </Button>
                    </div>
                  </Flash>
                )}
                {caja}
              </div>
            )}
          </div>
        </PageLayout.Content>
      </PageLayout>
      <HuecoBarraInferior />
      <BarraInferior aria-label="Destinos" items={items} />
      {menuOpen && (
        <Suspense fallback={null}>
          <Dialog title="Conversaciones" position="left" width="medium" onClose={() => setMenuOpen(false)}>
            {lista(() => setMenuOpen(false))}
          </Dialog>
        </Suspense>
      )}
      <PanelHost zona="superpuesto" paneles={paneles} abierto={destino === "hoy" ? abierto : null} ctx={ctx} onClose={() => volver("/hoy")} />
    </div>
  );
}
