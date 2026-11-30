"use client";

import React, { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { Sidebar } from "@/components/layout/Sidebar";
import { NetworkStatusBanner } from "@/components/shared/NetworkStatusBanner";
import { Loader2, ShieldAlert } from "lucide-react";

const PUBLIC_PATHS = ["/login"];

export function ProtectedApp({ children }: { children: React.ReactNode }) {
  const { user, isLoading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const isPublicPath = PUBLIC_PATHS.includes(pathname);

  useEffect(() => {
    if (!isLoading && !user && !isPublicPath) {
      router.replace(`/login?redirect=${encodeURIComponent(pathname)}`);
    }
    if (!isLoading && user && isPublicPath) {
      // Tôn trọng ?redirect= (đã chặn URL ngoài) thay vì luôn về /parking.
      const target = new URLSearchParams(window.location.search).get("redirect");
      const safeTarget =
        target && target.startsWith("/") && !target.startsWith("//") ? target : "/parking";
      router.replace(safeTarget);
    }
  }, [user, isLoading, pathname, isPublicPath, router]);

  if (isLoading && !isPublicPath) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex min-h-screen items-center justify-center"
      >
        <Loader2 className="h-10 w-10 animate-spin text-primary" aria-hidden="true" />
        <span className="sr-only">Đang kiểm tra phiên đăng nhập…</span>
      </div>
    );
  }

  if (!user && !isPublicPath) {
    return null; // Sẽ redirect qua useEffect
  }

  if (!user && isPublicPath) {
    return <>{children}</>;
  }

  return (
    <>
      {/* Navigation Sidebar */}
      <Sidebar onLogout={logout} />

      {/* Content Workspace */}
      <main className="flex-1 h-screen max-h-screen overflow-y-auto overflow-x-hidden min-w-0">
        <div className="max-w-[1600px] w-full mx-auto px-4 lg:px-6 h-full flex flex-col min-h-0">
          <NetworkStatusBanner />
          {children}
        </div>
      </main>
    </>
  );
}