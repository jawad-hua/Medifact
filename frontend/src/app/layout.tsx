import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || "https://medifact-amber.vercel.app"),
  title: "MediFact AI — Your Health Records, Verified",
  description:
    "MediFact AI is a free, consent-based healthcare management platform for patients and verified doctors in Pakistan. Upload records, verify AI extraction, track medications and share securely.",
  icons: {
    icon: "/favicon.ico",
    apple: "/logo-192.png",
  },
  openGraph: {
    title: "MediFact AI",
    description: "Your health records, verified by you.",
    images: ["/logo.png"],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">{children}</body>
    </html>
  );
}
