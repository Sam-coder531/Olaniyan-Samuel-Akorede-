# EQUINOX — The Universal Mathematical Fairness Engine

> **Zero-server mathematical justice for human agreements.**

**EQUINOX** unites five peer-reviewed mechanism design and fair-division theorems into a single, zero-server, privacy-preserving browser instrument — helping roommates, co-founders, families, partners, and communities resolve real-world splits without resentment, bias, or cloud accounts.

🌐 **Live GitHub Pages Deployment:** `https://sam-coder531.github.io/Olaniyan-Samuel-Akorede-/`

---

## Why EQUINOX?

Humans negotiate rent, startup equity, inheritances, household chores, and group budgets every single day using gut feelings and compromises that leave everyone quietly resentful. Yet mathematicians and economists proved decades ago that **provably envy-free, Pareto-optimal, surplus-generating allocations exist** — they just never lived in one accessible, private, cryptographically verifiable public instrument.

---

## The 5 Mathematical Engines

1. **Rent Harmony** — *Kuhn–Munkres (Hungarian) $O(n^3)$ + Gal–Mash–Procaccia–Zick Maximin Envy-Free Pricing (JACM 2016)*
   - Assigns $n$ roommates to $n$ rooms and computes exact monthly rents summing to the exact total rent so **zero roommates envy any other roommate's room & price**, while maximizing the worst-off roommate's personal surplus.
2. **Asset Split** — *Brams–Taylor Adjusted Winner Procedure (1996)*
   - Splits startup equity/IP, divorce assets, or shared property between 2 parties so it is simultaneously **Envy-Free, Equitable (exact equal % ≥ 50%), Pareto-Optimal**, and splits **at most one item**.
   - Includes a live **SVG Pareto Frontier & Equity Geometry Proof** and an interactive **Click-to-Swap What-If Sandbox**.
3. **Estate & Buyout** — *Knaster–Steinhaus Sealed-Bid Procedure (1946)*
   - Divides indivisible assets (houses, vehicles, businesses, art) among $N$ people with cash compensation — generating a strictly positive **Mathematical Fairness Surplus** distributed equally to every participant on top of their fair $1/N$ share, plus a **Minimal Peer-to-Peer Settlement Transfer Graph** ($\le N - 1$ transfers).
4. **Chore Balance** — *Dual Adjusted Winner & Minimax Burden Allocator*
   - Allocates undesirable household chores or engineering duties so every participant carries **strictly less perceived dread** than a naive $1/N$ equal split. Supports both **Rotational Splits (exact 0% envy)** and **Whole Tasks Only (EF1)**.
5. **Quadratic Vote** — *Weyl–Posner Quadratic Voting ($c(v) = v^2$)*
   - Allocates 100 Voice Credits per voter where $k$ votes cost $k^2$ credits, revealing true preference intensity, protecting urgent minorities from mild majorities, and computing proportional pool budgets.

---

## Privacy Protocol + Supabase Realtime Multiplayer & Registry

All mathematics and cryptography execute 100% locally via the native **Web Crypto API** (`crypto.subtle`), enhanced with **Supabase** cloud capabilities:

- **Live Multiplayer Sealed Rooms (`equinox_rooms` + Supabase Realtime):** Host a room (`EQX-XXXX`) and invite participants on separate phones or laptops via `?room=EQX-XXXX`. Each person submits their sealed SHA-256 valuation through an atomic PostgreSQL RPC (`equinox_submit_seal`); the room stays blind and reveals simultaneously across every device the instant the last participant seals.
- **Immutable Public Accord Registry (`equinox_accords`):** Anchor minted SHA-256 Accord Certificates permanently in an append-only RLS-protected Supabase ledger (`ACC-XXXXXX`) so anyone can look up and cryptographically verify agreements via `?accord=ACC-XXXXXX` or full `eqx-sha256:...` digest.
- **Blind Curtain (Offline Pass-the-Device):** Lock each person's valuations locally behind a SHA-256 commitment digest before handing over the device.
- **Encrypted Zero-Server Share Links (`#accord=enc...`):** Encrypt an entire scenario directly into the URL fragment using **PBKDF2-SHA256 (60,000 iterations) + AES-256-GCM**.
- **Tamper-Evident Accord Certificates:** Mint a printable/PDF-ready certificate and JSON proof stamped with a canonical **SHA-256 fingerprint** (`eqx-sha256:...`), plus a built-in **Verify JSON** tool to detect even a single altered digit.

---

## Local Development & Mathematical Verification

```bash
npm install
npm run typecheck   # Strict TypeScript check
npm test            # 12 suites + 300+ randomized theorem & crypto proofs
npm run dev         # Local server at http://localhost:3000
npm run build       # Static export to ./out
```

---

## License

MIT — built as a free, open public utility for humanity.
