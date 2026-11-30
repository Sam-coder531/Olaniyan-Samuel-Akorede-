import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "EQUINOX — The Universal Mathematical Fairness Engine",
  description:
    "Zero-server mathematical justice for human agreements. Envy-free rent division, Brams-Taylor asset splitting, Knaster estate buyouts, chore harmony, and quadratic consensus — cryptographically sealed in your browser.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning>
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
