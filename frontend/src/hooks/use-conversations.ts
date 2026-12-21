import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiClientError, apiFetch } from "@/lib/api-client";
import type {
  ConversationDetail,
  ConversationListResponse,
  ConversationSummary,
  CreateConversationPayload,
  CreateMessagePayload,
  MessageRead,
  UpdateConversationPayload,
} from "@/types/api";

export const conversationKeys = {
  all: ["conversations"] as const,
  lists: () => [...conversationKeys.all, "list"] as const,
  list: (search?: string) => [...conversationKeys.lists(), search ?? ""] as const,
  details: () => [...conversationKeys.all, "detail"] as const,
  detail: (id: string) => [...conversationKeys.details(), id] as const,
};

export function useConversations(search?: string) {
  const query = search?.trim();
  const path = query
    ? `/api/v1/conversations?search=${encodeURIComponent(query)}`
    : "/api/v1/conversations";

  return useQuery<ConversationListResponse, ApiClientError>({
    queryKey: conversationKeys.list(query),
    queryFn: () => apiFetch<ConversationListResponse>(path),
  });
}

export function useConversation(conversationId?: string) {
  return useQuery<ConversationDetail, ApiClientError>({
    queryKey: conversationKeys.detail(conversationId ?? ""),
    queryFn: () => apiFetch<ConversationDetail>(`/api/v1/conversations/${conversationId}`),
    enabled: Boolean(conversationId),
  });
}

export function useCreateConversation() {
  const queryClient = useQueryClient();
  return useMutation<ConversationSummary, ApiClientError, CreateConversationPayload | void>({
    mutationFn: (payload) =>
      apiFetch<ConversationSummary>("/api/v1/conversations", {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: conversationKeys.lists() });
    },
  });
}

export function useRenameConversation() {
  const queryClient = useQueryClient();
  return useMutation<
    ConversationSummary,
    ApiClientError,
    { conversationId: string; payload: UpdateConversationPayload }
  >({
    mutationFn: ({ conversationId, payload }) =>
      apiFetch<ConversationSummary>(`/api/v1/conversations/${conversationId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: conversationKeys.lists() });
      void queryClient.invalidateQueries({
        queryKey: conversationKeys.detail(updated.id),
      });
    },
  });
}

export function useDeleteConversation() {
  const queryClient = useQueryClient();
  return useMutation<void, ApiClientError, string>({
    mutationFn: (conversationId) =>
      apiFetch<void>(`/api/v1/conversations/${conversationId}`, {
        method: "DELETE",
      }),
    onSuccess: (_data, conversationId) => {
      void queryClient.invalidateQueries({ queryKey: conversationKeys.lists() });
      queryClient.removeQueries({
        queryKey: conversationKeys.detail(conversationId),
      });
    },
  });
}

export function useAppendMessage(conversationId?: string) {
  const queryClient = useQueryClient();
  return useMutation<MessageRead, ApiClientError, CreateMessagePayload>({
    mutationFn: (payload) => {
      if (!conversationId) {
        throw new Error("Cannot append message without an active conversation");
      }
      return apiFetch<MessageRead>(`/api/v1/conversations/${conversationId}/messages`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: conversationKeys.lists() });
      if (conversationId) {
        void queryClient.invalidateQueries({
          queryKey: conversationKeys.detail(conversationId),
        });
      }
    },
  });
}
