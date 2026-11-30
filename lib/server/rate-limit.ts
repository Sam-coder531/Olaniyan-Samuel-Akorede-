interface Bucket { count: number; resetAt: number }
const buckets = new Map<string, Bucket>();

/** Best-effort per-process throttling. Use a shared rate-limit service before a high-volume launch. */
export function checkRateLimit(request: Request, scope: string, limit: number, windowMs: number): boolean {
  const forwarded = request.headers.get("x-forwarded-for")?.split(",").map((part) => part.trim()).filter(Boolean);
  const address = forwarded?.at(-1) ?? request.headers.get("x-real-ip") ?? "unknown";
  const key = `${scope}:${address}`;
  const now = Date.now();
  const current = buckets.get(key);
  if (!current || current.resetAt <= now) {
    buckets.set(key, { count: 1, resetAt: now + windowMs });
    if (buckets.size > 2_000) {
      for (const [bucketKey, bucket] of buckets) {
        if (bucket.resetAt <= now) buckets.delete(bucketKey);
      }
    }
    return true;
  }
  if (current.count >= limit) return false;
  current.count += 1;
  return true;
}
