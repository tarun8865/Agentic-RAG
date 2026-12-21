import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  BrainCircuit,
  Check,
  Copy,
  Cpu,
  ExternalLink,
  FileText,
  Globe,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  Pencil,
  SendHorizontal,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";

import { MarkdownContent } from "@/components/chat/MarkdownContent";
import { ErrorState, LoadingState } from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useChatStream, useLLMModels } from "@/hooks/use-chat";
import {
  useConversation,
  useRenameConversation,
} from "@/hooks/use-conversations";
import { useUploadDocument } from "@/hooks/use-documents";
import { cn } from "@/lib/utils";

type SourceScope = "documents" | "liveApis" | "memory";

const RETRIEVAL_PILLARS: {
  id: SourceScope;
  label: string;
  icon: typeof FileText;
}[] = [
  { id: "documents", label: "Documents", icon: FileText },
  { id: "liveApis", label: "Live APIs", icon: Globe },
  { id: "memory", label: "Memory", icon: BrainCircuit },
];

const STARTER_PROMPTS = [
  {
    label: "Summarize uploaded docs",
    prompt: "Summarize the key concepts and architecture details from my uploaded documents.",
  },
  {
    label: "Check live weather",
    prompt: "What is the current weather in Gurgaon?",
  },
  {
    label: "Convert live FX rate",
    prompt: "Convert 100 EUR to USD using today's exchange rate.",
  },
  {
    label: "Recall my preferences",
    prompt: "What preferences or facts do you remember about my workspace?",
  },
];

