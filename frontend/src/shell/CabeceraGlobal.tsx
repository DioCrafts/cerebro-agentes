// The shell's global header (ui/CabeceraApp): menu with the conversations (phone), mark, "Cerebro / where you are"
// (the page's h1), the command palette (/ or Ctrl/⌘+K), install, theme, notices and account. The destinations are
// not here: they are the sidebar on a computer and the bottom bar on a phone (Asesor). The `g` shortcuts live here
// with the palette's: `g` then a letter goes to a destination, as on GitHub.

import { Suspense, lazy, useEffect, useRef, useState } from "react";

import { enModoApp, instalar, usePwa } from "../lib/pwa";
import type { Theme } from "../lib/theme";
import type { Comando } from "../ui";
import {
  ActionList,
  ActionMenu,
  BotonCabecera,
  BotonComandos,
  CabeceraApp,
  IconButton,
  Iniciales,
  Migas,
  SeparadorCabecera,
  VisuallyHidden,
} from "../ui";
import { BellIcon, DesktopDownloadIcon, MoonIcon, ShieldLockIcon, SignOutIcon, SunIcon, ThreeBarsIcon } from "../ui/iconos";
import { Monogram } from "../components/Brand";
import type { AccountControls } from "./Asesor";

// The palette (/ or Ctrl+K) is out of the first load: it downloads the first time it opens.
const PaletaComandos = lazy(() => import("../ui/PaletaComandos").then((m) => ({ default: m.PaletaComandos })));

/** How long after `g` the second key still counts. */
const ESPERA_ATAJO_MS = 1500;

interface CabeceraGlobalProps {
  /** Where the user is (the part after «Cerebro /»), or nothing. */
  titulo?: string;
  theme: Theme;
  onToggleTheme: () => void;
  /** Every command of the palette. */
  comandos: Comando[];
  /** `g` + letter → run. */
  atajos: { letra: string; ir: () => void }[];
  /** The notices' sheet, when offered, and how many are unread. */
  avisos: { abrir: () => void; sinLeer: number } | null;
  onAbrirConsultas: () => void;
  account?: AccountControls;
}

function escribiendo(objetivo: EventTarget | null): boolean {
  const el = objetivo as HTMLElement | null;
  return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
}

export function CabeceraGlobal({ titulo, theme, onToggleTheme, comandos, atajos, avisos, onAbrirConsultas, account }: CabeceraGlobalProps) {
  const [paleta, setPaleta] = useState(false);
  const { instalable } = usePwa();
  const disparadorPaleta = useRef<HTMLElement | null>(null);
  const atajosRef = useRef(atajos);
  useEffect(() => {
    atajosRef.current = atajos;
  }, [atajos]);

  // «/» (outside a text box) and Ctrl/⌘+K open the palette, as on GitHub; «g» and a letter go to a destination.
  useEffect(() => {
    let gPulsada = 0;
    const atajo = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey);
      const sinModificador = !e.metaKey && !e.ctrlKey && !e.altKey;
      if (k || (e.key === "/" && sinModificador && !escribiendo(e.target))) {
        e.preventDefault();
        disparadorPaleta.current = document.activeElement as HTMLElement | null;
        setPaleta(true);
        return;
      }
      if (!sinModificador || escribiendo(e.target) || document.querySelector('[role="dialog"][aria-modal="true"]')) return;
      const letra = e.key.toLowerCase();
      if (gPulsada && Date.now() - gPulsada < ESPERA_ATAJO_MS) {
        gPulsada = 0;
        const destino = atajosRef.current.find((a) => a.letra === letra);
        if (destino) {
          e.preventDefault();
          destino.ir();
        }
        return;
      }
      gPulsada = letra === "g" && !e.shiftKey ? Date.now() : 0;
    };
    document.addEventListener("keydown", atajo);
    return () => document.removeEventListener("keydown", atajo);
  }, []);

  return (
    <>
      <CabeceraApp
        saltarA="contenido"
        inicio={
          <span className="md:hidden">
            <IconButton icon={ThreeBarsIcon} aria-label="Abrir las conversaciones" variant="invisible" onClick={onAbrirConsultas} />
          </span>
        }
        marca={<Monogram size={32} />}
        contexto={<Migas raiz="Cerebro" actual={titulo} />}
        busqueda={
          <BotonComandos
            texto="Buscar o ir a…"
            onClick={() => {
              disparadorPaleta.current = document.activeElement as HTMLElement | null;
              setPaleta(true);
            }}
          />
        }
        acciones={
          <>
            <SeparadorCabecera />
            {/* The browser's install prompt arrives after the first paint: a button here appears without
                moving the page (a banner above the content would). */}
            {instalable && !enModoApp() && (
              <BotonCabecera icono={DesktopDownloadIcon} etiqueta="Instalar la aplicación" onClick={() => void instalar()} />
            )}
            <BotonCabecera
              icono={theme === "dark" ? SunIcon : MoonIcon}
              etiqueta={theme === "dark" ? "Cambiar a tema claro" : "Cambiar a tema oscuro"}
              onClick={onToggleTheme}
            />
            {avisos && (
              <BotonCabecera
                icono={BellIcon}
                etiqueta={avisos.sinLeer > 0 ? `Avisos: ${avisos.sinLeer} sin leer` : "Avisos"}
                punto={avisos.sinLeer > 0}
                onClick={avisos.abrir}
              />
            )}
            {account && <MenuCuenta account={account} />}
          </>
        }
      />
      {paleta && (
        <Suspense fallback={null}>
          <PaletaComandos open onClose={() => setPaleta(false)} comandos={comandos} returnFocusRef={disparadorPaleta} />
        </Suspense>
      )}
    </>
  );
}

function MenuCuenta({ account }: { account: AccountControls }) {
  return (
    <ActionMenu>
      <ActionMenu.Anchor>
        {/* Named by its (hidden) text, not aria-label: the initials it shows are decoration (WCAG 2.5.3). */}
        <button type="button" className="flex rounded-full focus-visible:outline-2 focus-visible:outline-offset-2">
          <Iniciales texto={account.email} tamano={32} />
          <VisuallyHidden>{`Tu cuenta (${account.email})`}</VisuallyHidden>
        </button>
      </ActionMenu.Anchor>
      <ActionMenu.Overlay width="medium">
        <p className="m-0 border-b border-border-muted px-4 py-3 text-xs text-fg-muted">
          Sesión iniciada como <strong className="block truncate text-fg-default">{account.email}</strong>
        </p>
        <ActionList>
          <ActionList.Item onSelect={account.onOpenPrivacy}>
            <ActionList.LeadingVisual>
              <ShieldLockIcon />
            </ActionList.LeadingVisual>
            Privacidad y cuenta
          </ActionList.Item>
          <ActionList.Divider />
          <ActionList.Item variant="danger" onSelect={account.onLogout}>
            <ActionList.LeadingVisual>
              <SignOutIcon />
            </ActionList.LeadingVisual>
            Cerrar sesión
          </ActionList.Item>
        </ActionList>
      </ActionMenu.Overlay>
    </ActionMenu>
  );
}
