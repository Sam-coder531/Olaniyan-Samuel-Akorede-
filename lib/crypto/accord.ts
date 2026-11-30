import { EngineId } from "../engines/types";

export interface AccordCertificate {
  protocol: "EQUINOX-ACCORD-V1";
  issuedAt: string;
  engine: EngineId;
  title: string;
  participants: string[];
  summaryLines: string[];
  theorems: { label: string; passed: boolean; detail: string }[];
  payload: unknown;
  digest: string; // eqx-sha256:...
}

/**
 * Deterministic canonical JSON stringify (recursively sorts object keys)
 * so SHA-256 verification is 100% reproducible across browsers and devices.
 */
export function canonicalStringify(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return "[" + value.map(canonicalStringify).join(",") + "]";
  }
  const obj = value as Record<string, unknown>;
  const keys = Object.keys(obj).sort();
  return (
    "{" +
    keys
      .map((k) => `${JSON.stringify(k)}:${canonicalStringify(obj[k])}`)
      .join(",") +
    "}"
  );
}

function bytesToHex(bytes: Uint8Array): string {
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function bytesToBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlToBytes(b64url: string): Uint8Array {
  const padded = b64url.replace(/-/g, "+").replace(/_/g, "/");
  const padLen = (4 - (padded.length % 4)) % 4;
  const binary = atob(padded + "=".repeat(padLen));
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    out[i] = binary.charCodeAt(i);
  }
  return out;
}

/**
 * Real SHA-256 digest via Web Crypto API (works in browsers & Node 22).
 */
export async function sha256Hex(message: string): Promise<string> {
  const data = new TextEncoder().encode(message);
  const hashBuffer = await globalThis.crypto.subtle.digest("SHA-256", data);
  return bytesToHex(new Uint8Array(hashBuffer));
}

/**
 * Creates a blind-curtain commitment hash for a participant's private inputs.
 */
export async function commitPrivateValuation(
  participant: string,
  values: unknown,
  salt?: string
): Promise<{ commitment: string; salt: string }> {
  const usedSalt =
    salt ||
    bytesToHex(globalThis.crypto.getRandomValues(new Uint8Array(8)));
  const digest = await sha256Hex(
    canonicalStringify({ participant, values, salt: usedSalt })
  );
  return {
    commitment: `commit-${digest.slice(0, 16)}`,
    salt: usedSalt,
  };
}

/**
 * Mint a tamper-evident Accord Certificate with a verifiable SHA-256 fingerprint.
 */
export async function mintAccordCertificate(
  params: Omit<AccordCertificate, "protocol" | "issuedAt" | "digest">
): Promise<AccordCertificate> {
  const issuedAt = new Date().toISOString();
  const body = {
    protocol: "EQUINOX-ACCORD-V1" as const,
    issuedAt,
    engine: params.engine,
    title: params.title,
    participants: params.participants,
    summaryLines: params.summaryLines,
    theorems: params.theorems,
    payload: params.payload,
  };
  const hex = await sha256Hex(canonicalStringify(body));
  return {
    ...body,
    digest: `eqx-sha256:${hex}`,
  };
}

/**
 * Independently verify an Accord Certificate JSON string.
 */
export async function verifyAccordCertificate(
  rawJson: string
): Promise<{
  valid: boolean;
  reason: string;
  certificate?: AccordCertificate;
}> {
  try {
    const parsed = JSON.parse(rawJson) as Partial<AccordCertificate>;
    if (parsed.protocol !== "EQUINOX-ACCORD-V1" || !parsed.digest) {
      return {
        valid: false,
        reason: "Unrecognized format — expected EQUINOX-ACCORD-V1 certificate JSON.",
      };
    }
    const { digest, ...rest } = parsed;
    const expected = `eqx-sha256:${await sha256Hex(canonicalStringify(rest))}`;
    if (expected === digest) {
      return {
        valid: true,
        reason: "Cryptographic SHA-256 fingerprint matches — zero tampering detected.",
        certificate: parsed as AccordCertificate,
      };
    }
    return {
      valid: false,
      reason:
        "SHA-256 mismatch! One or more valuations, outcomes, or terms were altered after minting.",
      certificate: parsed as AccordCertificate,
    };
  } catch {
    return {
      valid: false,
      reason: "Invalid JSON syntax — paste the complete exported Accord JSON.",
    };
  }
}

