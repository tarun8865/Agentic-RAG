import {
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from "react";
import {
  Database,
  Eye,
  FileText,
  Loader2,
  Search,
  Sparkles,
  Trash2,
  Upload,
  X,
} from "lucide-react";

import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/common/StateViews";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  useDeleteDocument,
  useDocumentDetail,
  useDocuments,
  useSearchDocuments,
  useUploadDocument,
} from "@/hooks/use-documents";
import { cn } from "@/lib/utils";

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function KnowledgeBasePage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [searchFilter, setSearchFilter] = useState("");
  const [vectorQuery, setVectorQuery] = useState("");
  const [useHybridSearch, setUseHybridSearch] = useState(true);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  const documentsQuery = useDocuments(searchFilter);
  const detailQuery = useDocumentDetail(selectedDocId);
  const uploadMutation = useUploadDocument();
  const deleteMutation = useDeleteDocument();
  const searchMutation = useSearchDocuments();

  const handleFileUpload = async (file: File | undefined) => {
    if (!file) {
      return;
    }
    try {
      const uploaded = await uploadMutation.mutateAsync(file);
      setSelectedDocId(uploaded.id);
    } catch {
      // Error surfaced via uploadMutation.error.
    }
  };

  const handleFileInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    void handleFileUpload(file);
    event.target.value = "";
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files?.[0];
    void handleFileUpload(file);
  };

  const handleDelete = async (docId: string) => {
    try {
      await deleteMutation.mutateAsync(docId);
      if (selectedDocId === docId) {
        setSelectedDocId(null);
      }
    } catch {
      // Error handled by React Query state.
    }
  };

  const handleVectorSearch = async (event: FormEvent) => {
    event.preventDefault();
    const cleaned = vectorQuery.trim();
    if (!cleaned) {
      return;
    }
    try {
      await searchMutation.mutateAsync({
        query: cleaned,
        top_k: 5,
        hybrid: useHybridSearch,
        rerank: useHybridSearch,
      });
    } catch {
      // Error surfaced via searchMutation.error.
    }
  };

  const documents = documentsQuery.data?.items ?? [];

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold tracking-tight text-fg">
          Documents ({documentsQuery.data?.total ?? 0})
        </h2>

        <div>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt"
            onChange={handleFileInputChange}
            className="hidden"
            aria-label="Choose document file"
          />
          <Button
            size="sm"
            disabled={uploadMutation.isPending}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploadMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Upload className="h-3.5 w-3.5" />
            )}
            {uploadMutation.isPending ? "Indexing..." : "Upload Document"}
          </Button>
        </div>
      </div>

      {/* Compact Dropzone */}
      <div
        role="button"
        tabIndex={0}
        onClick={() => fileInputRef.current?.click()}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        onDragOver={(event) => {
          event.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={cn(
          "flex cursor-pointer flex-wrap items-center justify-center gap-2 rounded-xl border border-dashed px-3 py-2.5 text-center text-[12px] transition-colors sm:px-4",
          isDragging
            ? "border-primary bg-primary-soft/40 text-fg"
            : "border-border bg-surface/75 text-fg-muted hover:border-border-strong hover:bg-surface",
        )}
      >
        <Upload className="h-3.5 w-3.5 text-primary" />
        <span>Drop a PDF, DOCX, or TXT file here, or click to upload</span>
      </div>

      {uploadMutation.isError ? (
        <ErrorState
          title="Document upload failed"
          message={uploadMutation.error.message}
          onRetry={() => uploadMutation.reset()}
        />
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)] lg:items-start">
        {/* Left Column: Document Library */}
        <div className="space-y-3">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-fg-subtle" />
            <Input
              value={searchFilter}
              onChange={(event) => setSearchFilter(event.target.value)}
              placeholder="Filter files..."
              className="pl-8"
              aria-label="Filter documents"
            />
          </div>

          {documentsQuery.isLoading ? (
            <LoadingState label="Loading documents..." />
          ) : documentsQuery.isError ? (
            <ErrorState
              title="Unable to load documents"
              message={documentsQuery.error.message}
              onRetry={() => void documentsQuery.refetch()}
            />
          ) : documents.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No documents yet"
              description={
                searchFilter
                  ? `No files match "${searchFilter}".`
                  : "Upload a PDF, DOCX, or TXT file above to search and chat with it."
              }
            />
          ) : (
            <div className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className={cn(
                    "flex flex-col gap-2.5 px-3.5 py-3 transition-colors sm:flex-row sm:items-center sm:justify-between sm:gap-3 sm:px-4",
                    selectedDocId === doc.id && "bg-primary-soft/20",
                  )}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-subtle text-primary">
                      <FileText className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-[13px] font-medium text-fg">
                          {doc.filename}
                        </p>
                        <Badge
                          variant={
                            doc.status === "indexed"
                              ? "success"
                              : doc.status === "failed"
                                ? "danger"
                                : "warning"
                          }
                        >
                          {doc.status}
                        </Badge>
                      </div>
                      <p className="mt-0.5 text-[11.5px] text-fg-subtle">
                        {formatFileSize(doc.file_size_bytes)} · {doc.chunk_count} chunk(s)
                      </p>
                      {doc.error_message ? (
                        <p className="mt-0.5 text-[11.5px] text-status-err">
                          {doc.error_message}
                        </p>
                      ) : null}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1 self-end sm:self-auto">
                    <Button
                      size="sm"
                      variant={selectedDocId === doc.id ? "default" : "ghost"}
                      onClick={() =>
                        setSelectedDocId((prev) => (prev === doc.id ? null : doc.id))
                      }
                    >
                      <Eye className="h-3.5 w-3.5" />
                      {selectedDocId === doc.id ? "Hide Chunks" : "Inspect"}
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Delete ${doc.filename}`}
                      disabled={deleteMutation.isPending}
                      onClick={() => void handleDelete(doc.id)}
                      className="h-8 w-8 text-fg-subtle hover:text-status-err"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right Column: Semantic Search & Chunk Inspector */}
        <div className="space-y-4 lg:sticky lg:top-6">
          <section className="space-y-3 rounded-xl border border-border bg-surface p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13.5px] font-semibold text-fg">
                Search Documents
              </h3>
              <button
                type="button"
                onClick={() => setUseHybridSearch((prev) => !prev)}
                className="cursor-pointer text-[11px] font-medium text-fg-muted hover:text-fg"
              >
                {useHybridSearch ? "Hybrid Search" : "Vector Only"}
              </button>
            </div>

            <form
              onSubmit={(event) => void handleVectorSearch(event)}
              className="flex flex-col gap-2 sm:flex-row"
            >
              <Input
                value={vectorQuery}
                onChange={(event) => setVectorQuery(event.target.value)}
                placeholder="Ask or search inside your files..."
                aria-label="Semantic search query"
                className="min-w-0 flex-1"
              />
              <Button
                type="submit"
                size="sm"
                className="shrink-0"
                disabled={!vectorQuery.trim() || searchMutation.isPending}
              >
                {searchMutation.isPending ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                Search
              </Button>
            </form>

            {searchMutation.isError ? (
              <ErrorState
                title="Vector search failed"
                message={searchMutation.error.message}
              />
            ) : null}

            {searchMutation.data ? (
              searchMutation.data.hits.length === 0 ? (
                <p className="text-[12px] text-fg-muted">
                  No matching passages found for &quot;{searchMutation.data.query}&quot;.
                </p>
              ) : (
                <div className="space-y-2.5 pt-1">
                  {searchMutation.data.hits.map((hit) => (
                    <div
                      key={hit.chunk_id}
                      className="rounded-lg border border-border bg-subtle/40 p-3"
                    >
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <span className="truncate text-[12px] font-medium text-fg">
                          {hit.filename}
                          {hit.page_number !== null ? ` · p.${hit.page_number}` : ""}
                        </span>
                        <Badge variant="default" className="shrink-0 font-mono">
                          {Math.round(hit.score * 100)}% match
                        </Badge>
                      </div>
                      <p className="break-words whitespace-pre-wrap text-[12px] leading-relaxed text-fg-muted">
                        {hit.content}
                      </p>
                    </div>
                  ))}
                </div>
              )
            ) : null}
          </section>

          {selectedDocId ? (
            <section className="space-y-3 rounded-xl border border-border bg-surface p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="truncate text-[13.5px] font-semibold text-fg">
                  {detailQuery.data ? detailQuery.data.filename : "Document Preview"}
                </h3>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label="Close chunk inspector"
                  onClick={() => setSelectedDocId(null)}
                  className="h-7 w-7 shrink-0"
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>

              {detailQuery.isLoading ? (
                <LoadingState label="Loading chunks..." />
              ) : detailQuery.isError ? (
                <ErrorState message={detailQuery.error.message} />
              ) : detailQuery.data ? (
                <div className="max-h-96 space-y-2 overflow-y-auto pr-1">
                  {detailQuery.data.chunks.map((chunk) => (
                    <div
                      key={chunk.id}
                      className="rounded-lg bg-subtle/50 p-3"
                    >
                      <p className="mb-1 font-mono text-[10.5px] text-fg-subtle">
                        Section {chunk.chunk_index + 1}
                        {chunk.page_number !== null
                          ? ` · Page ${chunk.page_number}`
                          : ""}
                      </p>
                      <p className="break-words whitespace-pre-wrap text-[12px] leading-relaxed text-fg">
                        {chunk.content}
                      </p>
                    </div>
                  ))}
                </div>
              ) : null}
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}
