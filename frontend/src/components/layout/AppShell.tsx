import { useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

import { Sidebar } from "@/components/layout/Sidebar";
import { TopBar } from "@/components/layout/TopBar";

const ROUTE_META: Array<{
  prefix: string;
  title: string;
  subtitle: string;
}> = [
  {
    prefix: "/chat",
    title: "Chat Workspace",
    subtitle: "Ask questions across uploaded documents, live APIs, and memory",
  },
  {
    prefix: "/knowledge-base",
    title: "Knowledge Base",
    subtitle: "Upload documents and search indexed content semantically",
  },
  {
    prefix: "/tools",
    title: "Live Tools",
    subtitle: "Test and verify real-time external APIs and document retrieval",
  },
  {
    prefix: "/memory",
    title: "Memory Explorer",
    subtitle: "Inspect active session context and saved long-term recall",
  },
  {
    prefix: "/settings",
    title: "Settings",
    subtitle: "Workspace profile and appearance preferences",
  },
];

function getRouteMeta(pathname: string) {
  return (
    ROUTE_META.find(
      (item) =>
        pathname === item.prefix || pathname.startsWith(`${item.prefix}/`),
    ) ?? ROUTE_META[0]
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        setCollapsed((prev) => !prev);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const meta = getRouteMeta(location.pathname);

  return (
    <div className="flex h-screen w-full overflow-hidden bg-app text-fg">
      <Sidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((prev) => !prev)}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <TopBar
          title={meta.title}
          subtitle={meta.subtitle}
          onOpenMobileMenu={() => setMobileOpen(true)}
        />
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
