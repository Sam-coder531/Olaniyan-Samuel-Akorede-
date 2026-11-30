export const MAX_TEXT_LENGTH = 20_000;
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const SUPPORTED_UPLOADS = [
  "image/jpeg",
  "image/png",
  "image/webp",
  "application/pdf",
] as const;

const blockedHostnames = new Set([
  "localhost",
  "localhost.localdomain",
  "metadata.google.internal",
  "metadata.azure.internal",
]);

function isIpLiteral(hostname: string): boolean {
  const host = hostname.replace(/^\[|\]$/g, "");
  // This platform does not dereference submitted URLs. To keep inputs suitable
  // for later retrieval integrations, do not accept IP-literal destinations.
  return /^\d{1,3}(?:\.\d{1,3}){3}$/.test(host) || host.includes(":");
}

export function validatePublicHttpsUrl(value: string): { valid: boolean; reason?: string } {
  const candidate = value.trim();
  if (!candidate) return { valid: false, reason: "Enter a URL." };
  if (candidate.length > 2_048) return { valid: false, reason: "The URL is too long." };
  if (/\s/.test(candidate)) return { valid: false, reason: "URLs cannot contain whitespace." };

  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    return { valid: false, reason: "Enter a complete, valid URL." };
  }

  if (parsed.protocol !== "https:") {
    return { valid: false, reason: "Only secure HTTPS links are accepted." };
  }
  if (parsed.username || parsed.password) {
    return { valid: false, reason: "Links containing embedded credentials are not accepted." };
  }
  if (parsed.port && parsed.port !== "443") {
    return { valid: false, reason: "Only the standard HTTPS port is accepted." };
  }

  const hostname = parsed.hostname.toLowerCase().replace(/\.$/, "");
  if (
    blockedHostnames.has(hostname) ||
    isIpLiteral(hostname) ||
    [".localhost", ".local", ".internal", ".lan", ".home.arpa"].some((suffix) =>
      hostname.endsWith(suffix),
    )
  ) {
    return { valid: false, reason: "Local, private-network and IP-literal addresses are not accepted." };
  }

  if (!hostname.includes(".")) {
    return { valid: false, reason: "Enter a public website hostname." };
  }
  return { valid: true };
}

function startsWithBytes(bytes: Uint8Array, expected: number[]): boolean {
  return expected.every((byte, index) => bytes[index] === byte);
}

export function validateUploadSignature(
  file: Pick<File, "type" | "size" | "name">,
  bytes: Uint8Array,
): { valid: boolean; reason?: string; kind?: "image" | "document" } {
  if (file.size === 0) return { valid: false, reason: "The selected file is empty." };
  if (file.size > MAX_UPLOAD_BYTES) {
    return { valid: false, reason: "Files must be 10 MB or smaller." };
  }
  if (!(SUPPORTED_UPLOADS as readonly string[]).includes(file.type)) {
    return { valid: false, reason: "Supported files are JPEG, PNG, WebP and PDF only." };
  }

  const isPng = file.type === "image/png" && startsWithBytes(bytes, [137, 80, 78, 71, 13, 10, 26, 10]);
  const isJpeg = file.type === "image/jpeg" && startsWithBytes(bytes, [255, 216, 255]);
  const isWebp =
    file.type === "image/webp" &&
    startsWithBytes(bytes, [82, 73, 70, 70]) &&
    String.fromCharCode(...bytes.slice(8, 12)) === "WEBP";
  const isPdf =
    file.type === "application/pdf" &&
    String.fromCharCode(...bytes.slice(0, 5)) === "%PDF-";

  if (isPng || isJpeg || isWebp) return { valid: true, kind: "image" };
  if (isPdf) return { valid: true, kind: "document" };
  return { valid: false, reason: "The file content does not match its declared format." };
}

export function needsCitationForAssessment(assessment: string): boolean {
  return !["unverified", "insufficient", "not_assessed"].includes(assessment);
}
