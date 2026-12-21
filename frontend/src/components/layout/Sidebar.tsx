import { motion } from "framer-motion";
import {
  BrainCircuit,
  Database,
  Globe,
  LogOut,
  MessageSquare,
  MessageSquarePlus,
  MessageSquareText,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Sparkles,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useAuth } from "@/hooks/use-auth";
import {
  useConversations,
  useCreateConversation,
  useDeleteConversation,
} from "@/hooks/use-conversations";
import { useTheme } from "@/hooks/use-theme";
import { cn } from "@/lib/utils";

interface NavItem {
  to: string;
  label: string;
  icon: typeof MessageSquareText;
}

const PRIMARY_NAV: NavItem[] = [
  { to: "/chat", label: "Chat Workspace", icon: MessageSquareText },
  { to: "/knowledge-base", label: "Knowledge Base", icon: Database },
  { to: "/tools", label: "Live Tools", icon: Globe },
  { to: "/memory", label: "Memory", icon: BrainCircuit },
];

const SECONDARY_NAV: NavItem[] = [
  { to: "/settings", label: "Settings", icon: Settings },
];

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const navigate = useNavigate();
  const location = useLocation();
  const { resolvedTheme, toggleTheme } = useTheme();
  const { user, logout } = useAuth();
  const conversationsQuery = useConversations();
  const createConversation = useCreateConversation();
  const deleteConversation = useDeleteConversation();

  const handleNewThread = async (isMobile = false) => {
    try {
      const created = await createConversation.mutateAsync({});
      navigate(`/chat/${created.id}`);
      if (isMobile) {
        onCloseMobile();
      }
    } catch {
      navigate("/chat");
    }
  };

  const handleDeleteThread = async (conversationId: string) => {
    try {
      await deleteConversation.mutateAsync(conversationId);
      if (location.pathname === `/chat/${conversationId}`) {
        navigate("/chat");
      }
    } catch {
      // Mutation error state is tracked by React Query; prevent unhandled rejection.
    }
  };

  const renderNavLink = (item: NavItem, isMobile = false) => {
    const isCompact = collapsed && !isMobile;
    const link = (
      <NavLink
        key={item.to}
        to={item.to}
        end={item.to !== "/chat"}
        onClick={isMobile ? onCloseMobile : undefined}
        className={({ isActive }) =>
          cn(
            "group flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-all",
            isCompact && "h-9 w-9 justify-center p-0",
            isActive
              ? "bg-surface text-fg shadow-xs ring-1 ring-border"
              : "text-fg-muted hover:bg-hover/70 hover:text-fg",
          )
        }
      >
        {({ isActive }) => (
          <>
            <item.icon
              className={cn(
                "h-4 w-4 shrink-0 transition-colors",
                isActive
                  ? "text-primary"
                  : "text-fg-subtle group-hover:text-fg-muted",
              )}
            />
            {!isCompact ? <span className="truncate">{item.label}</span> : null}
          </>
        )}
      </NavLink>
    );

    if (isCompact) {
      return (
        <Tooltip key={item.to} delayDuration={150}>
          <TooltipTrigger asChild>{link}</TooltipTrigger>
          <TooltipContent side="right">{item.label}</TooltipContent>
        </Tooltip>
      );
    }

    return link;
  };

  const renderSidebarContent = (isMobile: boolean) => {
    const isCompact = collapsed && !isMobile;
    const conversations = conversationsQuery.data?.items ?? [];

    return (
      <div className="flex h-full flex-col bg-subtle">
        {/* Brand Header */}
        <div
          className={cn(
            "flex h-12 shrink-0 items-center border-b border-border px-3",
            isCompact ? "justify-center" : "justify-between",
          )}
        >
          {!isCompact ? (
            <div className="flex min-w-0 items-center gap-2">
              <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-primary text-primary-fg">
                <Sparkles className="h-3.5 w-3.5" />
              </div>
              <p className="truncate text-[13.5px] font-semibold tracking-tight text-fg">
                Nexus AI
              </p>
            </div>
          ) : (
            <Tooltip delayDuration={150}>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={onToggleCollapse}
                  aria-label="Expand sidebar"
                  className="flex h-7 w-7 cursor-pointer items-center justify-center rounded-md bg-primary text-primary-fg"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                </button>
              </TooltipTrigger>
              <TooltipContent side="right">Expand sidebar (⌘B)</TooltipContent>
            </Tooltip>
          )}

          {isMobile ? (
            <Button
              variant="ghost"
              size="icon"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
            >
              <X className="h-4 w-4" />
            </Button>
          ) : !isCompact ? (
            <Tooltip delayDuration={200}>
              <TooltipTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={onToggleCollapse}
                  aria-label="Collapse sidebar"
                  className="h-7 w-7"
                >
                  <PanelLeftClose className="h-4 w-4" />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="right">Collapse sidebar (⌘B)</TooltipContent>
            </Tooltip>
          ) : null}
        </div>

        {/* New Thread Action */}
        <div
          className={cn(
            "p-2.5",
            isCompact ? "flex justify-center pb-2" : "pb-1.5",
          )}
        >
          {isCompact ? (
            <Tooltip delayDuration={150}>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="default"
                  size="icon"
                  disabled={createConversation.isPending}
                  onClick={() => void handleNewThread(isMobile)}
                  aria-label="New thread"
                  className="h-9 w-9"
                >
                  <MessageSquarePlus className="h-4 w-4" />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="right">New thread</TooltipContent>
            </Tooltip>
          ) : (
            <Button
              type="button"
              variant="default"
              disabled={createConversation.isPending}
              onClick={() => void handleNewThread(isMobile)}
              className="w-full justify-start"
            >
              <MessageSquarePlus className="h-4 w-4" />
              <span>
                {createConversation.isPending ? "Creating thread..." : "New Thread"}
              </span>
            </Button>
          )}
        </div>

        {/* Navigation + Recent Threads */}
        <div
          className={cn(
            "flex-1 overflow-y-auto px-2.5",
            isCompact ? "py-2.5" : "py-2",
          )}
        >
          <nav
            aria-label="Primary navigation"
            className={cn(
              isCompact ? "flex flex-col items-center gap-2.5" : "space-y-0.5",
            )}
          >
            {PRIMARY_NAV.map((item) => renderNavLink(item, isMobile))}
          </nav>

          {!isCompact ? (
            <div className="mt-5">
              <p className="mb-1.5 px-2 text-[11px] font-medium text-fg-subtle">
                Recent
              </p>

              {conversationsQuery.isLoading ? (
                <div className="space-y-1.5 px-1">
                  <Skeleton className="h-7 w-full" />
                  <Skeleton className="h-7 w-full" />
                </div>
              ) : conversationsQuery.isError ? (
                <div className="px-2 py-1 text-[11.5px] text-fg-muted">
                  <p>Unable to load threads.</p>
                  <button
                    type="button"
                    onClick={() => void conversationsQuery.refetch()}
                    className="mt-1 font-medium text-primary hover:underline cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              ) : conversations.length === 0 ? (
                <p className="px-2 py-1 text-[11.5px] text-fg-subtle">
                  No conversations yet.
                </p>
              ) : (
                <div className="space-y-0.5">
                  {conversations.map((conv) => (
                    <div
                      key={conv.id}
                      className="group relative flex items-center rounded-md"
                    >
                      <NavLink
                        to={`/chat/${conv.id}`}
                        onClick={isMobile ? onCloseMobile : undefined}
                        className={({ isActive }) =>
                          cn(
                            "flex min-w-0 flex-1 items-center gap-2 rounded-md py-1.5 pr-7 pl-2 text-[12px] transition-all",
                            isActive
                              ? "bg-surface font-medium text-fg shadow-xs ring-1 ring-border/80"
                              : "text-fg-muted hover:bg-hover/70 hover:text-fg",
                          )
                        }
                      >
                        {({ isActive }) => (
                          <>
                            <MessageSquare
                              className={cn(
                                "h-3.5 w-3.5 shrink-0",
                                isActive ? "text-primary" : "text-fg-subtle",
                              )}
                            />
                            <span className="truncate">{conv.title}</span>
                          </>
                        )}
                      </NavLink>
                      <button
                        type="button"
                        onClick={() => void handleDeleteThread(conv.id)}
                        aria-label={`Delete thread ${conv.title}`}
                        className="absolute right-1 rounded p-1 text-fg-subtle opacity-100 transition-opacity hover:bg-hover hover:text-status-err focus:opacity-100 md:opacity-0 md:group-hover:opacity-100 cursor-pointer"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : null}
        </div>

        {/* Footer */}
        <div
          className={cn(
            "mt-auto border-t border-border p-2.5",
            isCompact ? "flex flex-col items-center gap-2.5" : "space-y-1",
          )}
        >
          {SECONDARY_NAV.map((item) => renderNavLink(item, isMobile))}

          {isCompact ? (
            <>
              <Tooltip delayDuration={150}>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={toggleTheme}
                    aria-label="Toggle color theme"
                    className="h-9 w-9"
                  >
                    {resolvedTheme === "dark" ? (
                      <Sun className="h-4 w-4" />
                    ) : (
                      <Moon className="h-4 w-4" />
                    )}
                  </Button>
                </TooltipTrigger>
                <TooltipContent side="right">
                  Switch to {resolvedTheme === "dark" ? "light" : "dark"} mode
                </TooltipContent>
              </Tooltip>

              <Tooltip delayDuration={150}>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={onToggleCollapse}
                    aria-label="Expand sidebar"
                    className="h-9 w-9"
                  >
                    <PanelLeftOpen className="h-4 w-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent side="right">Expand sidebar (⌘B)</TooltipContent>
              </Tooltip>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={toggleTheme}
                className="flex w-full cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium text-fg-muted transition-colors hover:bg-hover/70 hover:text-fg"
              >
                {resolvedTheme === "dark" ? (
                  <Sun className="h-4 w-4 text-fg-subtle" />
                ) : (
                  <Moon className="h-4 w-4 text-fg-subtle" />
                )}
                <span>
                  {resolvedTheme === "dark" ? "Light mode" : "Dark mode"}
                </span>
              </button>

              <Separator className="my-1.5" />

              <div className="flex items-center justify-between gap-2 px-2 py-1">
                <div className="flex min-w-0 items-center gap-2">
                  <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary-soft text-[11px] font-semibold uppercase text-primary">
                    {(user?.organization_name ?? user?.full_name ?? "N").charAt(0)}
                  </div>
                  <div className="min-w-0">
                    <p className="truncate text-[12px] font-medium text-fg">
                      {user?.organization_name ?? "Workspace"}
                    </p>
                    <p className="truncate text-[10.5px] text-fg-subtle">
                      {user?.email ?? "Signed in"}
                    </p>
                  </div>
                </div>
                <Tooltip delayDuration={150}>
                  <TooltipTrigger asChild>
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={logout}
                      aria-label="Sign out"
                      className="h-7 w-7 shrink-0 text-fg-subtle hover:text-fg"
                    >
                      <LogOut className="h-3.5 w-3.5" />
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent side="right">Sign out</TooltipContent>
                </Tooltip>
              </div>
            </>
          )}
        </div>
      </div>
    );
  };

  return (
    <>
      {/* Desktop & Tablet Collapsible Rail */}
      <motion.aside
        initial={false}
        animate={{ width: collapsed ? 60 : 244 }}
        transition={{ duration: 0.18, ease: "easeOut" }}
        className="hidden h-full shrink-0 border-r border-border md:block"
      >
        {renderSidebarContent(false)}
      </motion.aside>

      {/* Mobile Drawer */}
      {mobileOpen ? (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/40 backdrop-blur-[1px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <motion.aside
            initial={{ x: -244 }}
            animate={{ x: 0 }}
            exit={{ x: -244 }}
            transition={{ duration: 0.18, ease: "easeOut" }}
            className="relative z-10 h-full w-64 max-w-[85vw] border-r border-border"
          >
            {renderSidebarContent(true)}
          </motion.aside>
        </div>
      ) : null}
    </>
  );
}
