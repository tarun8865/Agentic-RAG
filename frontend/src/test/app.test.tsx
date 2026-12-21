import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MotionConfig } from "framer-motion";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "@/App";
import { TooltipProvider } from "@/components/ui/tooltip";
import { AuthProvider } from "@/hooks/use-auth";
import { extractSseEvents } from "@/hooks/use-chat";
import { ThemeProvider } from "@/hooks/use-theme";
import { ApiClientError, apiFetch } from "@/lib/api-client";

const TEST_USER = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "alice@acme.ai",
  full_name: "Alice Builder",
  role: "owner",
  organization_id: "22222222-2222-2222-2222-222222222222",
  organization_name: "Acme AI",
  created_at: "2026-12-08T07:00:00Z",
};

const TEST_CONVERSATIONS = {
  items: [
    {
      id: "33333333-3333-3333-3333-333333333333",
      organization_id: TEST_USER.organization_id,
      user_id: TEST_USER.id,
      title: "Architecture Discussion",
      message_count: 1,
      created_at: "2026-12-08T07:00:00Z",
      updated_at: "2026-12-08T07:05:00Z",
    },
  ],
  total: 1,
};

const TEST_DOCUMENTS = {
  items: [
    {
      id: "77777777-7777-7777-7777-777777777777",
      organization_id: TEST_USER.organization_id,
      user_id: TEST_USER.id,
      filename: "architecture_guide.pdf",
      content_type: "application/pdf",
      file_type: "pdf",
      file_size_bytes: 2048,
      status: "indexed",
      error_message: null,
      chunk_count: 3,
      embedding_model: "nomic-embed-text",
      created_at: "2026-12-10T05:00:00Z",
      updated_at: "2026-12-10T05:00:00Z",
    },
  ],
  total: 1,
};

const TEST_MODELS = {
  provider: "ollama",
  base_url: "http://localhost:11434",
  default_model: "gemma3:1B",
  reachable: true,
  error: null,
  models: [
    {
      name: "gemma3:1B",
      size_bytes: 806067407,
      parameter_size: "999.89M",
      quantization_level: "Q4_K_M",
      family: "gemma3",
    },
  ],
};

const TEST_TOOLS = {
  items: [
    {
      name: "open_meteo_weather",
      display_name: "Open-Meteo Weather",
      category: "live_api",
      source_type: "open_meteo",
      description: "Fetch live weather conditions and forecast.",
      credential_status: {
        required: false,
        configured: true,
        mode: "not_required",
        env_var: null,
        detail: "Free public API — no API key required.",
      },
      parameters: [
        {
          name: "location",
          type: "string",
          required: false,
          description: "City or place name",
          default: "London",
          enum_values: null,
        },
      ],
      input_schema: {},
      example_arguments: { location: "London" },
    },
  ],
  total: 1,
};

