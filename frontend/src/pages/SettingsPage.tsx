import { Building2, Laptop, Moon, Sun } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { useAuth } from "@/hooks/use-auth";
import { useTheme, type ThemePreference } from "@/hooks/use-theme";
import { cn } from "@/lib/utils";

const THEME_OPTIONS: {
  value: ThemePreference;
  label: string;
  icon: typeof Sun;
}[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Laptop },
];

export function SettingsPage() {
  const { user } = useAuth();
  const { theme, setTheme } = useTheme();

  return (
    <div className="mx-auto max-w-4xl space-y-4 p-4 sm:p-6">
      <section className="rounded-xl border border-border bg-surface p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 flex-1 items-start gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">
              <Building2 className="h-4 w-4" />
            </div>
            <div className="min-w-0 flex-1">
              <p className="break-words text-[13.5px] font-semibold text-fg">
                {user?.organization_name ?? "Workspace"}
              </p>
              <p className="truncate text-[12px] text-fg-muted">
                {user?.full_name ?? "Signed in user"} ·{" "}
                {user?.email ?? "No email"}
              </p>
            </div>
          </div>
          {user?.role ? (
            <Badge variant="outline" className="shrink-0 capitalize">
              {user.role}
            </Badge>
          ) : null}
        </div>
      </section>

      <section className="rounded-xl border border-border bg-surface p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-[13.5px] font-semibold text-fg">Appearance</h3>
            <p className="text-[12px] text-fg-muted">
              Choose light, dark, or system theme.
            </p>
          </div>
          <div className="inline-flex max-w-full flex-wrap self-start rounded-md border border-border bg-subtle p-0.5 sm:self-center">
            {THEME_OPTIONS.map((option) => {
              const active = theme === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  onClick={() => setTheme(option.value)}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-sm px-2.5 py-1 text-[12px] font-medium transition-colors cursor-pointer",
                    active
                      ? "bg-surface text-fg shadow-xs"
                      : "text-fg-muted hover:text-fg",
                  )}
                >
                  <option.icon className="h-3.5 w-3.5" />
                  <span>{option.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
