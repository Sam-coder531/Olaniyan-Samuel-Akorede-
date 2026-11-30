import { createClient, RealtimeChannel, SupabaseClient } from "@supabase/supabase-js";
import { EngineId } from "../engines/types";
import { AccordCertificate, verifyAccordCertificate } from "../crypto/accord";

// Public client-side Supabase configuration (publishable key protected by strict PostgreSQL RLS)
export const SUPABASE_URL =
  process.env.NEXT_PUBLIC_SUPABASE_URL ||
  "https://aluwicrhgnmymtmddvce.supabase.co";

export const SUPABASE_ANON_KEY =
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ||
  "sb_publishable_GMsNZ9UOGwE-sWnXBM6Yfg_9GZVTVYe";

let cachedClient: SupabaseClient | null = null;

export function getSupabase(): SupabaseClient {
  if (!cachedClient) {
    cachedClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: {
        persistSession: false,
        autoRefreshToken: false,
      },
      realtime: {
        params: {
          eventsPerSecond: 4,
        },
      },
    });
  }
  return cachedClient;
}

export interface RoomSubmissionEntry {
  values: number[];
  commitment: string;
  submittedAt: string;
}

export interface EquinoxRoomRecord {
  code: string;
  engine: EngineId;
  title: string;
  config: unknown;
  participant_count: number;
  submissions: Record<string, RoomSubmissionEntry>;
  status: "open" | "resolved";
  created_at: string;
  updated_at: string;
}

export interface EquinoxAccordRecord {
  id: string;
  short_code: string;
  digest: string;
  engine: EngineId;
  title: string;
  participants: string[];
  summary_lines: string[];
  theorems: { label: string; passed: boolean; detail: string }[];
  certificate_json: AccordCertificate;
  created_at: string;
}

function generateCode(prefix: string, len = 4): string {
  const alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(len));
  let suffix = "";
  for (let i = 0; i < len; i++) {
    suffix += alphabet[bytes[i] % alphabet.length];
  }
  return `${prefix}-${suffix}`;
}

export async function createMultiplayerRoom(params: {
  engine: EngineId;
  title: string;
  config: unknown;
  participantCount: number;
}): Promise<EquinoxRoomRecord> {
  const sb = getSupabase();
  const code = generateCode("EQX", 4);
  const { data, error } = await sb
    .from("equinox_rooms")
    .insert({
      code,
      engine: params.engine,
      title: params.title,
      config: params.config,
      participant_count: params.participantCount,
      submissions: {},
      status: "open",
    })
    .select("*")
    .single();

  if (error || !data) {
    throw new Error(error?.message || "Failed to create live room in Supabase.");
  }
  return data as EquinoxRoomRecord;
}

export async function fetchMultiplayerRoom(
  rawCode: string
): Promise<EquinoxRoomRecord | null> {
  const code = rawCode.trim().toUpperCase();
  if (!code) return null;
  const sb = getSupabase();
  const { data, error } = await sb
    .from("equinox_rooms")
    .select("*")
    .eq("code", code)
    .maybeSingle();

  if (error) {
    throw new Error(error.message);
  }
  return (data as EquinoxRoomRecord) || null;
}

export async function submitRoomSeal(params: {
  code: string;
  participantIdx: number;
  values: number[];
  commitment: string;
}): Promise<EquinoxRoomRecord> {
  const sb = getSupabase();
  const { data, error } = await sb.rpc("equinox_submit_seal", {
    p_code: params.code.trim().toUpperCase(),
    p_participant_idx: params.participantIdx,
    p_values: params.values,
    p_commitment: params.commitment,
  });

  if (error || !data) {
    throw new Error(error?.message || "Failed to submit sealed valuation.");
  }
  return data as EquinoxRoomRecord;
}

export function subscribeToRoom(
  code: string,
  onUpdate: (room: EquinoxRoomRecord) => void
): () => void {
  const sb = getSupabase();
  const normalized = code.trim().toUpperCase();
  const channel: RealtimeChannel = sb
    .channel(`equinox-room-${normalized}`)
    .on(
      "postgres_changes",
      {
        event: "UPDATE",
        schema: "public",
        table: "equinox_rooms",
        filter: `code=eq.${normalized}`,
      },
      (payload) => {
        if (payload.new) {
          onUpdate(payload.new as EquinoxRoomRecord);
        }
      }
    )
    .subscribe();

  return () => {
    sb.removeChannel(channel);
  };
}

export async function publishAccordToRegistry(
  certificate: AccordCertificate
): Promise<EquinoxAccordRecord> {
  const sb = getSupabase();

  // Check if this exact SHA-256 digest is already anchored
  const { data: existing } = await sb
    .from("equinox_accords")
    .select("*")
    .eq("digest", certificate.digest)
    .maybeSingle();

  if (existing) {
    return existing as EquinoxAccordRecord;
  }

  const shortCode = generateCode("ACC", 6);
  const { data, error } = await sb
    .from("equinox_accords")
    .insert({
      short_code: shortCode,
      digest: certificate.digest,
      engine: certificate.engine,
      title: certificate.title,
      participants: certificate.participants,
      summary_lines: certificate.summaryLines,
      theorems: certificate.theorems,
      certificate_json: certificate,
    })
    .select("*")
    .single();

  if (error || !data) {
    throw new Error(error?.message || "Failed to publish Accord to Supabase.");
  }
  return data as EquinoxAccordRecord;
}

export async function lookupAccordInRegistry(query: string): Promise<{
  record: EquinoxAccordRecord | null;
  cryptoValid: boolean;
  reason: string;
}> {
  const trimmed = query.trim();
  if (!trimmed) {
    return { record: null, cryptoValid: false, reason: "Enter an Accord code (ACC-...) or SHA-256 digest." };
  }

  const sb = getSupabase();
  const isDigest = trimmed.startsWith("eqx-sha256:");
  const { data, error } = await sb
    .from("equinox_accords")
    .select("*")
    .eq(isDigest ? "digest" : "short_code", isDigest ? trimmed : trimmed.toUpperCase())
    .maybeSingle();

  if (error) {
    throw new Error(error.message);
  }
  if (!data) {
    return {
      record: null,
      cryptoValid: false,
      reason: `No published Accord found matching "${trimmed}".`,
    };
  }

  const rec = data as EquinoxAccordRecord;
  const check = await verifyAccordCertificate(JSON.stringify(rec.certificate_json));
  return {
    record: rec,
    cryptoValid: check.valid,
    reason: check.reason,
  };
}

export async function fetchRegistryFeed(limit = 6): Promise<{
  totalCount: number;
  recent: EquinoxAccordRecord[];
}> {
  const sb = getSupabase();
  const [{ count }, { data }] = await Promise.all([
    sb.from("equinox_accords").select("*", { count: "exact", head: true }),
    sb
      .from("equinox_accords")
      .select("*")
      .order("created_at", { ascending: false })
      .limit(limit),
  ]);

  return {
    totalCount: count ?? 0,
    recent: (data as EquinoxAccordRecord[]) || [],
  };
}
