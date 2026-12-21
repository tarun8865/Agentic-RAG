import { useState, type FormEvent } from "react";
import {
  BrainCircuit,
  Check,
  Clock,
  Layers,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";

import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  useConsolidateConversation,
  useCreateMemory,
  useDeleteMemory,
  useMemories,
  useSearchMemories,
  useShortTermMemory,
  useUpdateMemory,
} from "@/hooks/use-memory";
import { cn, formatRelativeTime } from "@/lib/utils";
import type { MemoryCategory, MemoryRecordRead, MemoryType } from "@/types/api";

type MemoryTab = "short_term" | "episodic" | "semantic";

const MEMORY_TABS: {
  id: MemoryTab;
  label: string;
  icon: typeof Clock;
  description: string;
}[] = [
  {
    id: "short_term",
    label: "Short-Term",
    icon: Clock,
    description:
      "Active conversation rolling windows retained per thread and ready for long-term consolidation.",
  },
  {
    id: "episodic",
    label: "Episodic",
    icon: Layers,
    description:
      "Summarized past thread interactions and outcomes recalled across conversations.",
  },
  {
    id: "semantic",
    label: "Semantic",
    icon: Sparkles,
    description:
      "Long-term user preferences, role facts, and domain knowledge stored with pgvector embeddings.",
  },
];

const SEMANTIC_CATEGORIES: MemoryCategory[] = [
  "preference",
  "fact",
  "project",
  "constraint",
];

const EPISODIC_CATEGORIES: MemoryCategory[] = [
  "conversation_summary",
  "task_outcome",
];

function formatCategoryLabel(category: string): string {
  return category
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function MemoryCard({
  record,
  score,
  onSaveEdit,
  onDelete,
  isSaving,
  isDeleting,
}: {
  record: MemoryRecordRead;
  score?: number;
  onSaveEdit: (
    memoryId: string,
    payload: { title: string; content: string; category: MemoryCategory },
  ) => Promise<void>;
  onDelete: (memoryId: string) => Promise<void>;
  isSaving: boolean;
  isDeleting: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(record.title);
  const [content, setContent] = useState(record.content);
  const [category, setCategory] = useState<MemoryCategory>(
    record.category as MemoryCategory,
  );

  const categoryChoices =
    record.memory_type === "episodic"
      ? EPISODIC_CATEGORIES
      : SEMANTIC_CATEGORIES;

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || !content.trim()) {
      return;
    }
    await onSaveEdit(record.id, {
      title: title.trim(),
      content: content.trim(),
      category,
    });
    setEditing(false);
  };

  return (
    <div className="rounded-xl border border-border bg-surface p-4 shadow-2xs space-y-2.5">
      {editing ? (
        <form onSubmit={(e) => void handleSave(e)} className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_180px]">
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Memory title"
              className="h-8 rounded-md border border-border bg-app px-2.5 text-[12.5px] text-fg outline-none focus:border-primary"
            />
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as MemoryCategory)}
              className="h-8 rounded-md border border-border bg-app px-2 text-[12px] text-fg outline-none focus:border-primary"
            >
              {categoryChoices.map((cat) => (
                <option key={cat} value={cat}>
                  {formatCategoryLabel(cat)}
                </option>
              ))}
            </select>
          </div>
          <textarea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            rows={3}
            className="w-full rounded-md border border-border bg-app p-2.5 text-[12.5px] text-fg outline-none focus:border-primary"
          />
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                setTitle(record.title);
                setContent(record.content);
                setEditing(false);
              }}
            >
              <X className="h-3.5 w-3.5" />
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={isSaving}>
              <Check className="h-3.5 w-3.5" />
              Save
            </Button>
          </div>
        </form>
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <p className="break-words text-[13.5px] font-semibold text-fg">{record.title}</p>
              <Badge variant="outline">{formatCategoryLabel(record.category)}</Badge>
              {score !== undefined ? (
                <Badge variant="default" className="font-mono">
                  {Math.round(score * 100)}% match
                </Badge>
              ) : null}
            </div>
            <div className="flex items-center gap-1">
              <Button
                type="button"
                size="icon"
                variant="ghost"
                aria-label={`Edit ${record.title}`}
                onClick={() => setEditing(true)}
                className="h-7 w-7 text-fg-muted hover:text-fg"
              >
                <Pencil className="h-3.5 w-3.5" />
              </Button>
              <Button
                type="button"
                size="icon"
                variant="ghost"
                aria-label={`Delete ${record.title}`}
                disabled={isDeleting}
                onClick={() => void onDelete(record.id)}
                className="h-7 w-7 text-fg-muted hover:text-status-err"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          <p className="break-words text-[12.5px] leading-relaxed text-fg-muted">
            {record.content}
          </p>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-fg-subtle">
            <div className="flex items-center gap-3">
              {record.source_conversation_id ? (
                <Link
                  to={`/chat/${record.source_conversation_id}`}
                  className="font-medium text-primary hover:underline"
                >
                  Source Thread
                </Link>
              ) : null}
            </div>
            <span>Updated {formatRelativeTime(record.updated_at)}</span>
          </div>
        </>
      )}
    </div>
  );
}

