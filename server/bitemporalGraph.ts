// Pillar 2: Point-in-Time Bitemporal Legal Knowledge Graph (replaces legacy flat server/corpus.ts)
// Models two explicit temporal axes:
//   1. fecha_hecho_imponible (tax accrual / transaction date, e.g. "2023-12-31" vs "2025-12-31")
//   2. fecha_conocimiento (publication, consolidation, or TEAC/Tribunal Supremo ruling date)
// And typed edges: modifica_a | deroga_a | interpreta_art | excepciona_a | anula_criterio | incompatible_con

import { buildContextualHeader } from "./provenance.ts";

export type TipoRelacionBitemporal =
  | "modifica_a"
  | "deroga_a"
  | "interpreta_art"
  | "excepciona_a"
  | "anula_criterio"
  | "incompatible_con";

export type OrganoNormativo = "BOE" | "DGT" | "TEAC" | "Tribunal Supremo" | "BOCM";

export interface BitemporalLegalNode {
  node_id: string;
  fragment_id: string;
  boe_id: string;
  title: string;
  locator: string;
  authority: string;
  organo: OrganoNormativo;
  source_type: "ley" | "real_decreto" | "reglamento" | "orden" | "ley_autonomica" | "jurisprudencia_sts" | "criterio_admin";
  binding: boolean;
  hecho_desde: string; // YYYY-MM-DD inclusive
  hecho_hasta: string | null; // YYYY-MM-DD inclusive, null = vigente
  publicado_el: string; // YYYY-MM-DD
  anulado_desde: string | null; // YYYY-MM-DD if overruled by STS/TEAC or repealed
  ambito: "Estatal" | "Autonómico";
  contextual_header: string;
  keywords: string[];
  snippet: string;
  url?: string;
}

export interface BitemporalEdge {
  edge_id: string;
  origen_id: string;
  destino_id: string;
  relacion: TipoRelacionBitemporal;
  fecha_efecto: string;
  resumen: string;
}

export interface AlertaDoctrinalBitemporal {
  nodo_criterio_id: string;
  sentencia_id: string;
  organo_emisor: OrganoNormativo;
  fecha_sentencia: string;
  resumen: string;
}

export interface ResultadoGrafoBitemporal {
  fecha_hecho_imponible: string;
  fecha_conocimiento: string;
  nodos_vigentes: BitemporalLegalNode[];
  nodos_historicos_descartados: Array<{ node_id: string; title: string; locator: string; motivo_exclusion: string }>;
  aristas_aplicadas: BitemporalEdge[];
  alertas_doctrinales: AlertaDoctrinalBitemporal[];
}

