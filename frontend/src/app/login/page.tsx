"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  Camera,
  Cpu,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  LogIn,
  ScanLine,
  ShieldCheck,
  User,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";

const DEMO_USERNAME = "admin";
const DEMO_PASSWORD = "admin123";

const CAPABILITIES = [
  {
    icon: ScanLine,
    title: "Nhận diện thời gian thực",
    detail: "YOLO bắt biển số, OCR đọc ký tự ngay trên luồng camera.",
  },
  {
    icon: Camera,
    title: "Kiểm soát hai chiều",
    detail: "Xác định xe vào hay ra theo quỹ đạo, không nhầm làn.",
  },
  {
    icon: ShieldCheck,
    title: "Tra cứu và đối soát",
    detail: "Lịch sử lượt xe, ảnh chụp và doanh thu theo từng ngày.",
  },
];

const TECH_TAGS = ["FastAPI", "YOLO", "OCR"];

/** Chỉ chấp nhận đường dẫn nội bộ, tránh open-redirect từ ?redirect=. */
function safeRedirect(value: string | null): string {
  if (!value || !value.startsWith("/") || value.startsWith("//")) return "/parking";
  return value;
}

function describeLoginError(err: unknown): string {
  const failure = err as {
    response?: { status?: number; data?: { detail?: unknown } };
  };
  const status = failure.response?.status;
  const detail = failure.response?.data?.detail;

  if (typeof detail === "string" && detail.trim()) {
    const cleaned = detail.trim().replace(/[.。]+$/, "");
    return status === 401 ? `${cleaned}. Kiểm tra lại rồi thử lần nữa.` : cleaned;
  }
  if (status === 401) return "Sai tên đăng nhập hoặc mật khẩu. Kiểm tra lại rồi thử lần nữa.";
  if (status === 429) return "Bạn đã thử quá nhiều lần. Chờ khoảng một phút rồi đăng nhập lại.";
  if (!failure.response) return "Không kết nối được máy chủ. Kiểm tra backend ở cổng 8000 rồi thử lại.";
  return "Đăng nhập thất bại. Thử lại sau ít phút.";
}

