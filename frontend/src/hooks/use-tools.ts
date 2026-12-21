import { useMutation, useQuery } from "@tanstack/react-query";

import { ApiClientError, apiFetch } from "@/lib/api-client";
import type { ToolExecutionResult, ToolListResponse } from "@/types/api";

export const toolKeys = {
  all: ["tools"] as const,
  list: () => [...toolKeys.all, "list"] as const,
};

export function useTools() {
  return useQuery<ToolListResponse, ApiClientError>({
    queryKey: toolKeys.list(),
    queryFn: () => apiFetch<ToolListResponse>("/api/v1/tools"),
  });
}

export interface ExecuteToolVariables {
  toolName: string;
  arguments: Record<string, unknown>;
}

export function useExecuteTool() {
  return useMutation<ToolExecutionResult, ApiClientError, ExecuteToolVariables>({
    mutationFn: ({ toolName, arguments: args }) =>
      apiFetch<ToolExecutionResult>(
        `/api/v1/tools/${encodeURIComponent(toolName)}/execute`,
        {
          method: "POST",
          body: JSON.stringify({ arguments: args }),
        },
      ),
  });
}