export function ChatWorkspacePage() {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();

  const [prompt, setPrompt] = useState("");
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [mobileInspectorOpen, setMobileInspectorOpen] = useState(false);
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null);
  const [isEditingTitle, setIsEditingTitle] = useState(false);
  const [draftTitle, setDraftTitle] = useState("");
  const [enabledScopes, setEnabledScopes] = useState<Record<SourceScope, boolean>>({
    documents: true,
    liveApis: true,
    memory: true,
  });

  const bottomAnchorRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [recentUpload, setRecentUpload] = useState<{
    id: string;
    filename: string;
    chunkCount: number;
  } | null>(null);

  const modelsQuery = useLLMModels();
  const uploadDocument = useUploadDocument();
  const conversationQuery = useConversation(conversationId);
  const renameConversation = useRenameConversation();
  const chatStream = useChatStream();

  const availableModels = modelsQuery.data?.models ?? [];
  const defaultModel = modelsQuery.data?.default_model ?? "gemma3:1B";
  const effectiveModel =
    selectedModel ||
    (availableModels.some((m) => m.name === defaultModel)
      ? defaultModel
      : availableModels[0]?.name || defaultModel);

  useEffect(() => {
    setIsEditingTitle(false);
    setDraftTitle(conversationQuery.data?.title ?? "");
  }, [conversationId, conversationQuery.data?.title]);

  useEffect(() => {
    if (chatStream.isStreaming || chatStream.streamingContent) {
      bottomAnchorRef.current?.scrollIntoView?.({
        behavior: "smooth",
        block: "end",
      });
    }
  }, [chatStream.isStreaming, chatStream.streamingContent]);

  const toggleScope = (scope: SourceScope) => {
    setEnabledScopes((prev) => ({ ...prev, [scope]: !prev[scope] }));
  };

  const handleCopyResponse = async (messageId: string, content: string) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedMessageId(messageId);
      setTimeout(() => {
        setCopiedMessageId((current) =>
          current === messageId ? null : current,
        );
      }, 1500);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  const applyStarterPrompt = (starterText: string) => {
    setPrompt(starterText);
    composerRef.current?.focus();
  };

  const handleChatFileUpload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) {
      return;
    }
    try {
      const uploaded = await uploadDocument.mutateAsync(file);
      setRecentUpload({
        id: uploaded.id,
        filename: uploaded.filename,
        chunkCount: uploaded.chunk_count,
      });
      setEnabledScopes((prev) => ({ ...prev, documents: true }));
    } catch {
      // Surfaced cleanly via uploadDocument.error.
    }
  };

  const handleRenameSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!conversationId || !draftTitle.trim()) {
      return;
    }
    try {
      await renameConversation.mutateAsync({
        conversationId,
        payload: { title: draftTitle.trim() },
      });
      setIsEditingTitle(false);
    } catch {
      // Retain draft title in edit mode if rename fails.
    }
  };

  const submitPrompt = async () => {
    const content = prompt.trim();
    if (!content || chatStream.isStreaming) {
      return;
    }
    setPrompt("");
    await chatStream.sendMessage({
      conversation_id: conversationId ?? null,
      message: content,
      model: effectiveModel,
      use_documents: enabledScopes.documents,
      use_live_apis: enabledScopes.liveApis,
      use_memory: enabledScopes.memory,
      use_agent: true,
      onConversationCreated: (newId) => {
        navigate(`/chat/${newId}`, { replace: true });
      },
    });
  };

  const handleFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitPrompt();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitPrompt();
    }
  };

  const activeConversation = conversationQuery.data;
  const messages = activeConversation?.messages ?? [];
  const isStreamingThisThread =
    chatStream.isStreaming &&
    (!conversationId ||
      chatStream.activeConversationId === null ||
      chatStream.activeConversationId === conversationId);

  const showPendingUser = Boolean(
    isStreamingThisThread &&
      chatStream.pendingUserMessage &&
      (!chatStream.pendingUserMessageId ||
        !messages.some((m) => m.id === chatStream.pendingUserMessageId)),
  );

  const hasVisibleMessages =
    messages.length > 0 || showPendingUser || isStreamingThisThread;

  const latestPersistedCitations =
    [...messages]
      .reverse()
      .find((msg) => msg.role === "assistant" && msg.citations.length > 0)
      ?.citations ?? [];

  const activeCitations = (
    isStreamingThisThread && chatStream.streamingCitations.length > 0
      ? chatStream.streamingCitations
      : latestPersistedCitations
  ).filter((citation) => citation.source_type !== "memory");

  const renderInspectorContent = () => (
    <div className="flex-1 space-y-4 overflow-y-auto p-4">
      {activeCitations.length > 0 ? (
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
            Retrieved Sources ({activeCitations.length})
          </p>
          {activeCitations.map((citation, idx) => {
            const pageNum =
              typeof citation.metadata?.page_number === "number"
                ? `Page ${citation.metadata.page_number}`
                : null;
            return (
              <div
                key={`inspector-cit-${idx}`}
                className="space-y-1 rounded-lg border border-border bg-surface p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  {citation.url ? (
                    <a
                      href={citation.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex min-w-0 items-center gap-1 truncate text-[12px] font-medium text-fg hover:text-primary hover:underline"
                    >
                      <span className="truncate">
                        [{idx + 1}] {citation.title}
                      </span>
                      <ExternalLink className="h-3 w-3 shrink-0" />
                    </a>
                  ) : (
                    <p className="truncate text-[12px] font-medium text-fg">
                      [{idx + 1}] {citation.title}
                    </p>
                  )}
                  {pageNum ? (
                    <Badge variant="neutral" className="shrink-0 font-mono text-[10px]">
                      {pageNum}
                    </Badge>
                  ) : null}
                </div>
                {citation.snippet ? (
                  <p className="line-clamp-3 text-[11.5px] leading-relaxed text-fg-muted">
                    {citation.snippet}
                  </p>
                ) : null}
              </div>
            );
          })}
        </div>
      ) : (
        <div className="rounded-lg border border-dashed border-border p-3.5 text-[12px] leading-relaxed text-fg-muted">
          Sources used in the latest answer will appear here.
        </div>
      )}
    </div>
  );

  return (
    <div className="flex h-full min-h-0">
      {/* Main Conversation Pane */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sub-toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-app px-3 py-2 sm:px-4">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            {conversationId && activeConversation ? (
              isEditingTitle ? (
                <form
                  onSubmit={handleRenameSubmit}
                  className="flex min-w-0 flex-1 items-center gap-1.5"
                >
                  <Input
                    value={draftTitle}
                    onChange={(event) => setDraftTitle(event.target.value)}
                    aria-label="Conversation title"
                    className="h-7 w-full min-w-0 max-w-60 text-xs"
                    autoFocus
                  />
                  <Button
                    type="submit"
                    size="icon"
                    variant="ghost"
                    className="h-7 w-7"
                    aria-label="Save title"
                    disabled={renameConversation.isPending}
                  >
                    <Check className="h-3.5 w-3.5 text-status-ok" />
                  </Button>
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    className="h-7 w-7"
                    aria-label="Cancel rename"
                    onClick={() => setIsEditingTitle(false)}
                  >
                    <X className="h-3.5 w-3.5" />
                  </Button>
                </form>
              ) : (
                <div className="group flex min-w-0 items-center gap-1.5">
                  <span className="truncate text-[13px] font-medium text-fg">
                    {activeConversation.title}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setDraftTitle(activeConversation.title);
                      setIsEditingTitle(true);
                    }}
                    aria-label="Rename conversation"
                    className="cursor-pointer rounded p-1 text-fg-subtle opacity-60 transition-opacity hover:bg-hover hover:text-fg group-hover:opacity-100"
                  >
                    <Pencil className="h-3 w-3" />
                  </button>
                </div>
              )
            ) : (
              <span className="text-[12.5px] font-medium text-fg-muted">
                New conversation
              </span>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <div className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-1 sm:px-2.5">
              <Cpu className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
              <select
                aria-label="Select LLM model"
                value={effectiveModel}
                onChange={(event) => setSelectedModel(event.target.value)}
                disabled={chatStream.isStreaming}
                className="max-w-32 truncate bg-transparent font-mono text-[11.5px] font-medium text-fg focus:outline-none cursor-pointer sm:max-w-48 lg:max-w-none"
              >
                {availableModels.length > 0 ? (
                  availableModels.map((model) => (
                    <option key={model.name} value={model.name}>
                      {model.name}
                    </option>
                  ))
                ) : (
                  <option value={defaultModel}>{defaultModel}</option>
                )}
              </select>
            </div>

            {activeCitations.length > 0 ? (
              <>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setMobileInspectorOpen(true)}
                  className="lg:hidden"
                >
                  <PanelRightOpen className="h-3.5 w-3.5" />
                  Sources
                </Button>

                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setInspectorOpen((prev) => !prev)}
                  className="hidden lg:inline-flex"
                >
                  {inspectorOpen ? (
                    <>
                      <PanelRightClose className="h-3.5 w-3.5" />
                      Hide Sources
                    </>
                  ) : (
                    <>
                      <PanelRightOpen className="h-3.5 w-3.5" />
                      Sources ({activeCitations.length})
                    </>
                  )}
                </Button>
              </>
            ) : null}
          </div>
        </div>

        {/* Thread Viewport */}
        <div className="flex flex-1 flex-col overflow-x-hidden overflow-y-auto px-3 py-4 sm:px-4 sm:py-6">
          {conversationId && conversationQuery.isLoading && !isStreamingThisThread ? (
            <div className="mx-auto w-full max-w-3xl">
              <LoadingState label="Loading conversation history..." />
            </div>
          ) : conversationId && conversationQuery.isError ? (
            <div className="mx-auto w-full max-w-3xl">
              <ErrorState
                title="Unable to load conversation"
                message={conversationQuery.error.message}
                onRetry={() => void conversationQuery.refetch()}
              />
            </div>
          ) : hasVisibleMessages ? (
            <div className="mx-auto w-full max-w-3xl space-y-6">
              {messages.map((msg) => {
                const isUser = msg.role === "user";
                const isCopied = copiedMessageId === msg.id;
                const visibleCitations = msg.citations.filter(
                  (citation) => citation.source_type !== "memory",
                );

                if (isUser) {
                  return (
                    <div key={msg.id} className="flex justify-end">
                      <div className="max-w-[90%] break-words rounded-2xl bg-subtle px-3.5 py-2.5 text-[14px] leading-relaxed text-fg sm:max-w-[82%] sm:px-4">
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                      </div>
                    </div>
                  );
                }

                return (
                  <div key={msg.id} className="group space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary-soft text-primary">
                          <Sparkles className="h-3.5 w-3.5" />
                        </span>
                        <span className="text-[13px] font-semibold text-fg">
                          Nexus AI
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          void handleCopyResponse(msg.id, msg.content)
                        }
                        aria-label="Copy response"
                        className="inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-1 text-[11px] text-fg-subtle opacity-100 transition-opacity hover:bg-hover hover:text-fg focus:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                      >
                        {isCopied ? (
                          <>
                            <Check className="h-3 w-3 text-status-ok" />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-3 w-3" />
                            Copy
                          </>
                        )}
                      </button>
                    </div>

                    <div className="min-w-0 space-y-3 pl-0 sm:pl-8">
                      <MarkdownContent content={msg.content} />

                      {visibleCitations.length > 0 ? (
                        <div className="flex flex-wrap items-center gap-1.5 pt-1">
                          {visibleCitations.map((citation, idx) => {
                            const pageNum =
                              typeof citation.metadata?.page_number === "number"
                                ? ` · p.${citation.metadata.page_number}`
                                : "";
                            return (
                              <span
                                key={`${msg.id}-cit-${idx}`}
                                title={citation.snippet ?? citation.title}
                                className="inline-flex max-w-full items-center gap-1 rounded-full border border-border bg-surface px-2.5 py-0.5 text-[11.5px] text-fg-muted transition-colors hover:border-border-strong"
                              >
                                {citation.source_type === "document" ? (
                                  <FileText className="h-3 w-3 text-primary" />
                                ) : (
                                  <Globe className="h-3 w-3 text-primary" />
                                )}
                                <span className="font-mono text-[10px] text-primary">
                                  [{idx + 1}]
                                </span>
                                {citation.url ? (
                                  <a
                                    href={citation.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex max-w-40 items-center gap-1 truncate font-medium text-fg hover:text-primary hover:underline sm:max-w-52"
                                  >
                                    <span className="truncate">
                                      {citation.title}
                                    </span>
                                    <ExternalLink className="h-2.5 w-2.5 shrink-0" />
                                  </a>
                                ) : (
                                  <span className="max-w-40 truncate font-medium text-fg sm:max-w-52">
                                    {citation.title}
                                  </span>
                                )}
                                {pageNum ? (
                                  <span className="font-mono text-[10px] text-fg-subtle">
                                    {pageNum}
                                  </span>
                                ) : null}
                              </span>
                            );
                          })}
                        </div>
                      ) : null}
                    </div>
                  </div>
                );
              })}

              {showPendingUser && chatStream.pendingUserMessage ? (
                <div className="flex justify-end">
                  <div className="max-w-[90%] break-words rounded-2xl bg-subtle px-3.5 py-2.5 text-[14px] leading-relaxed text-fg sm:max-w-[82%] sm:px-4">
                    <p className="whitespace-pre-wrap">
                      {chatStream.pendingUserMessage}
                    </p>
                  </div>
                </div>
              ) : null}

              {isStreamingThisThread ? (
                <div className="space-y-2.5">
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary-soft text-primary">
                      <Sparkles className="h-3.5 w-3.5" />
                    </span>
                    <span className="text-[13px] font-semibold text-fg">
                      Nexus AI
                    </span>
                    <Loader2 className="h-3 w-3 animate-spin text-primary" />
                  </div>
                  <div className="min-w-0 pl-0 sm:pl-8">
                    {chatStream.streamingContent ? (
                      <MarkdownContent content={chatStream.streamingContent} />
                    ) : (
                      <p className="text-[13px] text-fg-muted">
                        Thinking...
                      </p>
                    )}
                  </div>
                </div>
              ) : null}

              <div ref={bottomAnchorRef} />
            </div>
          ) : conversationId ? (
            <div className="mx-auto my-auto max-w-md space-y-2 text-center">
              <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-primary-soft text-primary">
                <Sparkles className="h-5 w-5" />
              </div>
              <h2 className="text-base font-semibold text-fg">
                Ready for your question
              </h2>
              <p className="text-[13px] text-fg-muted">
                Ask anything or upload a document below to begin.
              </p>
            </div>
          ) : (
            <div className="mx-auto my-auto flex w-full max-w-xl flex-col items-center space-y-6 text-center">
              <div className="space-y-2">
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-primary-soft text-primary">
                  <Sparkles className="h-5 w-5" />
                </div>
                <h2 className="text-xl font-semibold tracking-tight text-fg sm:text-2xl">
                  How can I help you today?
                </h2>
                <p className="text-[13px] text-fg-muted">
                  Ask across your uploaded documents, live APIs, and workspace memory.
                </p>
              </div>

              <div className="flex flex-wrap justify-center gap-2">
                {STARTER_PROMPTS.map((starter) => (
                  <button
                    key={starter.label}
                    type="button"
                    onClick={() => applyStarterPrompt(starter.prompt)}
                    className="cursor-pointer rounded-full border border-border bg-surface px-3.5 py-1.5 text-[12.5px] font-medium text-fg-muted transition-colors hover:border-primary/40 hover:bg-subtle hover:text-fg"
                  >
                    {starter.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Prompt Composer */}
        <div className="px-3 pb-3 pt-2 sm:px-4 sm:pb-4">
          {uploadDocument.isError ? (
            <div className="mx-auto mb-2 max-w-3xl">
              <ErrorState
                title="Document upload failed"
                message={uploadDocument.error.message}
                onRetry={() => uploadDocument.reset()}
              />
            </div>
          ) : null}

          {recentUpload ? (
            <div className="mx-auto mb-2 flex max-w-3xl items-center justify-between gap-2 rounded-lg border border-status-ok/30 bg-status-ok-soft/40 px-3 py-1.5 text-[11.5px] text-fg">
              <span className="flex min-w-0 items-center gap-1.5">
                <FileText className="h-3.5 w-3.5 shrink-0 text-status-ok" />
                <span className="truncate">
                  Added <strong>{recentUpload.filename}</strong>
                </span>
              </span>
              <button
                type="button"
                aria-label="Dismiss upload notice"
                onClick={() => setRecentUpload(null)}
                className="ml-2 cursor-pointer text-fg-muted hover:text-fg"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : null}

          {chatStream.streamError ? (
            <div className="mx-auto mb-2 max-w-3xl">
              <ErrorState
                title="Streaming error"
                message={chatStream.streamError}
                onRetry={chatStream.clearError}
              />
            </div>
          ) : null}

          {modelsQuery.data && !modelsQuery.data.reachable ? (
            <div className="mx-auto mb-2 max-w-3xl rounded-lg border border-status-warn/30 bg-status-warn-soft/50 px-3 py-1.5 text-[11.5px] text-fg-muted">
              Ollama runtime is offline. Start Ollama before sending a message.
            </div>
          ) : null}

          <form
            onSubmit={handleFormSubmit}
            className="mx-auto max-w-3xl rounded-2xl border border-border bg-surface p-2.5 shadow-xs transition-shadow focus-within:border-primary/50 focus-within:ring-2 focus-within:ring-primary/10 sm:p-3"
          >
            <textarea
              ref={composerRef}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={handleKeyDown}
              rows={2}
              placeholder="Message Nexus AI..."
              aria-label="Prompt composer"
              disabled={chatStream.isStreaming}
              className="w-full resize-none bg-transparent px-1 py-0.5 text-[14px] leading-relaxed text-fg placeholder:text-fg-subtle focus:outline-none disabled:opacity-60"
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 pt-1.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.docx,.txt"
                  onChange={(event) => void handleChatFileUpload(event)}
                  className="hidden"
                  aria-label="Upload document in chat"
                />
                <button
                  type="button"
                  disabled={uploadDocument.isPending || chatStream.isStreaming}
                  onClick={() => fileInputRef.current?.click()}
                  title="Upload PDF, DOCX, or TXT"
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-2.5 py-1 text-[11.5px] font-medium text-fg-muted transition-colors hover:bg-subtle hover:text-fg disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {uploadDocument.isPending ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
                  ) : (
                    <Paperclip className="h-3.5 w-3.5" />
                  )}
                  <span>
                    {uploadDocument.isPending ? "Indexing..." : "Upload Doc"}
                  </span>
                </button>

                {RETRIEVAL_PILLARS.map((pillar) => {
                  const active = enabledScopes[pillar.id];
                  return (
                    <button
                      key={pillar.id}
                      type="button"
                      onClick={() => toggleScope(pillar.id)}
                      aria-pressed={active}
                      title={`${active ? "Disable" : "Enable"} ${pillar.label}`}
                      className={cn(
                        "inline-flex cursor-pointer items-center gap-1.5 rounded-full px-2.5 py-1 text-[11.5px] font-medium transition-colors",
                        active
                          ? "bg-primary-soft text-primary"
                          : "text-fg-subtle hover:bg-subtle hover:text-fg",
                      )}
                    >
                      <pillar.icon className="h-3 w-3" />
                      <span>{pillar.label}</span>
                    </button>
                  );
                })}
              </div>

              <div className="ml-auto shrink-0">
                {chatStream.isStreaming ? (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={chatStream.stopStreaming}
                    className="rounded-lg"
                  >
                    <Square className="h-3 w-3 fill-current" />
                    Stop
                  </Button>
                ) : (
                  <Button
                    type="submit"
                    size="sm"
                    disabled={!prompt.trim()}
                    className="rounded-lg"
                  >
                    <SendHorizontal className="h-3.5 w-3.5" />
                    Send
                  </Button>
                )}
              </div>
            </div>
          </form>
        </div>
      </div>

      {/* Desktop Right Context & Sources Inspector */}
      {inspectorOpen ? (
        <aside className="hidden w-80 shrink-0 flex-col border-l border-border bg-surface/50 lg:flex">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <h3 className="text-[11.5px] font-semibold uppercase tracking-wider text-fg-muted">
              Context &amp; Citations
            </h3>
            <span className="font-mono text-[10.5px] text-fg-subtle">
              {activeCitations.length} source(s)
            </span>
          </div>
          {renderInspectorContent()}
        </aside>
      ) : null}

      {/* Mobile & Tablet Sources Slide-Over */}
      {mobileInspectorOpen ? (
        <div className="fixed inset-0 z-50 flex justify-end lg:hidden">
          <div
            className="fixed inset-0 bg-black/40 backdrop-blur-[1px]"
            onClick={() => setMobileInspectorOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 flex h-full w-80 max-w-[90vw] flex-col border-l border-border bg-app shadow-lg">
            <div className="flex items-center justify-between border-b border-border bg-surface px-4 py-3">
              <h3 className="text-[12px] font-semibold uppercase tracking-wider text-fg-muted">
                Context &amp; Citations
              </h3>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close sources inspector"
                onClick={() => setMobileInspectorOpen(false)}
                className="h-7 w-7"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            {renderInspectorContent()}
          </aside>
        </div>
      ) : null}
    </div>
  );
}
