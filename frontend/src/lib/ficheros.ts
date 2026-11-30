// A file the person picked, as the base64 text the API takes (POST /cases/{id}/documents). A leaf module: the
// composer loads it with the first screen, so it must not pull presentation.ts in.

/** The file's bytes as base64, without the «data:…;base64,» prefix. */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("No se pudo leer el archivo."));
    reader.onload = () => {
      const result = typeof reader.result === "string" ? reader.result : "";
      resolve(result.slice(result.indexOf(",") + 1));
    };
    reader.readAsDataURL(file);
  });
}