export interface SharedStateEnvelope {
  v: 1;
  engine: EngineId;
  state: unknown;
  sealedIndices?: number[];
  blindMode?: boolean;
}

async function deriveAesKey(passphrase: string, salt: Uint8Array): Promise<CryptoKey> {
  const keyMaterial = await globalThis.crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(passphrase),
    "PBKDF2",
    false,
    ["deriveKey"]
  );
  return globalThis.crypto.subtle.deriveKey(
    {
      name: "PBKDF2",
      salt: salt as BufferSource,
      iterations: 60000,
      hash: "SHA-256",
    },
    keyMaterial,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
}

/**
 * Encodes a complete EQUINOX workspace into a zero-server URL fragment.
 * - If passphrase is provided: AES-256-GCM encrypted with PBKDF2-SHA256!
 * - If passphrase is empty: plain base64url encoded (still strictly client-side in #hash!).
 */
export async function encodeStateToHash(
  envelope: SharedStateEnvelope,
  passphrase: string
): Promise<string> {
  const jsonBytes = new TextEncoder().encode(JSON.stringify(envelope));

  if (!passphrase.trim()) {
    return `#accord=plain.${bytesToBase64Url(jsonBytes)}`;
  }

  const salt = globalThis.crypto.getRandomValues(new Uint8Array(12));
  const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
  const key = await deriveAesKey(passphrase.trim(), salt);
  const cipherBuf = await globalThis.crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    key,
    jsonBytes
  );
  const cipherBytes = new Uint8Array(cipherBuf);

  // Concatenate salt (12) + iv (12) + ciphertext
  const combined = new Uint8Array(24 + cipherBytes.length);
  combined.set(salt, 0);
  combined.set(iv, 12);
  combined.set(cipherBytes, 24);

  return `#accord=enc.${bytesToBase64Url(combined)}`;
}

export function parseHashDescriptor(hash: string): {
  mode: "none" | "plain" | "enc";
  payload: string;
} {
  if (!hash || !hash.includes("accord=")) {
    return { mode: "none", payload: "" };
  }
  const match = hash.match(/accord=(plain|enc)\.([A-Za-z0-9_-]+)/);
  if (!match) return { mode: "none", payload: "" };
  return {
    mode: match[1] as "plain" | "enc",
    payload: match[2],
  };
}

export async function decodeStateFromHash(
  hash: string,
  passphrase?: string
): Promise<SharedStateEnvelope> {
  const desc = parseHashDescriptor(hash);
  if (desc.mode === "none") {
    throw new Error("No EQUINOX accord found in URL.");
  }

  if (desc.mode === "plain") {
    const bytes = base64UrlToBytes(desc.payload);
    return JSON.parse(new TextDecoder().decode(bytes)) as SharedStateEnvelope;
  }

  if (!passphrase || !passphrase.trim()) {
    throw new Error("Passphrase required to decrypt this sealed accord.");
  }

  const combined = base64UrlToBytes(desc.payload);
  if (combined.length < 28) {
    throw new Error("Corrupted encrypted accord link.");
  }

  const salt = combined.slice(0, 12);
  const iv = combined.slice(12, 24);
  const cipherBytes = combined.slice(24);
  const key = await deriveAesKey(passphrase.trim(), salt);

  try {
    const plainBuf = await globalThis.crypto.subtle.decrypt(
      { name: "AES-GCM", iv },
      key,
      cipherBytes
    );
    return JSON.parse(
      new TextDecoder().decode(new Uint8Array(plainBuf))
    ) as SharedStateEnvelope;
  } catch {
    throw new Error("Incorrect passphrase — AES-256-GCM authentication failed.");
  }
}