function renderApp(initialPath = "/chat") {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AuthProvider>
          <MotionConfig reducedMotion="always">
            <TooltipProvider>
              <MemoryRouter initialEntries={[initialPath]}>
                <AppRoutes />
              </MemoryRouter>
            </TooltipProvider>
          </MotionConfig>
        </AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

function mockAuthenticatedBackend(options?: { failHealth?: boolean }) {
  localStorage.setItem("nexus-access-token", "test-jwt-token");
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : input.toString();

    if (url.endsWith("/api/v1/auth/me")) {
      return new Response(JSON.stringify(TEST_USER), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/v1/llm/models")) {
      return new Response(JSON.stringify(TEST_MODELS), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/v1/memory/short-term")) {
      return new Response(
        JSON.stringify({
          window_limit: 24,
          total_active_threads: 0,
          sessions: [],
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }

    if (url.includes("/api/v1/memory")) {
      return new Response(
        JSON.stringify({
          items: [],
          total: 0,
          counts_by_type: { episodic: 0, semantic: 0 },
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }

    if (url.endsWith("/api/v1/tools")) {
      return new Response(JSON.stringify(TEST_TOOLS), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/v1/tools/open_meteo_weather/execute")) {
      return new Response(
        JSON.stringify({
          tool_name: "open_meteo_weather",
          source_type: "open_meteo",
          ok: true,
          summary: "Weather for London, United Kingdom: Overcast, 6.3°C.",
          data: {
            location: { name: "London, United Kingdom" },
            current: { condition: "Overcast", temperature: 6.3 },
          },
          citations: [
            {
              source_type: "open_meteo",
              title: "Open-Meteo Forecast: London, United Kingdom",
              url: "https://open-meteo.com/en/docs",
              snippet: "Overcast, 6.3°C",
              metadata: {},
            },
          ],
          latency_ms: 48.2,
          fetched_at: "2026-12-11T12:00:00Z",
          metadata: {},
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }

    if (url.endsWith("/api/v1/documents/search")) {
      return new Response(
        JSON.stringify({
          query: "pgvector",
          total: 1,
          hits: [
            {
              chunk_id: "88888888-8888-8888-8888-888888888888",
              document_id: TEST_DOCUMENTS.items[0].id,
              filename: "architecture_guide.pdf",
              file_type: "pdf",
              chunk_index: 0,
              page_number: 2,
              content: "Nexus AI stores document embeddings in pgvector.",
              score: 0.91,
            },
          ],
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }

    if (url.includes("/api/v1/documents")) {
      return new Response(JSON.stringify(TEST_DOCUMENTS), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.includes("/api/v1/conversations")) {
      return new Response(JSON.stringify(TEST_CONVERSATIONS), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/v1/ready")) {
      return new Response(
        JSON.stringify({
          status: "ready",
          checks: [
            { name: "database", status: "ready", detail: "PostgreSQL ready" },
          ],
          timestamp: "2026-12-10T05:00:00Z",
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }

    if (url.endsWith("/api/v1/health")) {
      if (options?.failHealth) {
        throw new Error("offline");
      }
      return new Response(
        JSON.stringify({
          status: "ok",
          service: "Nexus AI",
          version: "0.4.0",
          environment: "development",
          timestamp: "2026-12-10T05:00:00Z",
          uptime_seconds: 12,
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }

    return new Response(JSON.stringify({}), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

describe("Nexus AI Phase 4 Frontend", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("dark");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses chunked SSE frames accurately", () => {
    const first = extractSseEvents(
      'event: meta\ndata: {"conversation_id":"1"}\n\nevent: delta\ndata: {"content":"Hel',
    );
    expect(first.events).toEqual([
      { event: "meta", data: '{"conversation_id":"1"}' },
    ]);
    expect(first.remainder).toBe('event: delta\ndata: {"content":"Hel');

    const second = extractSseEvents(`${first.remainder}lo"}\n\n`);
    expect(second.events).toEqual([
      { event: "delta", data: '{"content":"Hello"}' },
    ]);
    expect(second.remainder).toBe("");
  });

  it("normalizes backend JSON error envelopes into ApiClientError", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "NOT_FOUND",
            message: "Route missing",
            details: null,
            request_id: "req-123",
          },
        }),
        {
          status: 404,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    await expect(apiFetch("/api/v1/missing")).rejects.toMatchObject({
      name: "ApiClientError",
      status: 404,
      code: "NOT_FOUND",
      message: "Route missing",
      requestId: "req-123",
    } satisfies Partial<ApiClientError>);
  });

  it("redirects unauthenticated visitors to the sign-in screen", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("offline"));

    renderApp("/chat");

    await waitFor(() => {
      expect(screen.getByText(/Sign in to Nexus AI/i)).toBeInTheDocument();
    });
  });

  it("loads persisted threads, models, and live health for authenticated users", async () => {
    mockAuthenticatedBackend();

    renderApp("/chat");

    await waitFor(() => {
      expect(screen.getByText(/API Online · v0\.4\.0/i)).toBeInTheDocument();
    });
    expect(screen.getByText("Architecture Discussion")).toBeInTheDocument();
    expect(screen.getByText("Acme AI")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Upload Doc/i })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByLabelText("Select LLM model")).toHaveValue("gemma3:1B");
    });
  });

  it("streams chat responses with grounded citations", async () => {
    const newConvId = "44444444-4444-4444-4444-444444444444";
    const citation = {
      source_type: "document",
      title: "architecture_guide.pdf",
      snippet: "Nexus AI stores document embeddings in pgvector.",
      metadata: {
        citation_index: 1,
        page_number: 2,
        score: 0.91,
      },
    };
    const persistedConv = {
      id: newConvId,
      organization_id: TEST_USER.organization_id,
      user_id: TEST_USER.id,
      title: "Explain RAG",
      created_at: "2026-12-10T05:00:00Z",
      updated_at: "2026-12-10T05:01:00Z",
      messages: [
        {
          id: "55555555-5555-5555-5555-555555555555",
          conversation_id: newConvId,
          role: "user",
          content: "Explain RAG",
          citations: [],
          model: null,
          token_count: null,
          created_at: "2026-12-10T05:00:01Z",
        },
        {
          id: "66666666-6666-6666-6666-666666666666",
          conversation_id: newConvId,
          role: "assistant",
          content: "RAG combines retrieval with generation [1].",
          citations: [citation],
          model: "gemma3:1B",
          token_count: 10,
          created_at: "2026-12-10T05:00:02Z",
        },
      ],
    };

    localStorage.setItem("nexus-access-token", "test-jwt-token");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();

      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(JSON.stringify(TEST_USER), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/llm/models")) {
        return new Response(JSON.stringify(TEST_MODELS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith(`/api/v1/conversations/${newConvId}`)) {
        return new Response(JSON.stringify(persistedConv), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(JSON.stringify(TEST_CONVERSATIONS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/chat/stream")) {
        const encoder = new TextEncoder();
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(
              encoder.encode(
                `event: meta\ndata: ${JSON.stringify({
                  conversation_id: newConvId,
                  user_message_id: "55555555-5555-5555-5555-555555555555",
                  title: "Explain RAG",
                  model: "gemma3:1B",
                  citations: [citation],
                })}\n\n`,
              ),
            );
            controller.enqueue(
              encoder.encode(
                'event: delta\ndata: {"content":"RAG combines retrieval with generation [1]."}\n\n',
              ),
            );
            controller.enqueue(
              encoder.encode(
                `event: done\ndata: ${JSON.stringify({
                  conversation_id: newConvId,
                  assistant_message: persistedConv.messages[1],
                })}\n\n`,
              ),
            );
            controller.close();
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      return new Response(JSON.stringify({ status: "ok", version: "0.4.0" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    renderApp("/chat");

    const textarea = await screen.findByLabelText("Prompt composer");
    fireEvent.change(textarea, { target: { value: "Explain RAG" } });
    fireEvent.click(screen.getByRole("button", { name: /Send/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/RAG combines retrieval with generation \[1\]\./i),
      ).toBeInTheDocument();
    });
    expect(screen.getAllByText(/architecture_guide\.pdf/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/91%/)).not.toBeInTheDocument();
  });

  it("renders indexed documents and semantic search hits on Knowledge Base", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/knowledge-base");

    await waitFor(() => {
      expect(screen.getByText("architecture_guide.pdf")).toBeInTheDocument();
    });

    const queryInput = screen.getByLabelText("Semantic search query");
    fireEvent.change(queryInput, { target: { value: "pgvector" } });
    fireEvent.click(screen.getByRole("button", { name: /^Search$/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/Nexus AI stores document embeddings in pgvector\./i),
      ).toBeInTheDocument();
    });
    expect(screen.getByText(/91% match/i)).toBeInTheDocument();
  });

  it("toggles light/dark theme and collapses the sidebar", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/chat");

    await waitFor(() => {
      expect(screen.getByText(/API Offline/i)).toBeInTheDocument();
    });

    const themeButton = screen.getByRole("button", { name: /dark mode/i });
    fireEvent.click(themeButton);
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(localStorage.getItem("nexus-theme")).toBe("dark");

    const collapseBtn = screen.getByRole("button", { name: /collapse sidebar/i });
    fireEvent.click(collapseBtn);
    expect(
      screen.getAllByRole("button", { name: /expand sidebar/i }).length,
    ).toBeGreaterThan(0);
  });

  it("switches memory tiers interactively on the Memory page", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/memory");

    await waitFor(() => {
      expect(
        screen.getByText(/Short-Term memory store is empty/i),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("tab", { name: /Semantic/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/Semantic memory store is empty/i),
      ).toBeInTheDocument();
    });
  });

  it("lists and executes retrieval tools on Live Tools page", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/tools");

    await waitFor(() => {
      expect(screen.getAllByText("Open-Meteo Weather").length).toBeGreaterThan(0);
    });

    const runButton = await screen.findByRole("button", {
      name: /Run open_meteo_weather/i,
    });
    fireEvent.click(runButton);

    await waitFor(() => {
      expect(
        screen.getByText(/Weather for London, United Kingdom: Overcast, 6\.3°C\./i),
      ).toBeInTheDocument();
    });
    expect(screen.getByText("48.2 ms")).toBeInTheDocument();
    expect(
      screen.getByText("Open-Meteo Forecast: London, United Kingdom"),
    ).toBeInTheDocument();
  });

  it("creates and searches semantic memories on the Memory page", async () => {
    localStorage.setItem("nexus-access-token", "test-jwt-token");
    const savedMemory = {
      id: "99999999-9999-9999-9999-999999999999",
      organization_id: TEST_USER.organization_id,
      user_id: TEST_USER.id,
      source_conversation_id: null,
      memory_type: "semantic",
      category: "preference",
      title: "Type Hints Rule",
      content: "Always include strict Python type hints in backend responses.",
      importance: 0.85,
      access_count: 1,
      last_accessed_at: "2026-12-11T12:30:00Z",
      embedding_model: "nomic-embed-text",
      metadata: { origin: "manual" },
      created_at: "2026-12-11T12:30:00Z",
      updated_at: "2026-12-11T12:30:00Z",
    };
    let created = false;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(JSON.stringify(TEST_USER), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(JSON.stringify(TEST_CONVERSATIONS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/memory/short-term")) {
        return new Response(
          JSON.stringify({
            window_limit: 24,
            total_active_threads: 0,
            sessions: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/memory/search") && method === "POST") {
        return new Response(
          JSON.stringify({
            query: "type hints",
            hits: [{ memory: savedMemory, score: 0.94 }],
            total: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/memory") && method === "POST") {
        created = true;
        return new Response(JSON.stringify(savedMemory), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/memory")) {
        return new Response(
          JSON.stringify({
            items: created ? [savedMemory] : [],
            total: created ? 1 : 0,
            counts_by_type: { episodic: 0, semantic: created ? 1 : 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ status: "ok", version: "0.6.0" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    renderApp("/memory");

    await waitFor(() => {
      expect(
        screen.getByText(/Short-Term memory store is empty/i),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("tab", { name: /Semantic/i }));
    fireEvent.click(
      screen.getByRole("button", { name: /Add Semantic Memory/i }),
    );
    fireEvent.change(screen.getByLabelText("Memory title"), {
      target: { value: "Type Hints Rule" },
    });
    fireEvent.change(screen.getByLabelText("Memory content"), {
      target: {
        value: "Always include strict Python type hints in backend responses.",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Memory/i }));

    await waitFor(() => {
      expect(screen.getByText("Type Hints Rule")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Memory vector search query"), {
      target: { value: "type hints" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Recall$/i }));

    await waitFor(() => {
      expect(screen.getByText(/94% match/i)).toBeInTheDocument();
    });
  });

  it("displays LangGraph trace steps, verification status, and clickable live API citations", async () => {
    localStorage.setItem("nexus-access-token", "test-jwt-token");
    const newConvId = "66666666-6666-6666-6666-666666666666";
    const tracePayload = {
      orchestrator: "langgraph",
      plan: {
        intent: "live_data",
        use_documents: false,
        use_memory: false,
        tool_calls: [
          {
            tool_name: "open_meteo_weather",
            arguments: { location: "Gurgaon" },
            reason: "Fetch live weather for Gurgaon",
          },
        ],
        rationale: "Selected live tools [open_meteo_weather].",
        planner_mode: "deterministic",
      },
      verification: {
        status: "verified",
        grounding_score: 1.0,
        evidence_count: 1,
        needs_retry: false,
        warnings: [],
        notes: "Verified 1 evidence source(s) across selected retrieval channels.",
      },
      steps: [
        {
          node: "plan_query",
          action: "intent=live_data",
          status: "ok",
          latency_ms: 1.2,
          detail: "Selected live tools [open_meteo_weather].",
        },
        {
          node: "retrieve_evidence",
          action: "tool:open_meteo_weather",
          status: "ok",
          latency_ms: 42.5,
          detail: "Weather for Gurgaon: Clear sky, 20°C.",
        },
      ],
      total_latency_ms: 45.0,
    };

    const liveCitation = {
      source_type: "open_meteo",
      title: "Open-Meteo Forecast: Gurgaon, India",
      url: "https://open-meteo.com/en/docs",
      snippet: "Clear sky, 20°C.",
      metadata: { citation_index: 1 },
    };

    const memoryCitation = {
      source_type: "memory",
      title: "Thread: Previous Weather Check",
      snippet: "Conversation summary from an earlier thread.",
      metadata: { citation_index: 2 },
    };

    const persistedConv = {
      id: newConvId,
      organization_id: TEST_USER.organization_id,
      user_id: TEST_USER.id,
      title: "What is the weather in Gurgaon?",
      created_at: "2026-12-11T12:30:00Z",
      updated_at: "2026-12-11T12:30:00Z",
      messages: [
        {
          id: "m1",
          conversation_id: newConvId,
          role: "user",
          content: "What is the weather in Gurgaon?",
          citations: [],
          model: null,
          token_count: null,
          created_at: "2026-12-11T12:30:00Z",
        },
        {
          id: "m2",
          conversation_id: newConvId,
          role: "assistant",
          content: "Gurgaon is currently clear at 20°C [1].",
          citations: [liveCitation, memoryCitation],
          model: "gemma3:1B",
          token_count: 14,
          agent_trace: tracePayload,
          created_at: "2026-12-11T12:30:01Z",
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(JSON.stringify(TEST_USER), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/llm/models")) {
        return new Response(JSON.stringify(TEST_MODELS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/documents")) {
        return new Response(JSON.stringify(TEST_DOCUMENTS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith(`/api/v1/conversations/${newConvId}`)) {
        return new Response(JSON.stringify(persistedConv), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/conversations")) {
        return new Response(JSON.stringify(TEST_CONVERSATIONS), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/v1/chat/stream")) {
        const encoder = new TextEncoder();
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(
              encoder.encode(
                `event: meta\ndata: ${JSON.stringify({
                  conversation_id: newConvId,
                  user_message_id: "m1",
                  title: "What is the weather in Gurgaon?",
                  model: "gemma3:1B",
                  citations: [liveCitation],
                  agent_trace: tracePayload,
                })}\n\n`,
              ),
            );
            controller.enqueue(
              encoder.encode(
                'event: delta\ndata: {"content":"Gurgaon is currently clear at 20°C [1]."}\n\n',
              ),
            );
            controller.enqueue(
              encoder.encode(
                `event: done\ndata: ${JSON.stringify({
                  conversation_id: newConvId,
                  assistant_message: persistedConv.messages[1],
                })}\n\n`,
              ),
            );
            controller.close();
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        });
      }
      return new Response(JSON.stringify({ status: "ok", version: "0.7.0" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    renderApp("/chat");

    const textarea = await screen.findByLabelText("Prompt composer");
    fireEvent.change(textarea, {
      target: { value: "What is the weather in Gurgaon?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Send/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/Gurgaon is currently clear at 20°C \[1\]\./i),
      ).toBeInTheDocument();
    });
    expect(
      screen.getByRole("link", { name: /Open-Meteo Forecast: Gurgaon, India/i }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Thread: Previous Weather Check/i),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Sources \(1\)/i }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Intent: live_data/i)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /LangGraph Steps/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Agent Orchestration/i)).not.toBeInTheDocument();
    expect(screen.queryByText("retrieve_evidence")).not.toBeInTheDocument();
  });

  it("populates prompt composer when selecting a starter prompt card", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/chat");

    const starterBtn = await screen.findByRole("button", {
      name: /Check live weather/i,
    });
    fireEvent.click(starterBtn);

    expect(screen.getByLabelText("Prompt composer")).toHaveValue(
      "What is the current weather in Gurgaon?",
    );
  });

  it("toggles password visibility on the authentication screen", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("offline"));

    renderApp("/login");

    const passwordInput = await screen.findByLabelText("Password");
    expect(passwordInput).toHaveAttribute("type", "password");

    fireEvent.click(screen.getByRole("button", { name: /Show password/i }));
    expect(passwordInput).toHaveAttribute("type", "text");

    fireEvent.click(screen.getByRole("button", { name: /Hide password/i }));
    expect(passwordInput).toHaveAttribute("type", "password");
  });

  it("shows Live Tools route header and expands raw JSON payload on demand", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/tools");

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "Live Tools" }),
      ).toBeInTheDocument();
    });

    const runButton = await screen.findByRole("button", {
      name: /Run open_meteo_weather/i,
    });
    fireEvent.click(runButton);

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /View Raw JSON Payload/i }),
      ).toBeInTheDocument();
    });

    fireEvent.click(
      screen.getByRole("button", { name: /View Raw JSON Payload/i }),
    );
    expect(screen.getByText(/"temperature": 6.3/i)).toBeInTheDocument();
  });

  it("keeps the Chat welcome screen minimal with inspector collapsed by default", async () => {
    mockAuthenticatedBackend({ failHealth: true });

    renderApp("/chat");

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /How can I help you today\?/i }),
      ).toBeInTheDocument();
    });

    expect(screen.queryByText(/Thread messages/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Active Model/i)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Hide Sources/i }),
    ).not.toBeInTheDocument();
  });

  it("shows only general workspace profile and appearance settings", async () => {
    mockAuthenticatedBackend();

    renderApp("/settings");

    await waitFor(() => {
      expect(screen.getByText("Appearance")).toBeInTheDocument();
    });

    expect(
      screen.getByText(/Alice Builder · alice@acme\.ai/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Light$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Dark$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^System$/i })).toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: /Models & Health/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: /Integrations/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Ollama Local Models/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/DATABASE_URL/i)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Inspect Models & Health/i),
    ).not.toBeInTheDocument();
  });
});
