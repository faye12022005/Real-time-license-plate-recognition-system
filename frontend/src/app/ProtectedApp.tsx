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
      router.replace("/parking");
    }
  }, [user, isLoading, pathname, isPublicPath, router]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <Loader2 className="w-10 h-10 animate-spin text-primary" />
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