import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL("https://pulsewatchlive.vercel.app"),
  title: "PulseWatch | Observability Console",
  description: "Uptime, latency, SLO, and incident intelligence for modern services",
  openGraph: {
    title: "PulseWatch | Observability Console",
    description: "Uptime, latency, SLO, and incident intelligence for modern services",
    images: [{ url: "/preview.jpg", width: 1440, height: 1000, alt: "PulseWatch web dashboard" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "PulseWatch | Observability Console",
    description: "Uptime, latency, SLO, and incident intelligence for modern services",
    images: ["/preview.jpg"],
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
