import type { MetadataRoute } from "next";

const publicRoutes = [
  "/",
  "/investigate",
  "/reports",
  "/explore",
  "/how-it-works",
  "/methodology",
  "/about",
  "/founder",
  "/faq",
  "/privacy",
  "/terms",
  "/contact",
];

export const dynamic = "force-static";

export default function sitemap(): MetadataRoute.Sitemap {
  const origin = process.env.NEXT_PUBLIC_SITE_URL?.replace(/\/$/, "");
  if (!origin) return [];
  return publicRoutes.map((route) => ({
    url: `${origin}${route === "/" ? "/" : `${route}/`}`,
    lastModified: new Date("2026-11-30T00:00:00.000Z"),
    changeFrequency: route === "/" ? "weekly" : "monthly",
    priority: route === "/" ? 1 : route === "/investigate" ? 0.9 : 0.6,
  }));
}