export const NODOS_GRAFO_BITEMPORAL: BitemporalLegalNode[] = [
  // --- Art. 96 LIRPF: Historical 2023 vs Current 2024+ ---
  {
    node_id: "lirpf_art96_2023",
    fragment_id: "F1H",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006 del IRPF (Redacción ejercicio 2023)",
    locator: "Artículo 96.3 · Obligación de declarar (límite 15.000 € dos pagadores)",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2023-01-01",
    hecho_hasta: "2023-12-31",
    publicado_el: "2022-12-24",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Título X"],
      articulo: "Art. 96",
      vigenteDesde: "2023-01-01",
      vigenteHasta: "2023-12-31",
      ambito: "Estatal",
    }),
    keywords: ["declarar", "obligacion", "obligado", "renta", "pagador", "pagadores", "22000", "15000", "trabajo", "subrogacion"],
    snippet:
      "En el ejercicio 2023 el límite excluyente de la obligación de declarar con más de un pagador (cuando el segundo y restantes superan 1.500 €) era de 15.000 euros anuales (22.000 € con un único pagador o subrogación empresarial del art. 44 ET).",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a96",
  },
  {
    node_id: "lirpf_art96_2024_vigente",
    fragment_id: "F1",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006, de 28 de noviembre, del IRPF",
    locator: "Artículo 96 · Obligación de declarar (límite 15.876 € dos pagadores)",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764 · mod. RDL 4/2024)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2024-01-01",
    hecho_hasta: null,
    publicado_el: "2024-06-27",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Título X"],
      articulo: "Art. 96",
      vigenteDesde: "2024-01-01",
      ambito: "Estatal",
    }),
    keywords: ["declarar", "obligacion", "obligado", "renta", "pagador", "pagadores", "22000", "15876", "salario", "sueldo", "trabajo", "subrogacion"],
    snippet:
      "No tendrán que declarar los contribuyentes con rendimientos íntegros del trabajo hasta 22.000 euros anuales de un solo pagador (o varios si media subrogación empresarial del art. 44 ET con mantenimiento de retención), o hasta 15.876 euros anuales con más de un pagador cuando el segundo y restantes superen 1.500 euros.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a96",
  },

  // --- Art. 20 LIRPF: Historical 2023 vs Current RDL 4/2024 ---
  {
    node_id: "lirpf_art20_2023",
    fragment_id: "F2H",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006 del IRPF (Redacción LPGE 2023)",
    locator: "Artículo 20 · Reducción por rendimientos del trabajo (máx. 6.498 €)",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2023-01-01",
    hecho_hasta: "2023-12-31",
    publicado_el: "2022-12-24",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Título III", "Capítulo II"],
      articulo: "Art. 20",
      vigenteDesde: "2023-01-01",
      vigenteHasta: "2023-12-31",
      ambito: "Estatal",
    }),
    keywords: ["reduccion", "trabajo", "6498", "6500", "19747", "otras", "rentas", "precipicio", "articulo 20"],
    snippet:
      "En el ejercicio 2023 la reducción máxima por obtención de rendimientos del trabajo era de 6.498 euros anuales para rendimientos netos iguales o inferiores a 14.047,50 euros, extinguiéndose en 19.747,50 euros o cuando las rentas distintas del trabajo superaban 6.500 euros.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a20",
  },
  {
    node_id: "lirpf_art20_2024_vigente",
    fragment_id: "F2",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006 del IRPF (Redacción RDL 4/2024)",
    locator: "Artículo 20 · Reducción por rendimientos del trabajo (máx. 7.302 €)",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764 · RDL 4/2024)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2024-01-01",
    hecho_hasta: null,
    publicado_el: "2024-06-27",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Título III", "Capítulo II"],
      articulo: "Art. 20",
      vigenteDesde: "2024-01-01",
      ambito: "Estatal",
    }),
    keywords: ["reduccion", "trabajo", "7302", "6500", "19747", "otras", "rentas", "precipicio", "articulo 20", "sueldo", "salario"],
    snippet:
      "Los contribuyentes con rendimientos netos del trabajo inferiores a 19.747,50 euros siempre que no tengan rentas, excluidas las exentas, distintas de las del trabajo superiores a 6.500 euros, minorarán el rendimiento neto del trabajo hasta en 7.302 euros anuales (hasta 14.852 €).",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a20",
  },

  // --- Arts. 51-52 LIRPF: Planes de pensiones ---
  {
    node_id: "lirpf_arts51_52_vigente",
    fragment_id: "F3",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006, de 28 de noviembre, del IRPF",
    locator: "Artículos 51 y 52 · Límites de reducción por sistemas de previsión social",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2023-01-01",
    hecho_hasta: null,
    publicado_el: "2022-12-24",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Título IV", "Capítulo I"],
      articulo: "Arts. 51-52",
      vigenteDesde: "2023-01-01",
      ambito: "Estatal",
    }),
    keywords: ["pensiones", "plan", "aportacion", "1500", "8500", "reduccion", "prevision", "ahorro", "optimizar", "empleo"],
    snippet:
      "El límite máximo conjunto de reducción por aportaciones individuales a sistemas de previsión social es la menor de: el 30 % de la suma de los rendimientos netos del trabajo y de actividades económicas, o 1.500 euros anuales, ampliable hasta 8.500 euros adicionales por contribuciones empresariales y aportaciones del trabajador al mismo instrumento de empleo.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a52",
  },

  // --- Arts. 109-111 RIRPF: Modelo 130 ---
  {
    node_id: "rirpf_arts109_111_vigente",
    fragment_id: "F4",
    boe_id: "BOE-A-2007-6820",
    title: "Real Decreto 439/2007 · Reglamento del IRPF (RIRPF)",
    locator: "Artículos 109 a 111 · Pagos fraccionados (Modelo 130) y exención del 70 %",
    authority: "Boletín Oficial del Estado (BOE-A-2007-6820)",
    organo: "BOE",
    source_type: "reglamento",
    binding: true,
    hecho_desde: "2015-01-01",
    hecho_hasta: null,
    publicado_el: "2015-07-11",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "RD 439/2007 RIRPF",
      jerarquia: ["Título VII", "Capítulo III"],
      articulo: "Arts. 109-111",
      vigenteDesde: "2015-01-01",
      ambito: "Estatal",
    }),
    keywords: ["130", "autonomo", "autonomos", "trimestral", "fraccionado", "retencion", "70", "profesional", "actividad", "plazo"],
    snippet:
      "En estimación directa el pago fraccionado trimestral (Modelo 130) es el 20 % del rendimiento neto acumulado desde el 1 de enero menos pagos previos y retenciones. Los profesionales están exentos de presentar el Modelo 130 si en el año natural anterior al menos el 70 % de los ingresos de la actividad fueron objeto de retención o ingreso a cuenta (art. 109.2 RIRPF).",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2007-6820#a109",
  },

  // --- LIVA Modelo 303 & Prorrata arts. 90, 99, 102-106, 115 ---
  {
    node_id: "liva_arts90_99_104_115",
    fragment_id: "F5",
    boe_id: "BOE-A-1992-28740",
    title: "Ley 37/1992, de 28 de diciembre, del Impuesto sobre el Valor Añadido",
    locator: "Arts. 90, 99, 102-106 y 115 · Modelo 303 y regla de prorrata",
    authority: "Boletín Oficial del Estado (BOE-A-1992-28740)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2015-01-01",
    hecho_hasta: null,
    publicado_el: "2014-11-28",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 37/1992 LIVA",
      jerarquia: ["Título VIII"],
      articulo: "Arts. 90, 99, 104 y 115",
      vigenteDesde: "2015-01-01",
      ambito: "Estatal",
    }),
    keywords: ["303", "iva", "trimestral", "devengado", "soportado", "compensar", "devolucion", "21", "prorrata", "autonomo"],
    snippet:
      "El tipo general de IVA es el 21 % (10 % reducido, 4 % superreducido). En actividades mixtas con operaciones exentas sin derecho a deducción se aplica prorrata general redondeada a la unidad superior (art. 104.dos.2.º LIVA) o especial obligatoria si excede en más de un 10 % (art. 103.dos.2.º). En régimen general la devolución del saldo anual se solicita en el 4T (art. 115.uno LIVA).",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-1992-28740#a99",
  },

  // --- DT 18.ª Vivienda habitual pre-2013 + AEAT Criterion + STS 782/2024 Override ---
  {
    node_id: "lirpf_dt18_vigente",
    fragment_id: "F6",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006 del IRPF · Disposición transitoria decimoctava",
    locator: "DT 18.ª · Deducción por inversión en vivienda habitual (pre-2013)",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2013-01-01",
    hecho_hasta: null,
    publicado_el: "2012-12-28",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Disposiciones transitorias"],
      articulo: "DT 18.ª",
      vigenteDesde: "2013-01-01",
      ambito: "Estatal",
    }),
    keywords: ["hipoteca", "vivienda", "deduccion", "2013", "9040", "15", "amortizar", "habitual", "complementaria", "transitorio"],
    snippet:
      "Podrán aplicar la deducción por inversión en vivienda habitual (15 % sobre una base máxima anual de 9.040 euros entre cuotas, intereses y amortizaciones anticipadas: hasta 1.356 €/año) quienes adquirieron su vivienda habitual antes del 1 de enero de 2013.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#dtdecimoctava",
  },
  {
    node_id: "aeat_criterio_dt18_estricto",
    fragment_id: "F6C",
    boe_id: "AEAT-INFORMA-DT18",
    title: "Criterio administrativo AEAT / DGT sobre DT 18.ª.3 LIRPF",
    locator: "Requisito formal de deducción practicada en autoliquidación ≤ 2012",
    authority: "AEAT / Dirección General de Tributos",
    organo: "DGT",
    source_type: "criterio_admin",
    binding: true,
    hecho_desde: "2013-01-01",
    hecho_hasta: null,
    publicado_el: "2013-04-10",
    anulado_desde: "2024-02-15",
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Doctrina DGT DT 18.ª LIRPF",
      articulo: "DT 18.ª.3",
      vigenteDesde: "2013-04-10",
      vigenteHasta: "2024-02-15",
      ambito: "Estatal",
    }),
    keywords: ["hipoteca", "vivienda", "deduccion", "2013", "2012", "obligado", "criterio", "aeat", "complementaria"],
    snippet:
      "Criterio administrativo histórico AEAT: denegaba automáticamente el régimen transitorio DT 18.ª a quien compró antes de 2013 pero no presentó declaración consignando la deducción antes de 2013 por no estar obligado a declarar o por cuota cero.",
  },
  {
    node_id: "sts_782_2024_dt18",
    fragment_id: "F6S",
    boe_id: "STS-782-2024",
    title: "Sentencia del Tribunal Supremo (Sala de lo Contencioso) sobre DT 18.ª LIRPF",
    locator: "STS 2024 · Casación sobre derecho a deducción vivienda pre-2013 sin declaración previa",
    authority: "Tribunal Supremo · Jurisprudencia casacional (STS-782-2024)",
    organo: "Tribunal Supremo",
    source_type: "jurisprudencia_sts",
    binding: true,
    hecho_desde: "2013-01-01",
    hecho_hasta: null,
    publicado_el: "2024-02-15",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Jurisprudencia STS sobre DT 18.ª LIRPF",
      articulo: "DT 18.ª.3",
      vigenteDesde: "2024-02-15",
      ambito: "Estatal",
    }),
    keywords: ["hipoteca", "vivienda", "deduccion", "2013", "supremo", "sts", "criterio", "complementaria", "rectificacion"],
    snippet:
      "El Tribunal Supremo anula y matiza la interpretación restrictiva de la AEAT sobre la DT 18.ª.3 LIRPF: no cabe privar del régimen transitorio a quien adquirió su vivienda habitual antes de 2013 y no practicó la deducción en ejercicios ≤ 2012 por no estar obligado a declarar o por error involuntario sin perjuicio para la Hacienda Pública.",
  },

  // --- Art. 49, Art. 33.5.f, Art. 38, Art. 29 LIRPF & Art. 191 LGT (Red-Team & Inspector rules) ---
  {
    node_id: "lirpf_arts33_38_49_vigente",
    fragment_id: "F7",
    boe_id: "BOE-A-2006-20764",
    title: "Ley 35/2006 del IRPF · Ganancias patrimoniales, reinversión y compensación",
    locator: "Arts. 33.5.f), 38.1 y 49.1.b) · Regla anti-aplicación (2 meses), reinversión (2 años) y límite 25 %",
    authority: "Boletín Oficial del Estado (BOE-A-2006-20764)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2018-01-01",
    hecho_hasta: null,
    publicado_el: "2018-07-05",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 35/2006 IRPF",
      jerarquia: ["Título III"],
      articulo: "Arts. 33.5.f, 38 y 49",
      vigenteDesde: "2018-01-01",
      ambito: "Estatal",
    }),
    keywords: ["perdidas", "ganancias", "compensar", "49", "25", "acciones", "homogeneos", "dos meses", "reinversion", "vivienda", "ahorro"],
    snippet:
      "Las pérdidas patrimoniales del ahorro compensan ganancias del ejercicio y hasta el 25 % del saldo positivo de rendimientos del capital mobiliario, arrastrándose el exceso 4 años (art. 49.1.b LIRPF). No se integran las pérdidas si se recompran valores homogéneos cotizados en los 2 meses anteriores o posteriores (art. 33.5.f). La exención por reinversión en vivienda habitual exige reinvertir el importe obtenido en un plazo máximo de 2 años (art. 38.1 LIRPF y art. 41 RIRPF).",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2006-20764#a49",
  },
  {
    node_id: "lgt_art191_lirpf_art29_inspeccion",
    fragment_id: "F8",
    boe_id: "BOE-A-2003-23186",
    title: "Ley 58/2003 General Tributaria (art. 191) y LIRPF (art. 29 / art. 30 RIRPF)",
    locator: "Art. 191 LGT y Art. 29 LIRPF · Régimen sancionador y afectación exclusiva de bienes",
    authority: "Boletín Oficial del Estado (BOE-A-2003-23186 / BOE-A-2006-20764)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2004-07-01",
    hecho_hasta: null,
    publicado_el: "2003-12-18",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 58/2003 LGT / Ley 35/2006 IRPF",
      jerarquia: ["Título IV Potestad Sancionadora"],
      articulo: "Art. 191 LGT y Art. 29 LIRPF",
      vigenteDesde: "2004-07-01",
      ambito: "Estatal",
    }),
    keywords: ["sancion", "inspeccion", "hacienda", "multa", "191", "afectacion", "vehiculo", "coche", "suministros", "deducible", "riesgo"],
    snippet:
      "Dejar de ingresar deuda tributaria constituye infracción del art. 191 LGT (sanción del 50 % al 150 % de la base de la sanción). En actividades económicas, los elementos patrimoniales divisibles solo son deducibles en la parte afecta y los indivisibles —en especial vehículos turismos salvo agentes comerciales o transporte, art. 22 RIRPF— exigen afectación exclusiva (art. 29 LIRPF); los suministros de vivienda afecta deducen el 30 % sobre la proporción de metros cuadrados (art. 30.2.5.ª.b RIRPF).",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2003-23186#a191",
  },

  // --- Ley 5/2019 LCCI Hipoteca, RD 897/2017 Bono Social, DL 1/2010 Madrid Alquiler, RD 1553/2005 DNI ---
  {
    node_id: "lcci_art23_vigente",
    fragment_id: "F9",
    boe_id: "BOE-A-2019-3814",
    title: "Ley 5/2019, reguladora de los contratos de crédito inmobiliario",
    locator: "Artículo 23 · Reembolso anticipado y límites de comisión",
    authority: "Boletín Oficial del Estado (BOE-A-2019-3814)",
    organo: "BOE",
    source_type: "ley",
    binding: true,
    hecho_desde: "2019-06-16",
    hecho_hasta: null,
    publicado_el: "2019-03-16",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "Ley 5/2019 LCCI",
      jerarquia: ["Capítulo II"],
      articulo: "Art. 23",
      vigenteDesde: "2019-06-16",
      ambito: "Estatal",
    }),
    keywords: ["hipoteca", "amortizar", "comision", "plazo", "cuota", "euribor", "fija", "variable", "fein"],
    snippet:
      "El prestatario podrá reembolsar total o parcialmente el préstamo en cualquier momento. La comisión máxima por pérdida financiera no podrá superar en préstamos variables el 0,25 % (3 primeros años) o el 0,15 % (5 primeros años), y en préstamos a tipo fijo el 2 % en los 10 primeros años y el 1,5 % después.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2019-3814#a23",
  },
  {
    node_id: "rd_897_2017_bono_social",
    fragment_id: "F10",
    boe_id: "BOE-A-2017-11505",
    title: "Real Decreto 897/2017 · Bono Social Eléctrico y PVPC 2.0TD",
    locator: "Artículos 3 a 6 · Consumidor vulnerable y umbrales IPREM",
    authority: "Boletín Oficial del Estado (BOE-A-2017-11505)",
    organo: "BOE",
    source_type: "real_decreto",
    binding: true,
    hecho_desde: "2017-10-08",
    hecho_hasta: null,
    publicado_el: "2017-10-07",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "RD 897/2017 Bono Social",
      jerarquia: ["Capítulo II"],
      articulo: "Arts. 3-6",
      vigenteDesde: "2017-10-08",
      ambito: "Estatal",
    }),
    keywords: ["luz", "electricidad", "factura", "pvpc", "bono", "social", "potencia", "tarifa", "iprem", "energia", "cnmc", "qr"],
    snippet:
      "El bono social eléctrico se aplica sobre el PVPC (tarifa 2.0TD con potencia contratada ≤ 10 kW en vivienda habitual) cuando la renta de la unidad de convivencia no supera los umbrales referenciados al IPREM de 14 pagas (1,5 × IPREM general, incrementado por menores, discapacidad o familia numerosa) o se percibe el Ingreso Mínimo Vital.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2017-11505#a3",
  },
  {
    node_id: "cam_dl1_2010_art8_alquiler",
    fragment_id: "F11",
    boe_id: "BOE-A-2011-825",
    title: "Decreto Legislativo 1/2010 de la Comunidad de Madrid · Tributos Cedidos",
    locator: "Artículo 8 · Deducción autonómica por arrendamiento de vivienda habitual",
    authority: "BOCM / BOE (BOE-A-2011-825)",
    organo: "BOCM",
    source_type: "ley_autonomica",
    binding: true,
    hecho_desde: "2024-01-01",
    hecho_hasta: null,
    publicado_el: "2023-12-28",
    anulado_desde: null,
    ambito: "Autonómico",
    contextual_header: buildContextualHeader({
      norma: "DL 1/2010 Madrid Tributos Cedidos",
      jerarquia: ["Título I", "Capítulo II"],
      articulo: "Art. 8",
      vigenteDesde: "2024-01-01",
      ambito: "Autonómico",
    }),
    keywords: ["alquiler", "arrendamiento", "madrid", "autonomica", "jovenes", "deduccion", "vivienda", "26414"],
    snippet:
      "En la Comunidad de Madrid los menores de 40 años deducen el 30 % del alquiler de su vivienda habitual (máximo 1.237,20 €/año) siempre que la suma de bases imponibles general y del ahorro no supere 26.414,22 € en tributación individual (37.322,20 € en conjunta) y el alquiler supere el 20 % de dicha base.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2011-825#a8",
  },
  {
    node_id: "rd_1553_2005_dni",
    fragment_id: "F12",
    boe_id: "BOE-A-2005-21163",
    title: "Real Decreto 1553/2005 · Expedición del Documento Nacional de Identidad",
    locator: "Artículo 6 · Validez del DNI y renovación en los últimos 180 días",
    authority: "Boletín Oficial del Estado (BOE-A-2005-21163)",
    organo: "BOE",
    source_type: "real_decreto",
    binding: true,
    hecho_desde: "2015-10-02",
    hecho_hasta: null,
    publicado_el: "2005-12-24",
    anulado_desde: null,
    ambito: "Estatal",
    contextual_header: buildContextualHeader({
      norma: "RD 1553/2005 DNI",
      jerarquia: ["Capítulo II"],
      articulo: "Art. 6",
      vigenteDesde: "2015-10-02",
      ambito: "Estatal",
    }),
    keywords: ["dni", "pasaporte", "caduca", "caducidad", "renovar", "renovacion", "itv", "validez"],
    snippet:
      "El DNI tiene validez de 2 años para menores de 5 años, 5 años entre 5 y 30 años, 10 años entre 30 y 70 años, y permanente desde los 70 años, pudiendo renovarse durante los últimos 180 días de vigencia.",
    url: "https://www.boe.es/buscar/act.php?id=BOE-A-2005-21163#a6",
  },
];