function LoginForm() {
  const router = useRouter();
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");

  const usernameRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const redirectRef = useRef("/parking");

  // Đọc ?redirect= sau khi mount để trang vẫn render đầy đủ ở server.
  useEffect(() => {
    const target = new URLSearchParams(window.location.search).get("redirect");
    redirectRef.current = safeRedirect(target);
  }, []);

  // Sau khi lỗi được render (input đã hết disabled) mới đưa focus về ô cần sửa.
  useEffect(() => {
    if (!error) return;
    if (username.trim()) passwordRef.current?.focus();
    else usernameRef.current?.focus();
  }, [error]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (isLoading) return;
    setError("");
    setIsLoading(true);
    try {
      await login(username.trim(), password);
      router.push(redirectRef.current);
      router.refresh();
    } catch (err) {
      setError(describeLoginError(err));
      setIsLoading(false);
    }
  };

  const fillDemoAccount = () => {
    setUsername(DEMO_USERNAME);
    setPassword(DEMO_PASSWORD);
    setError("");
    passwordRef.current?.focus();
  };

  return (
    <div className="flex h-full w-full flex-1 flex-col overflow-y-auto bg-background lg:grid lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)] lg:overflow-hidden">
      {/* Brand panel: chỉ hiển thị từ lg để không chiếm chỗ trên mobile */}
      <aside className="login-rise relative hidden overflow-hidden bg-content-primary lg:flex lg:flex-col lg:justify-between lg:p-10 xl:p-14">
        <div aria-hidden="true" className="login-brand-grid absolute inset-0" />
        <div aria-hidden="true" className="login-brand-glow absolute inset-0" />

        <div className="relative flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-tr from-primary to-blue-500 text-white shadow-sm shadow-blue-500/25">
            <Cpu className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p
              translate="no"
              className="flex items-center gap-1.5 font-heading text-sm font-black tracking-tight text-white"
            >
              ALPR TECH
              <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-bold text-white/80">
                2.0
              </span>
            </p>
            <p className="text-[11px] text-white/60">Quản lý bãi xe &amp; biển số</p>
          </div>
        </div>

        <div className="relative max-w-[34rem]">
          <p className="text-balance font-heading text-[34px] font-black leading-[1.12] tracking-tight text-white xl:text-[40px]">
            Phần mềm quản lý bãi xe bằng nhận diện biển số.
          </p>
          <p className="mt-4 max-w-[30rem] text-sm leading-relaxed text-white/70">
            Camera IP, YOLO và OCR chạy trong một luồng duy nhất. Dữ liệu lưu tại máy chủ nội
            bộ, tra cứu theo thời gian thực.
          </p>

          <ul className="mt-8 space-y-4">
            {CAPABILITIES.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.title} className="flex items-start gap-3">
                  <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/5 text-white/80">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-white">{item.title}</span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-white/65">
                      {item.detail}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        </div>

        <div className="relative border-t border-white/10 pt-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[11px] font-semibold text-white/60">
              Phiên bản 2.0 · Triển khai nội bộ
            </p>
            <div className="flex items-center gap-1.5">
              {TECH_TAGS.map((tag) => (
                <span
                  key={tag}
                  translate="no"
                  className="rounded-md border border-white/10 bg-white/5 px-2 py-0.5 text-[10px] font-semibold text-white/70"
                >
                  {tag}
                </span>
              ))}
            </div>
          </div>
        </div>
      </aside>

      {/* Form column */}
      <main className="login-rise login-rise-delay flex min-h-full flex-col px-5 py-10 sm:px-8 lg:min-h-0 lg:overflow-y-auto lg:px-10 xl:px-16">
        <section aria-labelledby="login-title" className="mx-auto my-auto w-full max-w-[420px]">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-tr from-primary to-blue-500 text-white shadow-sm shadow-blue-500/25">
              <Cpu className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p
                translate="no"
                className="flex items-center gap-1.5 font-heading text-sm font-black tracking-tight text-content-primary"
              >
                ALPR TECH
                <span className="rounded bg-primary-light px-1.5 py-0.5 text-[10px] font-bold text-primary ring-1 ring-inset ring-primary-border">
                  2.0
                </span>
              </p>
              <p className="text-[11px] text-content-muted">Quản lý bãi xe bằng nhận diện biển số</p>
            </div>
          </div>

          <p className="text-[11px] font-bold uppercase tracking-wider text-primary">
            Bảng điều hành
          </p>
          <h1
            id="login-title"
            className="mt-2 text-balance font-heading text-3xl font-black tracking-tight text-content-primary"
          >
            Đăng nhập hệ thống quản lý bãi xe
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-content-secondary">
            Dùng tài khoản nội bộ để vào bảng điều hành.
          </p>

          <div className="mt-7 rounded-bento border border-border bg-surface p-6 shadow-bento sm:p-7">
            <form onSubmit={handleSubmit} className="space-y-5" aria-busy={isLoading}>
              <div>
                <label
                  htmlFor="username"
                  className="mb-1.5 block text-sm font-semibold text-content-primary"
                >
                  Tên đăng nhập
                </label>
                <div className="relative">
                  <User
                    className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-content-muted"
                    aria-hidden="true"
                  />
                  <input
                    ref={usernameRef}
                    id="username"
                    name="username"
                    type="text"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    required
                    autoComplete="username"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    aria-invalid={Boolean(error)}
                    aria-describedby={error ? "login-error" : undefined}
                    disabled={isLoading}
                    className="h-12 w-full rounded-xl border border-border bg-background pl-10 pr-4 text-base text-content-primary transition-colors focus-visible:transition-none placeholder:text-content-muted hover:border-content-muted/40 sm:text-sm focus-visible:border-primary focus-visible:bg-surface focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/15 disabled:cursor-not-allowed disabled:opacity-60"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="password"
                  className="mb-1.5 block text-sm font-semibold text-content-primary"
                >
                  Mật khẩu
                </label>
                <div className="relative">
                  <Lock
                    className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-content-muted"
                    aria-hidden="true"
                  />
                  <input
                    ref={passwordRef}
                    id="password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                    autoComplete="current-password"
                    aria-invalid={Boolean(error)}
                    aria-describedby={error ? "login-error" : undefined}
                    disabled={isLoading}
                    className="h-12 w-full rounded-xl border border-border bg-background pl-10 pr-14 text-base text-content-primary transition-colors focus-visible:transition-none hover:border-content-muted/40 sm:text-sm focus-visible:border-primary focus-visible:bg-surface focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/15 disabled:cursor-not-allowed disabled:opacity-60"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((visible) => !visible)}
                    aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                    aria-pressed={showPassword}
                    aria-controls="password"
                    className="touch-manipulation absolute right-1 top-1/2 grid h-11 w-11 -translate-y-1/2 place-items-center rounded-lg text-content-muted transition-colors focus-visible:transition-none hover:bg-surface hover:text-content-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-surface"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              {error && (
                <div
                  id="login-error"
                  role="alert"
                  className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-status-error"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={isLoading}
                aria-busy={isLoading}
                className="touch-manipulation flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-primary text-sm font-semibold text-white shadow-sm transition-[background-color,box-shadow,transform] focus-visible:transition-none hover:bg-primary-hover hover:shadow-bento-hover active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-surface"
              >
                {isLoading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Đang đăng nhập…
                  </>
                ) : (
                  <>
                    <LogIn className="h-4 w-4" aria-hidden="true" />
                    Đăng nhập
                  </>
                )}
              </button>

              <span role="status" aria-live="polite" className="sr-only">
                {isLoading ? "Đang đăng nhập…" : ""}
              </span>
            </form>

            <div className="mt-6 flex items-center justify-between gap-4 border-t border-border/70 pt-5">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-content-primary">Tài khoản demo</p>
                <p className="mt-1 truncate font-mono text-xs text-content-secondary">
                  {DEMO_USERNAME} / {DEMO_PASSWORD}
                </p>
              </div>
              <button
                type="button"
                onClick={fillDemoAccount}
                disabled={isLoading}
                className="touch-manipulation h-11 shrink-0 rounded-xl border border-border bg-surface px-3.5 text-xs font-semibold text-content-primary transition-colors focus-visible:transition-none hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-surface"
              >
                Điền tài khoản
              </button>
            </div>
          </div>

          <p className="mt-6 text-balance text-center text-xs leading-relaxed text-content-muted">
            Hệ thống nội bộ dành cho quản trị viên và nhân viên vận hành.
          </p>
        </section>
      </main>
    </div>
  );
}

export default function LoginPage() {
  return <LoginForm />;
}
