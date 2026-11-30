import { createHash, generateKeyPairSync, sign, verify } from "node:crypto";

// Ephemeral process-consistent Ed25519 sovereign keypair for cryptographic Dry-Run & Optimality seals
const SOVEREIGN_KEYPAIR = generateKeyPairSync("ed25519");
const PUBLIC_KEY_PEM = SOVEREIGN_KEYPAIR.publicKey.export({ type: "spki", format: "pem" }).toString();

export interface CryptographicSeal {
  algoritmo: "Ed25519+SHA-256";
  payload_sha256: string;
  firma_ed25519_base64: string;
  clave_publica_spki_pem: string;
  sellado_utc: string;
}

function canonicalizeJson(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalizeJson(item)).join(",")}]`;
  }
  const entries = Object.entries(value as Record<string, unknown>)
    .filter(([, v]) => v !== undefined)
    .sort(([a], [b]) => a.localeCompare(b));
  return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonicalizeJson(v)}`).join(",")}}`;
}

export function sha256Canonical(payload: unknown): string {
  return createHash("sha256").update(canonicalizeJson(payload), "utf8").digest("hex");
}

export function signSovereignPayload(payload: unknown, timestampUtc = new Date().toISOString()): CryptographicSeal {
  const canonical = canonicalizeJson(payload);
  const digest = createHash("sha256").update(canonical, "utf8").digest("hex");
  const messageBuffer = Buffer.from(`${digest}|${timestampUtc}`, "utf8");
  const signature = sign(null, messageBuffer, SOVEREIGN_KEYPAIR.privateKey);
  return {
    algoritmo: "Ed25519+SHA-256",
    payload_sha256: digest,
    firma_ed25519_base64: signature.toString("base64"),
    clave_publica_spki_pem: PUBLIC_KEY_PEM,
    sellado_utc: timestampUtc,
  };
}

export function verifySovereignSeal(payload: unknown, seal: CryptographicSeal): boolean {
  try {
    const expectedHash = sha256Canonical(payload);
    if (expectedHash !== seal.payload_sha256) return false;
    const messageBuffer = Buffer.from(`${seal.payload_sha256}|${seal.sellado_utc}`, "utf8");
    const sigBuffer = Buffer.from(seal.firma_ed25519_base64, "base64");
    return verify(null, messageBuffer, SOVEREIGN_KEYPAIR.publicKey, sigBuffer);
  } catch {
    return false;
  }
}