export const ARISTAS_GRAFO_BITEMPORAL: BitemporalEdge[] = [
  {
    edge_id: "e_rdl4_2024_art20",
    origen_id: "lirpf_art20_2024_vigente",
    destino_id: "lirpf_art20_2023",
    relacion: "modifica_a",
    fecha_efecto: "2024-01-01",
    resumen: "El RDL 4/2024 eleva la reducción máxima del art. 20 LIRPF de 6.498 € a 7.302 € con efectos desde el devengo 2024.",
  },
  {
    edge_id: "e_rdl4_2024_art96",
    origen_id: "lirpf_art96_2024_vigente",
    destino_id: "lirpf_art96_2023",
    relacion: "modifica_a",
    fecha_efecto: "2024-01-01",
    resumen: "El RDL 4/2024 actualiza el umbral de obligación de declarar con dos pagadores de 15.000 € a 15.876 €.",
  },
  {
    edge_id: "e_aeat_interpreta_dt18",
    origen_id: "aeat_criterio_dt18_estricto",
    destino_id: "lirpf_dt18_vigente",
    relacion: "interpreta_art",
    fecha_efecto: "2013-04-10",
    resumen: "Criterio administrativo inicial de AEAT/DGT exigiendo haber consignado formalmente la deducción en ejercicios ≤ 2012.",
  },
  {
    edge_id: "e_sts_anula_aeat_dt18",
    origen_id: "sts_782_2024_dt18",
    destino_id: "aeat_criterio_dt18_estricto",
    relacion: "anula_criterio",
    fecha_efecto: "2024-02-15",
    resumen: "El Tribunal Supremo anula la denegación automática de AEAT cuando el contribuyente no estaba obligado a declarar en ≤ 2012.",
  },
  {
    edge_id: "e_rirpf_excepciona_m130",
    origen_id: "rirpf_arts109_111_vigente",
    destino_id: "lirpf_art96_2024_vigente",
    relacion: "excepciona_a",
    fecha_efecto: "2015-01-01",
    resumen: "Art. 109.2 RIRPF exonera de pagos fraccionados trimestrales a profesionales con ≥ 70 % de ingresos sujetos a retención.",
  },
  {
    edge_id: "e_art33_incompatible_perdida",
    origen_id: "lirpf_arts33_38_49_vigente",
    destino_id: "lgt_art191_lirpf_art29_inspeccion",
    relacion: "incompatible_con",
    fecha_efecto: "2018-01-01",
    resumen: "La recompra de valores homogéneos en ±2 meses (art. 33.5.f LIRPF) bloquea la integración inmediata de la pérdida patrimonial.",
  },
];

