import { Menu, Moon, Sun } from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useSystemHealth } from "@/hooks/use-system-health";
import { useTheme } from "@/hooks/use-theme";
import { cn, formatUptime } from "@/lib/utils";

interface TopBarProps {
  title: string;
  subtitle: string;
  onOpenMobileMenu: () => void;
}

export function TopBar({ title, subtitle, onOpenMobileMenu }: TopBarProps) {
  const { data: health, isLoading, isError } = useSystemHealth();
  const { resolvedTheme, toggleTheme } = useTheme();

  const statusTone = isLoading
    ? "bg-status-warn"
    : isError || !health
      ? "bg-status-err"
      : "bg-status-ok";

  const statusText = isLoading
    ? "Checking API..."
    : isError || !health
      ? "API Offline"
      : `API Online · v${health.version}`;

  const compactStatusText = isLoading
    ? "Checking..."
    : isError || !health
      ? "Offline"
      : "API Online";

  const statusTooltip = health
    ? `${health.service} (${health.environment}) · Uptime ${formatUptime(health.uptime_seconds)}`
    : isError
      ? "Cannot reach FastAPI backend at /api/v1/health"
      : "Checking FastAPI liveness endpoint";

  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border bg-surface px-3 sm:gap-3 sm:px-5">
      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <Button
          variant="ghost"
          size="icon"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="h-8 w-8 md:hidden"
        >
          <Menu className="h-4 w-4" />
        </Button>
        <h1 className="truncate text-[14px] font-semibold tracking-tight text-fg" title={subtitle}>
          {title}
        </h1>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <Tooltip delayDuration={150}>
          <TooltipTrigger asChild>
            <Link
              to="/settings"
              className="inline-flex items-center gap-1.5 rounded-full px-2 py-1 text-[11px] font-medium text-fg-muted transition-colors hover:bg-hover hover:text-fg"
            >
              <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", statusTone)} />
              <span className="sm:hidden" aria-hidden="true">
                {compactStatusText}
              </span>
              <span className="sr-only sm:not-sr-only">{statusText}</span>
            </Link>
          </TooltipTrigger>
          <TooltipContent side="bottom">{statusTooltip}</TooltipContent>
        </Tooltip>

        <Button
          variant="ghost"
          size="icon"
          onClick={toggleTheme}
          aria-label="Toggle theme"
          className="h-8 w-8 md:hidden"
        >
          {resolvedTheme === "dark" ? (
            <Sun className="h-4 w-4" />
          ) : (
            <Moon className="h-4 w-4" />
          )}
        </Button>
      </div>
    </header>
  );
}
