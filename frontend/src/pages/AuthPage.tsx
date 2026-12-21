import { useState, type FormEvent } from "react";
import { Eye, EyeOff, Loader2, Moon, Sparkles, Sun } from "lucide-react";
import { Navigate, useNavigate } from "react-router-dom";

import { ErrorState } from "@/components/common/StateViews";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/hooks/use-auth";
import { useSystemHealth } from "@/hooks/use-system-health";
import { useTheme } from "@/hooks/use-theme";
import { ApiClientError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

type AuthMode = "login" | "register";

export function AuthPage({ defaultMode = "login" }: { defaultMode?: AuthMode }) {
  const navigate = useNavigate();
  const { isAuthenticated, isLoading: authLoading, login, register } = useAuth();
  const { resolvedTheme, toggleTheme } = useTheme();
  const healthQuery = useSystemHealth();

  const [mode, setMode] = useState<AuthMode>(defaultMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fullName, setFullName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!authLoading && isAuthenticated) {
    return <Navigate to="/chat" replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);
    setSubmitting(true);

    try {
      if (mode === "login") {
        await login({ email: email.trim(), password });
      } else {
        await register({
          email: email.trim(),
          password,
          full_name: fullName.trim(),
          organization_name: organizationName.trim() || undefined,
        });
      }
      navigate("/chat", { replace: true });
    } catch (error) {
      if (error instanceof ApiClientError) {
        setErrorMessage(error.message);
      } else if (error instanceof Error) {
        setErrorMessage(error.message);
      } else {
        setErrorMessage("Authentication failed.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col bg-app text-fg">
      <header className="flex h-12 items-center justify-between gap-2 border-b border-border bg-surface px-3 sm:px-6">
        <div className="flex items-center gap-2">
          <div className="flex h-6 w-6 items-center justify-center rounded-md bg-primary text-primary-fg">
            <Sparkles className="h-3.5 w-3.5" />
          </div>
          <span className="text-[13.5px] font-semibold tracking-tight">
            Nexus AI
          </span>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-subtle/80 px-2.5 py-1 font-mono text-[11px] text-fg-muted">
            <span className="relative flex h-2 w-2">
              {!healthQuery.isLoading && !healthQuery.isError ? (
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-status-ok opacity-50" />
              ) : null}
              <span
                className={cn(
                  "relative inline-flex h-2 w-2 rounded-full",
                  healthQuery.isLoading
                    ? "bg-status-warn"
                    : healthQuery.isError
                      ? "bg-status-err"
                      : "bg-status-ok",
                )}
              />
            </span>
            <span className="sm:hidden" aria-hidden="true">
              {healthQuery.isLoading
                ? "Checking..."
                : healthQuery.isError
                  ? "Offline"
                  : "API Online"}
            </span>
            <span className="sr-only sm:not-sr-only">
              {healthQuery.isLoading
                ? "Checking API..."
                : healthQuery.isError
                  ? "API Offline"
                  : `API Online · v${healthQuery.data?.version ?? "0.2.0"}`}
            </span>
          </div>

          <Button
            variant="ghost"
            size="icon"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="h-8 w-8"
          >
            {resolvedTheme === "dark" ? (
              <Sun className="h-4 w-4" />
            ) : (
              <Moon className="h-4 w-4" />
            )}
          </Button>
        </div>
      </header>

      <main className="flex flex-1 flex-col items-center justify-center p-4">
        <div className="w-full max-w-[400px] space-y-5 rounded-xl border border-border bg-surface p-5 shadow-sm sm:p-6">
          <div className="space-y-1.5">
            <h1 className="text-lg font-semibold tracking-tight text-fg">
              {mode === "login"
                ? "Sign in to Nexus AI"
                : "Create your workspace"}
            </h1>
            <p className="text-[12.5px] leading-relaxed text-fg-muted">
              {mode === "login"
                ? "Access your organization's threads, documents, and AI insights."
                : "Create an isolated workspace for your team's knowledge and conversations."}
            </p>
          </div>

          <div
            role="tablist"
            aria-label="Authentication mode"
            className="grid grid-cols-2 rounded-md border border-border bg-subtle p-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => {
                setMode("login");
                setErrorMessage(null);
              }}
              className={cn(
                "rounded-sm py-1.5 text-[12px] font-medium transition-colors cursor-pointer",
                mode === "login"
                  ? "bg-surface text-fg shadow-xs"
                  : "text-fg-muted hover:text-fg",
              )}
            >
              Sign In
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => {
                setMode("register");
                setErrorMessage(null);
              }}
              className={cn(
                "rounded-sm py-1.5 text-[12px] font-medium transition-colors cursor-pointer",
                mode === "register"
                  ? "bg-surface text-fg shadow-xs"
                  : "text-fg-muted hover:text-fg",
              )}
            >
              Create Account
            </button>
          </div>

          {errorMessage ? (
            <ErrorState title="Authentication error" message={errorMessage} />
          ) : null}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {mode === "register" ? (
              <>
                <div className="space-y-1.5">
                  <label
                    htmlFor="full-name"
                    className="block text-[12px] font-medium text-fg"
                  >
                    Full name
                  </label>
                  <Input
                    id="full-name"
                    type="text"
                    required
                    minLength={2}
                    value={fullName}
                    onChange={(event) => setFullName(event.target.value)}
                    placeholder="Ada Lovelace"
                    autoComplete="name"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="org-name"
                    className="block text-[12px] font-medium text-fg"
                  >
                    Organization name{" "}
                    <span className="font-normal text-fg-subtle">(optional)</span>
                  </label>
                  <Input
                    id="org-name"
                    type="text"
                    value={organizationName}
                    onChange={(event) => setOrganizationName(event.target.value)}
                    placeholder="Analytical Labs"
                    autoComplete="organization"
                  />
                </div>
              </>
            ) : null}

            <div className="space-y-1.5">
              <label
                htmlFor="email"
                className="block text-[12px] font-medium text-fg"
              >
                Work email
              </label>
              <Input
                id="email"
                type="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@company.com"
                autoComplete="email"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="password"
                className="block text-[12px] font-medium text-fg"
              >
                Password
              </label>
              <div className="relative">
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={mode === "register" ? 8 : 1}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder={
                    mode === "register" ? "At least 8 characters" : "Enter password"
                  }
                  autoComplete={
                    mode === "register" ? "new-password" : "current-password"
                  }
                  className="pr-9"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute top-1/2 right-2.5 -translate-y-1/2 cursor-pointer text-fg-subtle hover:text-fg"
                >
                  {showPassword ? (
                    <EyeOff className="h-3.5 w-3.5" />
                  ) : (
                    <Eye className="h-3.5 w-3.5" />
                  )}
                </button>
              </div>
            </div>

            <Button type="submit" disabled={submitting} className="w-full h-9">
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  {mode === "login" ? "Signing in..." : "Creating workspace..."}
                </>
              ) : mode === "login" ? (
                "Sign In"
              ) : (
                "Create Workspace"
              )}
            </Button>
          </form>
        </div>
      </main>
    </div>
  );
}