function normalizarTexto(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
}

export function consultarGrafoBitemporal(params: {
  pregunta?: string;
  fechaHechoImponible?: string;
  fechaConocimiento?: string;
  maxNodos?: number;
}): ResultadoGrafoBitemporal {
  const fechaHecho = (params.fechaHechoImponible || "2025-12-31").trim();
  const fechaConoc = (params.fechaConocimiento || "2026-11-30").trim();
  const maxNodos = params.maxNodos ?? 5;
  const q = normalizarTexto(params.pregunta || "");
  const tokens = q.split(/[^a-z0-9]+/).filter((t) => t.length >= 2);

  const vigentesEnEje: BitemporalLegalNode[] = [];
  const descartados: Array<{ node_id: string; title: string; locator: string; motivo_exclusion: string }> = [];

  for (const n of NODOS_GRAFO_BITEMPORAL) {
    if (fechaHecho < n.hecho_desde) {
      descartados.push({
        node_id: n.node_id,
        title: n.title,
        locator: n.locator,
        motivo_exclusion: `No vigente en hecho imponible (${fechaHecho} < inicio ${n.hecho_desde})`,
      });
      continue;
    }
    if (n.hecho_hasta && fechaHecho > n.hecho_hasta) {
      descartados.push({
        node_id: n.node_id,
        title: n.title,
        locator: n.locator,
        motivo_exclusion: `Expirado antes del hecho imponible (${fechaHecho} > fin ${n.hecho_hasta})`,
      });
      continue;
    }
    if (fechaConoc < n.publicado_el) {
      descartados.push({
        node_id: n.node_id,
        title: n.title,
        locator: n.locator,
        motivo_exclusion: `Publicado el ${n.publicado_el} (posterior a fecha de conocimiento ${fechaConoc})`,
      });
      continue;
    }
    if (n.anulado_desde && fechaConoc >= n.anulado_desde) {
      descartados.push({
        node_id: n.node_id,
        title: n.title,
        locator: n.locator,
        motivo_exclusion: `Criterio anulado/rectificado desde ${n.anulado_desde} en fecha de conocimiento ${fechaConoc}`,
      });
      continue;
    }
    vigentesEnEje.push(n);
  }

  let seleccionados: BitemporalLegalNode[];
  if (!q) {
    seleccionados = vigentesEnEje.slice(0, maxNodos);
  } else {
    const puntuados = vigentesEnEje.map((node) => {
      let score = 0;
      for (const kw of node.keywords) {
        const kwNorm = normalizarTexto(kw);
        if (q.includes(kwNorm)) score += 3;
        else if (tokens.some((t) => kwNorm.startsWith(t) || t.startsWith(kwNorm))) score += 1;
      }
      const headerNorm = normalizarTexto(node.contextual_header);
      for (const tok of tokens) {
        if (tok.length >= 3 && headerNorm.includes(tok)) score += 2;
      }
      if (node.organo === "Tribunal Supremo" && /vivienda|2013|hipoteca|complementaria|criterio/.test(q)) {
        score += 4;
      }
      return { node, score };
    });

    const conPuntos = puntuados
      .filter((p) => p.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, maxNodos)
      .map((p) => p.node);

    seleccionados = conPuntos.length > 0 ? conPuntos : vigentesEnEje.slice(0, Math.min(3, maxNodos));
  }

  // Re-assign clean sequential [F1..Fn] fragment IDs for downstream neuro-symbolic citations when queried
  const nodosNumerados = seleccionados.map((n, idx) => ({
    ...n,
    fragment_id: `F${idx + 1}`,
  }));

  const idsSeleccionados = new Set(seleccionados.map((n) => n.node_id));
  // Detect automatic STS/TEAC doctrine overrides relevant to any selected statutory node or overruled administrative criterion
  const alertas: AlertaDoctrinalBitemporal[] = [];
  for (const edge of ARISTAS_GRAFO_BITEMPORAL) {
    if (edge.relacion !== "anula_criterio") continue;
    const sentencia = NODOS_GRAFO_BITEMPORAL.find((n) => n.node_id === edge.origen_id);
    const anulado = NODOS_GRAFO_BITEMPORAL.find((n) => n.node_id === edge.destino_id);
    if (!sentencia || !anulado) continue;
    if (fechaConoc >= edge.fecha_efecto) {
      // Check if either the STS ruling, the underlying statute (e.g. DT 18.ª), or the annulled criterion matches the query
      const interpretaEdge = ARISTAS_GRAFO_BITEMPORAL.find(
        (e2) => e2.origen_id === anulado.node_id && e2.relacion === "interpreta_art"
      );
      const preceptoBaseToc = interpretaEdge && idsSeleccionados.has(interpretaEdge.destino_id);
      if (idsSeleccionados.has(sentencia.node_id) || idsSeleccionados.has(anulado.node_id) || preceptoBaseToc || !q) {
        alertas.push({
          nodo_criterio_id: anulado.node_id,
          sentencia_id: sentencia.boe_id,
          organo_emisor: sentencia.organo,
          fecha_sentencia: edge.fecha_efecto,
          resumen: edge.resumen,
        });
      }
    }
  }

  const aristasAplicadas = ARISTAS_GRAFO_BITEMPORAL.filter(
    (e) =>
      fechaConoc >= e.fecha_efecto &&
      (idsSeleccionados.has(e.origen_id) || idsSeleccionados.has(e.destino_id))
  );

  return {
    fecha_hecho_imponible: fechaHecho,
    fecha_conocimiento: fechaConoc,
    nodos_vigentes: nodosNumerados,
    nodos_historicos_descartados: descartados,
    aristas_aplicadas: aristasAplicadas,
    alertas_doctrinales: alertas,
  };
}
