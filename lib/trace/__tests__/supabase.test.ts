import test from "node:test";
import assert from "node:assert/strict";
import { isTraceSupabaseConfigured } from "../supabase";

test("Supabase is reported configured only for a valid HTTPS URL and publishable key", () => {
  const originalUrl = process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL;
  const originalKey = process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY;
  try {
    delete process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL;
    delete process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY;
    assert.equal(isTraceSupabaseConfigured(), false);
    process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL = "https://example.supabase.co";
    process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY = "publishable-placeholder-for-unit-test";
    assert.equal(isTraceSupabaseConfigured(), true);
    process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL = "http://example.supabase.co";
    assert.equal(isTraceSupabaseConfigured(), false);
  } finally {
    if (originalUrl === undefined) delete process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL;
    else process.env.NEXT_PUBLIC_TRACE_SUPABASE_URL = originalUrl;
    if (originalKey === undefined) delete process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY;
    else process.env.NEXT_PUBLIC_TRACE_SUPABASE_PUBLISHABLE_KEY = originalKey;
  }
});
