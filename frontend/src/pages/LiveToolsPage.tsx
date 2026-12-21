import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  FileSearch,
  Globe,
  KeyRound,
  Play,
  RefreshCw,
  RotateCcw,
} from "lucide-react";

import { ErrorState, LoadingState } from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useExecuteTool, useTools } from "@/hooks/use-tools";
import { cn } from "@/lib/utils";
import type { ToolExecutionResult, ToolMetadata, ToolParameterField } from "@/types/api";

function getDefaultFormValues(tool: ToolMetadata): Record<string, string> {
  const initial: Record<string, string> = {};
  for (const field of tool.parameters) {
    const exampleVal = tool.example_arguments[field.name];
    const seed = exampleVal !== undefined ? exampleVal : field.default;
    if (Array.isArray(seed)) {
      initial[field.name] = seed.join(",");
    } else if (seed !== undefined && seed !== null) {
      initial[field.name] = String(seed);
    } else {
      initial[field.name] = "";
    }
  }
  return initial;
}

function buildTypedArguments(
  tool: ToolMetadata,
  formValues: Record<string, string>,
): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  for (const field of tool.parameters) {
    const raw = (formValues[field.name] ?? "").trim();
    if (!raw) {
      continue;
    }
    if (field.type === "integer") {
      const parsed = Number.parseInt(raw, 10);
      payload[field.name] = Number.isNaN(parsed) ? raw : parsed;
    } else if (field.type === "number") {
      const parsed = Number.parseFloat(raw);
      payload[field.name] = Number.isNaN(parsed) ? raw : parsed;
    } else {
      payload[field.name] = raw;
    }
  }
  return payload;
}

function credentialBadgeVariant(
  mode: ToolMetadata["credential_status"]["mode"],
): "success" | "warning" | "neutral" | "default" {
  switch (mode) {
    case "configured":
      return "success";
    case "demo_key":
      return "warning";
    case "optional_unset":
      return "neutral";
    default:
      return "default";
  }
}

function credentialModeLabel(
  mode: ToolMetadata["credential_status"]["mode"],
): string {
  switch (mode) {
    case "configured":
      return "Configured";
    case "demo_key":
      return "DEMO_KEY";
    case "optional_unset":
      return "Public Mode";
    case "not_required":
      return "No Key Required";
  }
}

