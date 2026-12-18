import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MediFact AI — Your Health Records, Verified",
  description:
    "MediFact AI is a free, consent-based healthcare management platform for patients and verified doctors in Pakistan. Upload records, verify AI extraction, track medications and share securely.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">{children}</body>
    </html>
  );
}
