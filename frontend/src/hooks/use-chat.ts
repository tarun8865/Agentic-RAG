import { useCallback, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { conversationKeys } from "@/hooks/use-conversations";
import { memoryKeys } from "@/hooks/use-memory";
import {
  ApiClientError,
  apiFetch,
  buildApiUrl,
  buildAuthHeaders,
  notifyUnauthorized,
  parseApiError,
} from "@/lib/api-client";
import type {
  AgentTraceSummary,
  ChatDeltaEvent,
  ChatDoneEvent,
  ChatErrorEvent,
  ChatMetaEvent,
  ChatStreamRequest,
  CitationItem,
  LLMModelsResponse,
} from "@/types/api";

export const llmKeys = {
  all: ["llm"] as const,
  models: () => [...llmKeys.all, "models"] as const,
};

export function useLLMModels() {
  return useQuery<LLMModelsResponse, ApiClientError>({
    queryKey: llmKeys.models(),
    queryFn: () => apiFetch<LLMModelsResponse>("/api/v1/llm/models"),
    staleTime: 30_000,
    retry: false,
  });
}

export interface ParsedSseEvent {
  event: string;
  data: string;
}

export function extractSseEvents(buffer: string): {
  events: ParsedSseEvent[];
  remainder: string;
} {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";
  const events: ParsedSseEvent[] = [];

  for (const block of blocks) {
    if (!block.trim()) {
      continue;
    }
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice("event:".length).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice("data:".length).trim());
      }
    }
    if (dataLines.length > 0) {
      events.push({ event: eventName, data: dataLines.join("\n") });
    }
  }

  return { events, remainder };
}

export interface SendStreamOptions extends ChatStreamRequest {
  onConversationCreated?: (conversationId: string) => void;
}

export function useChatStream() {
  const queryClient = useQueryClient();
  const abortControllerRef = useRef<AbortController | null>(null);

  const [isStreaming, setIsStreaming] = useState(false);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [pendingUserMessage, setPendingUserMessage] = useState<string | null>(null);
  const [pendingUserMessageId, setPendingUserMessageId] = useState<string | null>(null);
  const [streamingContent, setStreamingContent] = useState("");
  const [streamingModel, setStreamingModel] = useState<string | null>(null);
  const [streamingCitations, setStreamingCitations] = useState<CitationItem[]>([]);
  const [streamingTrace, setStreamingTrace] = useState<AgentTraceSummary | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);

  const stopStreaming = useCallback(() => {
    abortControllerRef.current?.abort();
  }, []);

  const clearError = useCallback(() => {
    setStreamError(null);
  }, []);

  const sendMessage = useCallback(
    async ({
      conversation_id,
      message,
      model,
      system_prompt,
      temperature,
      use_documents,
      document_ids,
      top_k,
      use_memory,
      memory_top_k,
      use_live_apis,
      use_agent,
      onConversationCreated,
    }: SendStreamOptions): Promise<string | null> => {
      const trimmed = message.trim();
      if (!trimmed || isStreaming) {
        return null;
      }

      const controller = new AbortController();
      abortControllerRef.current = controller;

      setStreamError(null);
      setIsStreaming(true);
      setActiveConversationId(conversation_id ?? null);
      setPendingUserMessage(trimmed);
      setPendingUserMessageId(null);
      setStreamingContent("");
      setStreamingModel(model ?? null);
      setStreamingCitations([]);
      setStreamingTrace(null);

      let resolvedConversationId: string | null = conversation_id ?? null;

      try {
        const headers = buildAuthHeaders({
          "Content-Type": "application/json",
          Accept: "text/event-stream",
        });

        const response = await fetch(buildApiUrl("/api/v1/chat/stream"), {
          method: "POST",
          headers,
          body: JSON.stringify({
            conversation_id: conversation_id ?? null,
            message: trimmed,
            model: model ?? null,
            system_prompt: system_prompt ?? null,
            temperature: temperature ?? 0.3,
            use_documents: use_documents ?? true,
            document_ids: document_ids ?? null,
            top_k: top_k ?? 4,
            use_memory: use_memory ?? true,
            memory_top_k: memory_top_k ?? 4,
            use_live_apis: use_live_apis ?? true,
            use_agent: use_agent ?? true,
          }),
          signal: controller.signal,
        });

        if (!response.ok) {
          if (response.status === 401) {
            notifyUnauthorized();
          }
          throw await parseApiError(response);
        }

        if (!response.body) {
          throw new Error("Streaming response body is unavailable.");
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        const handleParsedEvent = async (parsed: ParsedSseEvent) => {
          if (parsed.event === "meta") {
            const meta = JSON.parse(parsed.data) as ChatMetaEvent;
            resolvedConversationId = meta.conversation_id;
            setActiveConversationId(meta.conversation_id);
            setPendingUserMessageId(meta.user_message_id);
            setStreamingModel(meta.model);
            setStreamingCitations(meta.citations ?? []);
            setStreamingTrace(meta.agent_trace ?? null);
            if (!conversation_id && onConversationCreated) {
              onConversationCreated(meta.conversation_id);
            }
            void queryClient.invalidateQueries({ queryKey: conversationKeys.lists() });
          } else if (parsed.event === "delta") {
            const delta = JSON.parse(parsed.data) as ChatDeltaEvent;
            if (delta.content) {
              setStreamingContent((prev) => prev + delta.content);
            }
          } else if (parsed.event === "done") {
            const done = JSON.parse(parsed.data) as ChatDoneEvent;
            resolvedConversationId = done.conversation_id;
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: conversationKeys.lists() }),
              queryClient.invalidateQueries({ queryKey: memoryKeys.all }),
              queryClient.refetchQueries({
                queryKey: conversationKeys.detail(done.conversation_id),
              }),
            ]);
          } else if (parsed.event === "error") {
            const err = JSON.parse(parsed.data) as ChatErrorEvent;
            setStreamError(err.message);
          }
        };

        while (true) {
          const { value, done } = await reader.read();
          if (done) {
            break;
          }
          buffer += decoder.decode(value, { stream: true });
          const { events, remainder } = extractSseEvents(buffer);
          buffer = remainder;
          for (const evt of events) {
            await handleParsedEvent(evt);
          }
        }

        buffer += decoder.decode();
        if (buffer.trim()) {
          const { events } = extractSseEvents(`${buffer}\n\n`);
          for (const evt of events) {
            await handleParsedEvent(evt);
          }
        }

        return resolvedConversationId;
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          if (resolvedConversationId) {
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: conversationKeys.lists() }),
              queryClient.refetchQueries({
                queryKey: conversationKeys.detail(resolvedConversationId),
              }),
            ]);
          }
          return resolvedConversationId;
        }

        const msg =
          error instanceof Error ? error.message : "Failed to stream response.";
        setStreamError(msg);
        if (resolvedConversationId) {
          void queryClient.invalidateQueries({
            queryKey: conversationKeys.detail(resolvedConversationId),
          });
        }
        return resolvedConversationId;
      } finally {
        abortControllerRef.current = null;
        setIsStreaming(false);
        setPendingUserMessage(null);
        setPendingUserMessageId(null);
        setStreamingContent("");
        setStreamingCitations([]);
        setStreamingTrace(null);
      }
    },
    [isStreaming, queryClient],
  );

  return {
    isStreaming,
    activeConversationId,
    pendingUserMessage,
    pendingUserMessageId,
    streamingContent,
    streamingModel,
    streamingCitations,
    streamingTrace,
    streamError,
    sendMessage,
    stopStreaming,
    clearError,
  };
}
