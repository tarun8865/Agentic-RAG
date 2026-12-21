import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiClientError, apiFetch } from "@/lib/api-client";
import type {
  MemoryConsolidateResponse,
  MemoryCreateRequest,
  MemoryListResponse,
  MemoryRecordRead,
  MemorySearchRequest,
  MemorySearchResponse,
  MemoryType,
  MemoryUpdateRequest,
  ShortTermMemoryResponse,
} from "@/types/api";

export const memoryKeys = {
  all: ["memory"] as const,
  shortTerm: () => [...memoryKeys.all, "short-term"] as const,
  lists: () => [...memoryKeys.all, "list"] as const,
  list: (memoryType?: MemoryType, search?: string) =>
    [...memoryKeys.lists(), memoryType ?? "all", search ?? ""] as const,
};

export function useShortTermMemory(enabled = true) {
  return useQuery<ShortTermMemoryResponse, ApiClientError>({
    queryKey: memoryKeys.shortTerm(),
    queryFn: () => apiFetch<ShortTermMemoryResponse>("/api/v1/memory/short-term"),
    enabled,
  });
}

export function useMemories(memoryType?: MemoryType, search?: string, enabled = true) {
  const params = new URLSearchParams();
  if (memoryType) {
    params.set("memory_type", memoryType);
  }
  const trimmed = search?.trim();
  if (trimmed) {
    params.set("search", trimmed);
  }
  const qs = params.toString();
  const path = qs ? `/api/v1/memory?${qs}` : "/api/v1/memory";

  return useQuery<MemoryListResponse, ApiClientError>({
    queryKey: memoryKeys.list(memoryType, trimmed),
    queryFn: () => apiFetch<MemoryListResponse>(path),
    enabled,
  });
}

export function useCreateMemory() {
  const queryClient = useQueryClient();
  return useMutation<MemoryRecordRead, ApiClientError, MemoryCreateRequest>({
    mutationFn: (payload) =>
      apiFetch<MemoryRecordRead>("/api/v1/memory", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: memoryKeys.all });
    },
  });
}

export function useSearchMemories() {
  return useMutation<MemorySearchResponse, ApiClientError, MemorySearchRequest>({
    mutationFn: (payload) =>
      apiFetch<MemorySearchResponse>("/api/v1/memory/search", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  });
}

export function useConsolidateConversation() {
  const queryClient = useQueryClient();
  return useMutation<MemoryConsolidateResponse, ApiClientError, string>({
    mutationFn: (conversationId) =>
      apiFetch<MemoryConsolidateResponse>(
        `/api/v1/memory/consolidate/${encodeURIComponent(conversationId)}`,
        { method: "POST" },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: memoryKeys.all });
    },
  });
}

export function useUpdateMemory() {
  const queryClient = useQueryClient();
  return useMutation<
    MemoryRecordRead,
    ApiClientError,
    { memoryId: string; payload: MemoryUpdateRequest }
  >({
    mutationFn: ({ memoryId, payload }) =>
      apiFetch<MemoryRecordRead>(`/api/v1/memory/${encodeURIComponent(memoryId)}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: memoryKeys.all });
    },
  });
}

export function useDeleteMemory() {
  const queryClient = useQueryClient();
  return useMutation<void, ApiClientError, string>({
    mutationFn: (memoryId) =>
      apiFetch<void>(`/api/v1/memory/${encodeURIComponent(memoryId)}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: memoryKeys.all });
    },
  });
}
