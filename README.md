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

## Zero-Server Cryptographic Privacy Protocol

Everything executes 100% locally via the browser's native **Web Crypto API** (`crypto.subtle`):

- **Blind Curtain (Pass-the-Device Sealing):** Each participant locks their private valuations behind a real **SHA-256 commitment digest** before handing the device to the next person. Nothing reveals until all parties commit.
- **Encrypted Zero-Server Share Links (`#accord=enc...`):** Encrypt an entire scenario directly into the URL fragment using **PBKDF2-SHA256 (60,000 iterations) + AES-256-GCM**. Because URL `#fragments` are never transmitted to HTTP servers, zero bytes ever touch a backend.
- **Tamper-Evident Accord Certificates:** Mint a printable/downloadable Accord Receipt stamped with a canonical **SHA-256 fingerprint** (`eqx-sha256:...`), plus a built-in **Verify Proof JSON** tool to independently detect even a single-digit modification.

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