export function MemoryPage() {
  const [activeTier, setActiveTier] = useState<MemoryTab>("short_term");
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newCategory, setNewCategory] = useState<MemoryCategory>("preference");
  const [searchQuery, setSearchQuery] = useState("");
  const [consolidateNotice, setConsolidateNotice] = useState<string | null>(
    null,
  );

  const shortTermQuery = useShortTermMemory(activeTier === "short_term");
  const persistentTier: MemoryType =
    activeTier === "episodic" ? "episodic" : "semantic";
  const memoriesQuery = useMemories(
    activeTier === "short_term" ? undefined : persistentTier,
  );
  const createMemory = useCreateMemory();
  const updateMemory = useUpdateMemory();
  const deleteMemory = useDeleteMemory();
  const searchMemories = useSearchMemories();
  const consolidateConversation = useConsolidateConversation();

  const currentTab =
    MEMORY_TABS.find((tab) => tab.id === activeTier) ?? MEMORY_TABS[0];

  const counts = memoriesQuery.data?.counts_by_type ?? {
    episodic: 0,
    semantic: 0,
  };

  const handleTabChange = (nextTab: MemoryTab) => {
    setActiveTier(nextTab);
    setShowCreateForm(false);
    searchMemories.reset();
    if (nextTab === "episodic") {
      setNewCategory("conversation_summary");
    } else if (nextTab === "semantic") {
      setNewCategory("preference");
    }
  };

  const handleCreateSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!newTitle.trim() || !newContent.trim() || activeTier === "short_term") {
      return;
    }
    await createMemory.mutateAsync({
      memory_type: activeTier,
      category: newCategory,
      title: newTitle.trim(),
      content: newContent.trim(),
      importance: 0.85,
    });
    setNewTitle("");
    setNewContent("");
    setShowCreateForm(false);
  };

  const handleVectorSearch = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = searchQuery.trim();
    if (!cleaned || activeTier === "short_term") {
      return;
    }
    searchMemories.mutate({
      query: cleaned,
      memory_types: [activeTier],
      top_k: 8,
      min_score: 0.1,
    });
  };

  const handleConsolidate = async (conversationId: string, title: string) => {
    setConsolidateNotice(null);
    const res = await consolidateConversation.mutateAsync(conversationId);
    setConsolidateNotice(
      `Consolidated "${title}": ${res.created_count} created, ${res.updated_count} updated.`,
    );
  };

  const showingSearchResults =
    activeTier !== "short_term" && Boolean(searchMemories.data);

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Memory tiers"
          className="flex w-full overflow-x-auto rounded-lg border border-border bg-subtle p-1 sm:inline-flex sm:w-auto"
        >
          {MEMORY_TABS.map((tab) => {
            const isSelected = tab.id === activeTier;
            const tabCount =
              tab.id === "episodic"
                ? counts.episodic
                : tab.id === "semantic"
                  ? counts.semantic
                  : undefined;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => handleTabChange(tab.id)}
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors cursor-pointer",
                  isSelected
                    ? "bg-surface text-fg shadow-xs"
                    : "text-fg-muted hover:text-fg",
                )}
              >
                <tab.icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
                {tabCount !== undefined && tabCount > 0 ? (
                  <span className="text-[10.5px] text-fg-subtle">
                    ({tabCount})
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          {activeTier !== "short_term" ? (
            <Button
              type="button"
              size="sm"
              onClick={() => setShowCreateForm((prev) => !prev)}
            >
              <Plus className="h-3.5 w-3.5" />
              Add {currentTab.label} Memory
            </Button>
          ) : null}
          <Button
            type="button"
            size="sm"
            variant="ghost"
            aria-label="Refresh memories"
            onClick={() => {
              void shortTermQuery.refetch();
              void memoriesQuery.refetch();
            }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {consolidateNotice ? (
        <div className="rounded-lg border border-primary/25 bg-primary-soft/35 px-3.5 py-2.5 text-[12.5px] text-fg">
          {consolidateNotice}
        </div>
      ) : null}

      {/* Short-Term Tab */}
      {activeTier === "short_term" ? (
        shortTermQuery.isLoading ? (
          <LoadingState label="Loading session history..." />
        ) : shortTermQuery.isError ? (
          <ErrorState
            title="Could not load short-term memory"
            message={shortTermQuery.error.message}
            onRetry={() => void shortTermQuery.refetch()}
          />
        ) : !shortTermQuery.data || shortTermQuery.data.sessions.length === 0 ? (
          <EmptyState
            icon={BrainCircuit}
            title="Short-Term memory store is empty"
            description={currentTab.description}
          />
        ) : (
          <div className="space-y-3">
            {shortTermQuery.data.sessions.map((session) => (
              <section
                key={session.conversation_id}
                className="space-y-3 rounded-xl border border-border bg-surface p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/chat/${session.conversation_id}`}
                        className="text-[13.5px] font-semibold text-fg hover:text-primary hover:underline"
                      >
                        {session.title}
                      </Link>
                      {session.has_episodic_digest ? (
                        <Badge variant="success">Saved</Badge>
                      ) : null}
                    </div>
                    <p className="mt-0.5 text-[11.5px] text-fg-subtle">
                      {session.total_messages} messages · Updated{" "}
                      {formatRelativeTime(session.updated_at)}
                    </p>
                  </div>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={
                      session.total_messages === 0 ||
                      consolidateConversation.isPending
                    }
                    onClick={() =>
                      void handleConsolidate(
                        session.conversation_id,
                        session.title,
                      )
                    }
                  >
                    <Layers className="h-3.5 w-3.5" />
                    Consolidate Thread
                  </Button>
                </div>

                {session.recent_turns.length > 0 ? (
                  <div className="divide-y divide-border rounded-lg border border-border bg-app/50">
                    {session.recent_turns.map((turn) => (
                      <div
                        key={turn.id}
                        className="flex items-start gap-2.5 px-3 py-2 text-[12px]"
                      >
                        <span
                          className={cn(
                            "mt-0.5 shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase",
                            turn.role === "assistant"
                              ? "bg-primary-soft text-primary"
                              : "bg-subtle text-fg-muted",
                          )}
                        >
                          {turn.role === "assistant" ? "Nexus" : turn.role}
                        </span>
                        <span className="min-w-0 break-words leading-relaxed text-fg-muted">
                          {turn.content}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : null}
              </section>
            ))}
          </div>
        )
      ) : (
        /* Episodic & Semantic Persistent Memory Tabs */
        <div className="space-y-4">
          {showCreateForm ? (
            <form
              onSubmit={(e) => void handleCreateSubmit(e)}
              className="space-y-3 rounded-lg border border-primary/30 bg-surface p-4"
            >
              <p className="text-[13px] font-semibold text-fg">
                Store Persistent {currentTab.label} Memory
              </p>
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_200px]">
                <input
                  type="text"
                  required
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="Title (e.g. Response Style Preference)"
                  aria-label="Memory title"
                  className="h-9 rounded-md border border-border bg-app px-3 text-[13px] text-fg outline-none focus:border-primary"
                />
                <select
                  value={newCategory}
                  onChange={(e) =>
                    setNewCategory(e.target.value as MemoryCategory)
                  }
                  aria-label="Memory category"
                  className="h-9 rounded-md border border-border bg-app px-2.5 text-[13px] text-fg outline-none focus:border-primary"
                >
                  {(activeTier === "episodic"
                    ? EPISODIC_CATEGORIES
                    : SEMANTIC_CATEGORIES
                  ).map((cat) => (
                    <option key={cat} value={cat}>
                      {formatCategoryLabel(cat)}
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                required
                value={newContent}
                onChange={(e) => setNewContent(e.target.value)}
                rows={3}
                aria-label="Memory content"
                placeholder="Write a durable preference, user fact, project decision, or episode outcome..."
                className="w-full rounded-md border border-border bg-app p-3 text-[13px] text-fg outline-none focus:border-primary"
              />
              {createMemory.isError ? (
                <p className="text-[12px] text-status-err">
                  {createMemory.error.message}
                </p>
              ) : null}
              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setShowCreateForm(false)}
                >
                  Cancel
                </Button>
                <Button type="submit" size="sm" disabled={createMemory.isPending}>
                  {createMemory.isPending ? "Embedding & Saving..." : "Save Memory"}
                </Button>
              </div>
            </form>
          ) : null}

          {/* Semantic Vector Search Bar */}
          <form
            onSubmit={handleVectorSearch}
            className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-surface p-3"
          >
            <Search className="h-4 w-4 shrink-0 text-fg-subtle" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                if (!e.target.value.trim()) {
                  searchMemories.reset();
                }
              }}
              aria-label="Memory vector search query"
              placeholder={`Search ${currentTab.label.toLowerCase()} memories semantically...`}
              className="min-w-0 flex-1 bg-transparent text-[13px] text-fg placeholder:text-fg-subtle outline-none sm:min-w-48"
            />
            {showingSearchResults ? (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => {
                  setSearchQuery("");
                  searchMemories.reset();
                }}
              >
                Clear
              </Button>
            ) : null}
            <Button
              type="submit"
              size="sm"
              variant="outline"
              disabled={!searchQuery.trim() || searchMemories.isPending}
            >
              {searchMemories.isPending ? "Searching..." : "Recall"}
            </Button>
          </form>

          {showingSearchResults && searchMemories.data ? (
            <div className="space-y-3">
              <p className="text-[12px] font-medium text-fg-muted">
                Semantic Recall Matches ({searchMemories.data.total})
              </p>
              {searchMemories.data.hits.length === 0 ? (
                <EmptyState
                  icon={Search}
                  title="No matching memories recalled"
                  description="Try broader keywords or lower similarity wording."
                />
              ) : (
                searchMemories.data.hits.map((hit) => (
                  <MemoryCard
                    key={hit.memory.id}
                    record={hit.memory}
                    score={hit.score}
                    isSaving={updateMemory.isPending}
                    isDeleting={deleteMemory.isPending}
                    onSaveEdit={async (memoryId, payload) => {
                      await updateMemory.mutateAsync({ memoryId, payload });
                    }}
                    onDelete={async (memoryId) => {
                      await deleteMemory.mutateAsync(memoryId);
                      searchMemories.reset();
                    }}
                  />
                ))
              )}
            </div>
          ) : memoriesQuery.isLoading ? (
            <LoadingState label={`Loading ${currentTab.label.toLowerCase()} memories...`} />
          ) : memoriesQuery.isError ? (
            <ErrorState
              title={`Could not load ${currentTab.label.toLowerCase()} memories`}
              message={memoriesQuery.error.message}
              onRetry={() => void memoriesQuery.refetch()}
            />
          ) : !memoriesQuery.data || memoriesQuery.data.items.length === 0 ? (
            <EmptyState
              icon={BrainCircuit}
              title={`${currentTab.label} memory store is empty`}
              description={currentTab.description}
            />
          ) : (
            <div className="space-y-3">
              {memoriesQuery.data.items.map((record) => (
                <MemoryCard
                  key={record.id}
                  record={record}
                  isSaving={updateMemory.isPending}
                  isDeleting={deleteMemory.isPending}
                  onSaveEdit={async (memoryId, payload) => {
                    await updateMemory.mutateAsync({ memoryId, payload });
                  }}
                  onDelete={async (memoryId) => {
                    await deleteMemory.mutateAsync(memoryId);
                  }}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
