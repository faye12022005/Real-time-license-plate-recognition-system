import type { Metadata } from "next";
import "./globals.css";
import { Sidebar } from "@/components/layout/Sidebar";
import { NetworkStatusBanner } from "@/components/shared/NetworkStatusBanner";
import { AuthProvider } from "@/context/AuthContext";
import { ProtectedApp } from "./ProtectedApp";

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
    <html lang="vi">
      <body className="bg-background text-content-primary h-screen max-h-screen overflow-hidden antialiased flex flex-row">
        <AuthProvider>
          <ProtectedApp>{children}</ProtectedApp>
        </AuthProvider>
      </body>
    </html>
  );
}
