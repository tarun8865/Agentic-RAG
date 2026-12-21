import type { ReactNode } from "react";
import { AlertCircle, Loader2, RefreshCw, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface LoadingStateProps {
  label?: string;
  className?: string;
}

export function LoadingState({
  label = "Loading...",
  className,
}: LoadingStateProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center justify-center gap-2.5 rounded-lg border border-border bg-surface px-4 py-8 text-[13px] text-fg-muted",
        className,
      )}
    >
      <Loader2 className="h-4 w-4 animate-spin text-primary" />
      <span>{label}</span>
    </div>
  );
}

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description: string;
  phaseLabel?: string;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  phaseLabel,
  action,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-dashed border-border bg-surface/70 px-4 py-8 text-center sm:px-6 sm:py-10",
        className,
      )}
    >
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg border border-border bg-subtle text-primary shadow-xs">
        <Icon className="h-4 w-4" />
      </div>
      <div className="mb-1 flex flex-wrap items-center justify-center gap-2">
        <h3 className="text-[14px] font-semibold text-fg">{title}</h3>
        {phaseLabel ? <Badge variant="neutral">{phaseLabel}</Badge> : null}
      </div>
      <p className="max-w-md text-[13px] leading-relaxed text-fg-muted">
        {description}
      </p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

interface ErrorStateProps {
  title?: string;
  message: string;
  meta?: string;
  onRetry?: () => void;
  isRetrying?: boolean;
  className?: string;
}

export function ErrorState({
  title = "Unable to load data",
  message,
  meta,
  onRetry,
  isRetrying = false,
  className,
}: ErrorStateProps) {
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col gap-3 rounded-lg border border-status-err/30 bg-status-err-soft/50 p-4 sm:flex-row sm:items-center sm:justify-between",
        className,
      )}
    >
      <div className="flex min-w-0 items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-status-err" />
        <div className="min-w-0">
          <p className="text-[13px] font-medium text-fg">{title}</p>
          <p className="mt-0.5 break-words text-[12px] text-fg-muted">{message}</p>
          {meta ? (
            <p className="mt-1 break-all font-mono text-[11px] text-fg-subtle">{meta}</p>
          ) : null}
        </div>
      </div>
      {onRetry ? (
        <Button
          size="sm"
          variant="outline"
          onClick={onRetry}
          disabled={isRetrying}
          className="shrink-0 self-start sm:self-center"
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", isRetrying && "animate-spin")}
          />
          Retry
        </Button>
      ) : null}
    </div>
  );
}
