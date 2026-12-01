"use client";

import React, { useEffect, useState } from "react";
import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { Sidebar } from "@/components/layout/Sidebar";
import { NetworkStatusBanner } from "@/components/shared/NetworkStatusBanner";
import { Loader2, Menu, ShieldAlert } from "lucide-react";

const PUBLIC_PATHS = ["/login"];

export function ProtectedApp({ children }: { children: React.ReactNode }) {
  const { user, isLoading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const isPublicPath = PUBLIC_PATHS.includes(pathname);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    setMobileNavOpen(false);
  }, [pathname]);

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
        className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-3 bg-background p-6 text-center"
      >
        <Loader2 className="h-10 w-10 animate-spin text-primary" aria-hidden="true" />
        <p className="text-sm text-content-muted">Đang kiểm tra phiên đăng nhập…</p>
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
      {/* Mobile navigation */}
      <header className="fixed inset-x-0 top-0 z-40 flex h-14 items-center gap-3 border-b border-border bg-surface px-4 lg:hidden">
        <button
          type="button"
          onClick={() => setMobileNavOpen(true)}
          aria-label="Mở menu điều hướng"
          aria-expanded={mobileNavOpen}
          className="rounded-lg border border-border p-2 text-content-secondary hover:bg-surface-muted"
        >
          <Menu className="h-5 w-5" />
        </button>
        <span className="font-heading text-sm font-black tracking-tight text-content-primary">ALPR TECH</span>
      </header>

      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="absolute inset-0 bg-black/40"
            onClick={() => setMobileNavOpen(false)}
            aria-hidden="true"
          />
          <div className="relative h-full">
            <Sidebar onLogout={logout} />
          </div>
        </div>
      )}

      <div className="hidden lg:block">
        <Sidebar onLogout={logout} />
      </div>

      {/* Content Workspace */}
      <main className="flex-1 h-screen max-h-screen overflow-y-auto overflow-x-hidden min-w-0 pt-14 lg:pt-0">
        <div className="max-w-[1600px] w-full mx-auto px-4 lg:px-6 h-full flex flex-col min-h-0">
          <NetworkStatusBanner />
          {children}
        </div>
      </main>
    </>
  );
}
