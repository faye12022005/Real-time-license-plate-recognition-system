import type { Metadata } from "next";
import { Inter, Roboto_Mono, Space_Grotesk } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/context/AuthContext";
import { ProtectedApp } from "./ProtectedApp";

// Các biến này khớp fontFamily trong tailwind.config.js.
const inter = Inter({
  subsets: ["latin", "vietnamese"],
  variable: "--font-inter",
  display: "swap",
});

const spaceGrotesk = Space_Grotesk({
  subsets: ["latin", "vietnamese"],
  variable: "--font-space-grotesk",
  display: "swap",
});

const robotoMono = Roboto_Mono({
  subsets: ["latin", "vietnamese"],
  variable: "--font-roboto-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Smart ALPR 2.0 — Thống kê & Truy vết biển số",
  description: "Hệ thống nhận diện và truy vết biển số xe qua video sử dụng AI & Bento Grid UI",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" className={`${inter.variable} ${spaceGrotesk.variable} ${robotoMono.variable}`}>
      <body className="bg-background text-content-primary h-screen max-h-screen overflow-hidden antialiased flex flex-row">
        <AuthProvider>
          <ProtectedApp>{children}</ProtectedApp>
        </AuthProvider>
      </body>
    </html>
  );
}
