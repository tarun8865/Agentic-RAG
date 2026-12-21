import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiClientError, apiFetch } from "@/lib/api-client";
import type {
  DocumentDetail,
  DocumentListResponse,
  DocumentSearchRequest,
  DocumentSearchResponse,
} from "@/types/api";

export const documentKeys = {
  all: ["documents"] as const,
  lists: () => [...documentKeys.all, "list"] as const,
  list: (search?: string) => [...documentKeys.lists(), search ?? ""] as const,
  details: () => [...documentKeys.all, "detail"] as const,
  detail: (id: string) => [...documentKeys.details(), id] as const,
};

export function useDocuments(search?: string) {
  const trimmed = search?.trim();
  const path = trimmed
    ? `/api/v1/documents?search=${encodeURIComponent(trimmed)}`
    : "/api/v1/documents";

  return useQuery<DocumentListResponse, ApiClientError>({
    queryKey: documentKeys.list(trimmed),
    queryFn: () => apiFetch<DocumentListResponse>(path),
  });
}

export function useDocumentDetail(documentId?: string | null) {
  return useQuery<DocumentDetail, ApiClientError>({
    queryKey: documentKeys.detail(documentId ?? ""),
    queryFn: () => apiFetch<DocumentDetail>(`/api/v1/documents/${documentId}`),
    enabled: Boolean(documentId),
  });
}

export function useUploadDocument() {
  const queryClient = useQueryClient();
  return useMutation<DocumentDetail, ApiClientError, File>({
    mutationFn: (file) => {
      const formData = new FormData();
      formData.append("file", file);
      return apiFetch<DocumentDetail>("/api/v1/documents/upload", {
        method: "POST",
        body: formData,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: documentKeys.lists() });
    },
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();
  return useMutation<void, ApiClientError, string>({
    mutationFn: (documentId) =>
      apiFetch<void>(`/api/v1/documents/${documentId}`, {
        method: "DELETE",
      }),
    onSuccess: (_data, documentId) => {
      void queryClient.invalidateQueries({ queryKey: documentKeys.lists() });
      queryClient.removeQueries({ queryKey: documentKeys.detail(documentId) });
    },
  });
}

export function useSearchDocuments() {
  return useMutation<
    DocumentSearchResponse,
    ApiClientError,
    DocumentSearchRequest
  >({
    mutationFn: (payload) =>
      apiFetch<DocumentSearchResponse>("/api/v1/documents/search", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  });
}