function ParameterInput({
  field,
  value,
  onChange,
}: {
  field: ToolParameterField;
  value: string;
  onChange: (nextValue: string) => void;
}) {
  const inputId = `tool-param-${field.name}`;
  return (
    <div className="space-y-1.5">
      <label
        htmlFor={inputId}
        className="flex items-center gap-1.5 text-[12px] font-medium text-fg"
      >
        <span>{field.name}</span>
        {field.required ? (
          <span className="text-[10.5px] font-normal text-primary">*</span>
        ) : null}
      </label>

      {field.enum_values && field.enum_values.length > 0 ? (
        <select
          id={inputId}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="h-9 w-full rounded-md border border-border bg-app px-2.5 text-[13px] text-fg outline-none focus:border-primary"
        >
          {field.enum_values.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={inputId}
          type={
            field.type === "integer" || field.type === "number" ? "number" : "text"
          }
          step={field.type === "number" ? "any" : undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={
            field.default !== undefined && field.default !== null
              ? String(field.default)
              : ""
          }
          className="h-9 w-full rounded-md border border-border bg-app px-2.5 text-[13px] text-fg placeholder:text-fg-subtle outline-none focus:border-primary"
        />
      )}

      <p className="text-[11px] leading-snug text-fg-muted">{field.description}</p>
    </div>
  );
}

export function LiveToolsPage() {
  const toolsQuery = useTools();
  const executeMutation = useExecuteTool();

  const [selectedToolName, setSelectedToolName] = useState<string>("");
  const [showRawJson, setShowRawJson] = useState(false);
  const [formByTool, setFormByTool] = useState<Record<string, Record<string, string>>>({});
  const [resultsByTool, setResultsByTool] = useState<
    Record<string, ToolExecutionResult>
  >({});

  const tools = toolsQuery.data?.items ?? [];

  useEffect(() => {
    if (tools.length === 0) {
      return;
    }
    if (!selectedToolName || !tools.some((t) => t.name === selectedToolName)) {
      setSelectedToolName(tools[0].name);
    }
  }, [selectedToolName, tools]);

  const activeTool = useMemo(
    () => tools.find((item) => item.name === selectedToolName) ?? tools[0] ?? null,
    [selectedToolName, tools],
  );

  const activeFormValues = useMemo(() => {
    if (!activeTool) {
      return {};
    }
    return formByTool[activeTool.name] ?? getDefaultFormValues(activeTool);
  }, [activeTool, formByTool]);

  const activeResult = activeTool ? resultsByTool[activeTool.name] : undefined;

  const updateParam = (fieldName: string, nextValue: string) => {
    if (!activeTool) {
      return;
    }
    setFormByTool((prev) => ({
      ...prev,
      [activeTool.name]: {
        ...(prev[activeTool.name] ?? getDefaultFormValues(activeTool)),
        [fieldName]: nextValue,
      },
    }));
  };

  const resetExample = () => {
    if (!activeTool) {
      return;
    }
    setFormByTool((prev) => ({
      ...prev,
      [activeTool.name]: getDefaultFormValues(activeTool),
    }));
  };

  const handleRunTool = (event: FormEvent) => {
    event.preventDefault();
    if (!activeTool) {
      return;
    }
    const args = buildTypedArguments(activeTool, activeFormValues);
    executeMutation.mutate(
      { toolName: activeTool.name, arguments: args },
      {
        onSuccess: (data) => {
          setResultsByTool((prev) => ({
            ...prev,
            [activeTool.name]: data,
          }));
        },
      },
    );
  };

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold tracking-tight text-fg">
          Available Tools ({tools.length})
        </h2>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void toolsQuery.refetch()}
          disabled={toolsQuery.isFetching}
        >
          <RefreshCw
            className={cn(
              "h-3.5 w-3.5",
              toolsQuery.isFetching && "animate-spin",
            )}
          />
          Refresh
        </Button>
      </div>

      {toolsQuery.isLoading ? (
        <LoadingState label="Loading tools..." />
      ) : toolsQuery.isError ? (
        <ErrorState
          title="Could not load tools"
          message={toolsQuery.error.message}
          onRetry={() => void toolsQuery.refetch()}
          isRetrying={toolsQuery.isFetching}
        />
      ) : tools.length === 0 ? (
        <ErrorState
          title="No tools registered"
          message="Backend reported zero retrieval tools."
          onRetry={() => void toolsQuery.refetch()}
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
          {/* Tool Catalog List */}
          <aside className="grid gap-2 sm:grid-cols-2 lg:grid-cols-1 lg:content-start lg:gap-1.5">
            {tools.map((tool) => {
              const selected = tool.name === activeTool?.name;
              const isDoc = tool.category === "document_rag";
              return (
                <button
                  key={tool.name}
                  type="button"
                  onClick={() => {
                    executeMutation.reset();
                    setSelectedToolName(tool.name);
                    setShowRawJson(false);
                  }}
                  className={cn(
                    "w-full cursor-pointer rounded-xl border p-3 text-left transition-colors",
                    selected
                      ? "border-primary/40 bg-primary-soft/40"
                      : "border-border bg-surface hover:bg-subtle/70",
                  )}
                >
                  <div className="flex items-center gap-2">
                    {isDoc ? (
                      <FileSearch className="h-4 w-4 shrink-0 text-primary" />
                    ) : (
                      <Globe className="h-4 w-4 shrink-0 text-primary" />
                    )}
                    <span className="truncate text-[13px] font-semibold text-fg">
                      {tool.display_name}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11.5px] leading-snug text-fg-muted">
                    {tool.description}
                  </p>
                </button>
              );
            })}
          </aside>

          {/* Active Tool Runner & Output Inspector */}
          {activeTool ? (
            <div className="min-w-0 space-y-4">
              <section className="rounded-xl border border-border bg-surface p-4 sm:p-5">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-4">
                  <div className="space-y-1">
                    <h3 className="text-[15px] font-semibold text-fg">
                      {activeTool.display_name}
                    </h3>
                    <p className="text-[12.5px] text-fg-muted">
                      {activeTool.description}
                    </p>
                  </div>
                  <Badge
                    variant={credentialBadgeVariant(activeTool.credential_status.mode)}
                    className="shrink-0"
                  >
                    {credentialModeLabel(activeTool.credential_status.mode)}
                  </Badge>
                </div>

                {activeTool.credential_status.mode === "demo_key" ||
                activeTool.credential_status.mode === "optional_unset" ? (
                  <div className="mt-4 flex items-center gap-2 rounded-md bg-subtle/70 px-3 py-2 text-[11.5px] text-fg-muted">
                    <KeyRound className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
                    <span>{activeTool.credential_status.detail}</span>
                  </div>
                ) : null}

                {/* Form inputs */}
                <form onSubmit={handleRunTool} className="mt-4 space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    {activeTool.parameters.map((field) => (
                      <ParameterInput
                        key={field.name}
                        field={field}
                        value={activeFormValues[field.name] ?? ""}
                        onChange={(val) => updateParam(field.name, val)}
                      />
                    ))}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={resetExample}
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Load Preset
                    </Button>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={executeMutation.isPending}
                    >
                      <Play className="h-3.5 w-3.5" />
                      {executeMutation.isPending
                        ? "Executing tool..."
                        : `Run ${activeTool.name}`}
                    </Button>
                  </div>
                </form>
              </section>

              {executeMutation.isError ? (
                <ErrorState
                  title="Tool execution failed"
                  message={executeMutation.error.message}
                  onRetry={() => {
                    const args = buildTypedArguments(activeTool, activeFormValues);
                    executeMutation.mutate(
                      { toolName: activeTool.name, arguments: args },
                      {
                        onSuccess: (data) => {
                          setResultsByTool((prev) => ({
                            ...prev,
                            [activeTool.name]: data,
                          }));
                        },
                      },
                    );
                  }}
                  isRetrying={executeMutation.isPending}
                />
              ) : null}

              {activeResult ? (
                <section className="space-y-4 rounded-xl border border-border bg-surface p-4 shadow-2xs sm:p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <CheckCircle2 className="h-4 w-4 text-status-ok" />
                      <h4 className="text-[13.5px] font-semibold text-fg">
                        Tool Response
                      </h4>
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-fg-muted">
                      <span className="inline-flex items-center gap-1 font-mono">
                        <Clock className="h-3 w-3" />
                        {activeResult.latency_ms.toFixed(1)} ms
                      </span>
                      <Badge variant="outline">{activeResult.source_type}</Badge>
                    </div>
                  </div>

                  <div className="rounded-lg border border-primary/20 bg-primary-soft/35 px-4 py-3 text-[13px] leading-relaxed text-fg">
                    {activeResult.summary}
                  </div>

                  {activeResult.citations.length > 0 ? (
                    <div className="space-y-2">
                      <p className="text-[12px] font-semibold text-fg">
                        Verified Source Citations ({activeResult.citations.length})
                      </p>
                      <div className="space-y-2">
                        {activeResult.citations.map((citation, idx) => (
                          <div
                            key={`${citation.title}-${idx}`}
                            className="rounded-lg border border-border bg-subtle/40 p-3"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <p className="min-w-0 break-words text-[12.5px] font-medium text-fg">
                                {citation.title}
                              </p>
                              {citation.url ? (
                                <a
                                  href={citation.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-primary hover:underline"
                                >
                                  Open Source
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              ) : null}
                            </div>
                            {citation.snippet ? (
                              <p className="mt-1 text-[12px] leading-relaxed text-fg-muted">
                                {citation.snippet}
                              </p>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  <div className="border-t border-border pt-3">
                    <button
                      type="button"
                      onClick={() => setShowRawJson((prev) => !prev)}
                      className="inline-flex cursor-pointer items-center gap-1.5 text-[12px] font-medium text-fg-muted hover:text-fg"
                    >
                      {showRawJson ? (
                        <ChevronUp className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5" />
                      )}
                      <span>
                        {showRawJson ? "Hide Raw JSON Payload" : "View Raw JSON Payload"}
                      </span>
                    </button>
                    {showRawJson ? (
                      <pre className="mt-2.5 max-h-72 max-w-full overflow-auto rounded-lg border border-border bg-app p-3 font-mono text-[11.5px] leading-relaxed text-fg-muted">
                        {JSON.stringify(activeResult.data, null, 2)}
                      </pre>
                    ) : null}
                  </div>
                </section>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
