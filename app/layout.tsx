import type { Metadata, Viewport } from "next";
import { AuthProvider } from "@/components/trace/AuthProvider";
import { SiteChrome } from "@/components/trace/SiteChrome";
import "./globals.css";

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL;

export const metadata: Metadata = {
  metadataBase: siteUrl ? new URL(siteUrl) : undefined,
  title: {
    default: "TRACE — Understand what you're seeing. Follow the evidence.",
    template: "%s | TRACE",
  },
  applicationName: "TRACE",
  description:
    "Investigate suspicious information, trace its sources, compare evidence and communicate uncertainty in transparent reports.",
  keywords: [
    "digital evidence",
    "source verification",
    "media provenance",
    "claim investigation",
    "research transparency",
  ],
  openGraph: {
    type: "website",
    siteName: "TRACE",
    title: "TRACE — Understand what you're seeing. Follow the evidence.",
    description:
      "A transparent workspace for investigating digital information and sharing evidence-led reports.",
  },
  twitter: {
    card: "summary_large_image",
    title: "TRACE — Understand what you're seeing. Follow the evidence.",
    description: "Investigate claims. Follow sources. Make uncertainty visible.",
  },
  robots: { index: true, follow: true },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#f4f2ed",
  colorScheme: "light",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>
          <SiteChrome>{children}</SiteChrome>
        </AuthProvider>
      </body>
    </html>
  );
}
