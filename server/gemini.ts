import { GoogleGenAI, ThinkingLevel, Type, type Schema } from "@google/genai";

/**
 * Cliente compartido de Gemini en servidor (`@google/genai`).
 * Modelos activos según especificación:
 * - `gemini-4-hydrogen`: Cerebro Central Privilegiado, Especialistas, Deep Research con Google Search y Consejo.
 * - `gemini-3.1-flash-lite`: Lector en Cuarentena CaMeL (0 herramientas) y Obreros Efímeros `map_spawn`.
 */

export const MODELO_CEREBRO = "gemini-4-hydrogen";
export const MODELO_LIGERO = "gemini-3.1-flash-lite";

export function tieneApiKeyGemini(): boolean {
  return Boolean(process.env.GEMINI_API_KEY && process.env.GEMINI_API_KEY.trim().length > 0);
}

export function obtenerClienteGemini(): GoogleGenAI {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey || !apiKey.trim()) {
    throw new Error(
      "GEMINI_API_KEY no está configurada en el servidor. Revisa el panel Settings > Secrets para activar las llamadas en vivo a los modelos."
    );
  }
  return new GoogleGenAI({
    apiKey,
    httpOptions: {
      headers: {
        "User-Agent": "aistudio-build",
      },
    },
  });
}

export async function generarJsonEstructurado<T>(params: {
  modelo?: "gemini-4-hydrogen" | "gemini-3.1-flash-lite";
  systemInstruction: string;
  prompt: string;
  schema: Schema;
  thinkingBajo?: boolean;
}): Promise<T> {
  const ai = obtenerClienteGemini();
  const modelo = params.modelo ?? MODELO_CEREBRO;

  const response = await ai.models.generateContent({
    model: modelo,
    contents: params.prompt,
    config: {
      systemInstruction: params.systemInstruction,
      responseMimeType: "application/json",
      responseSchema: params.schema,
      ...(modelo === MODELO_CEREBRO && params.thinkingBajo
        ? { thinkingConfig: { thinkingLevel: ThinkingLevel.LOW } }
        : {}),
    },
  });

  const raw = (response.text ?? "{}").trim();
  return JSON.parse(raw) as T;
}

export async function generarTextoSintesis(params: {
  systemInstruction: string;
  prompt: string;
  usarGoogleSearch?: boolean;
  thinkingBajo?: boolean;
}): Promise<{ texto: string; fuentesWeb: Array<{ titulo: string; url: string }> }> {
  const ai = obtenerClienteGemini();
  const response = await ai.models.generateContent({
    model: MODELO_CEREBRO,
    contents: params.prompt,
    config: {
      systemInstruction: params.systemInstruction,
      ...(params.usarGoogleSearch ? { tools: [{ googleSearch: {} }] } : {}),
      ...(params.thinkingBajo ? { thinkingConfig: { thinkingLevel: ThinkingLevel.LOW } } : {}),
    },
  });

  const fuentesWeb: Array<{ titulo: string; url: string }> = [];
  const chunks = response.candidates?.[0]?.groundingMetadata?.groundingChunks ?? [];
  for (const chunk of chunks) {
    if (chunk.web?.uri) {
      const url = chunk.web.uri;
      const titulo = chunk.web.title || url;
      if (!fuentesWeb.some((f) => f.url === url)) {
        fuentesWeb.push({ titulo, url });
      }
    }
  }

  return {
    texto: (response.text ?? "").trim(),
    fuentesWeb,
  };
}

export { Type, type Schema };
