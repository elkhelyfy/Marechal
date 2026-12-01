"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Code2, Loader2, Menu, Plus, Send, X } from "lucide-react";
import { ApiError, chats as chatsApi, query } from "@/lib/api";
import type { Chat, ChatMessageRecord } from "@/lib/types";
import { cn } from "@/lib/cn";
import { ENV_LABEL, useEnv, useEnvKinds } from "@/components/EnvProvider";
import { useSession } from "@/components/SessionProvider";
import { ApiKeyPill } from "@/components/home/ApiKeyPill";
import { ChatMessageView, type ChatMessage } from "@/components/home/ChatMessage";
import { CollectionsPanel } from "@/components/collections/CollectionsPanel";
import { Segmented } from "@/components/ui";

function toMessage(record: ChatMessageRecord, collectionName: string): ChatMessage {
  if (record.role === "user") {
    return { id: record.id, role: "user", text: record.content };
  }
  return {
    id: record.id,
    role: "assistant",
    collectionName,
    status: "done",
    text: record.content,
    sources: (record.payload?.sources ?? []).map((source) => ({
      ...source,
      image_url: source.image_url ?? null,
    })),
    refused: record.refused,
  };
}

export default function HomePage() {
  const { env, setEnv } = useEnv();
  const envKinds = useEnvKinds();
  const { can } = useSession();
  const canQuery = can("query:execute");

  const [draft, setDraft] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const [chats, setChats] = useState<Chat[] | null>(null);
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const pinnedRef = useRef(true);

  const refreshChats = useCallback(async () => {
    if (!canQuery) return;
    try {
      setChats(await chatsApi.list(env));
    } catch {
    }
  }, [env, canQuery]);

  const scopeKey = `${env}|${canQuery}`;
  const [loadedScope, setLoadedScope] = useState(scopeKey);
  if (loadedScope !== scopeKey) {
    setLoadedScope(scopeKey);
    setSelected(null);
    setMessages([]);
    setActiveChatId(null);
    setChats(null);
  }

  useEffect(() => {
    let cancelled = false;
    if (!canQuery) return;
    void (async () => {
      try {
        const list = await chatsApi.list(env);
        if (!cancelled) setChats(list);
      } catch {
        if (!cancelled) setChats([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [env, canQuery]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el && pinnedRef.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (pinnedRef.current) el.scrollTop = el.scrollHeight;
    });
    for (const child of el.children) observer.observe(child);
    return () => observer.disconnect();
  }, [messages.length]);

  function trackPin() {
    const el = scrollRef.current;
    if (!el) return;
    pinnedRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }

  function newChat() {
    setMessages([]);
    setActiveChatId(null);
    setDraft("");
  }

  async function openChat(chatId: string) {
    if (sending || opening) return;
    setOpening(chatId);
    pinnedRef.current = true;
    try {
      const detail = await chatsApi.get(env, chatId);
      setActiveChatId(detail.id);
      setSelected(detail.collection);
      setMessages(detail.messages.map((m) => toMessage(m, detail.collection)));
    } catch {
      await refreshChats();
    } finally {
      setOpening(null);
    }
  }

  async function closeChat(chatId: string) {
    try {
      await chatsApi.remove(env, chatId);
    } catch {
      return;
    }
    if (chatId === activeChatId) {
      setActiveChatId(null);
      setMessages([]);
    }
    await refreshChats();
  }

  async function handleSubmit() {
    const question = draft.trim();
    if (!question || !selected || sending) return;
    const collectionName = selected;

    setDraft("");
    setSending(true);
    pinnedRef.current = true;

    const assistantId = crypto.randomUUID();
    setMessages((prev) => [
      ...prev,
      { id: crypto.randomUUID(), role: "user", text: question },
      {
        id: assistantId,
        role: "assistant",
        collectionName,
        status: "searching",
        text: "",
        sources: [],
        refused: false,
      },
    ]);

    function patch(update: Partial<Extract<ChatMessage, { role: "assistant" }>>) {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId && m.role === "assistant" ? { ...m, ...update } : m)),
      );
    }

    try {
      let chatId = activeChatId;
      if (chatId === null) {
        const created = await chatsApi.create(env, { collection: collectionName });
        chatId = created.id;
        setActiveChatId(created.id);
      }
      await chatsApi.append(env, chatId, { role: "user", content: question });
      void refreshChats();

      const result = await query.stream(
        env,
        collectionName,
        { question, strict: false },
        {
          onSources: () => patch({ status: "answering" }),
          onDelta: (text) =>
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId && m.role === "assistant"
                  ? { ...m, status: "answering", text: m.text + text }
                  : m,
              ),
            ),
        },
      );
      patch({
        status: "done",
        text: result.answer ?? "",
        sources: result.sources,
        refused: result.refused,
      });

      try {
        await chatsApi.append(env, chatId, {
          role: "assistant",
          content: result.answer ?? "",
          refused: result.refused,
          payload: {
            sources: result.sources.map(({ image_url: _drop, ...rest }) => rest),
            grounding: result.grounding ?? null,
            model: result.model,
          },
        });
      } catch {
      }
      void refreshChats();
    } catch (err) {
      patch({
        status: "error",
        error: err instanceof ApiError ? err.message : "The request failed.",
      });
    } finally {
      setSending(false);
    }
  }

  const tabs = chats ?? [];

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center gap-2 border-b border-line px-4">
        <button className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-brand text-white cursor-pointer">
          <Code2 className="h-4 w-4" />
        </button>
        <button className="grid h-8 w-8 shrink-0 place-items-center rounded-md text-muted hover:bg-panel cursor-pointer">
          <Menu className="h-4 w-4" />
        </button>
        <button
          onClick={newChat}
          title="New chat"
          className="grid h-8 w-8 shrink-0 place-items-center rounded-md text-muted hover:bg-panel cursor-pointer"
        >
          <Plus className="h-4 w-4" />
        </button>

        <div className="scroll-thin flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
          {activeChatId === null && (
            <span
              className={cn(
                "shrink-0 rounded-lg px-2.5 py-1.5 text-sm font-semibold",
                "bg-panel text-ink",
              )}
            >
              New chat
            </span>
          )}
          {tabs.map((chat) => {
            const active = chat.id === activeChatId;
            return (
              <span
                key={chat.id}
                className={cn(
                  "group flex shrink-0 items-center gap-1 rounded-lg py-1.5 pl-2.5 pr-1.5",
                  active ? "bg-brand-soft text-brand" : "text-muted hover:bg-panel",
                )}
              >
                <button
                  type="button"
                  onClick={() => void openChat(chat.id)}
                  title={`${chat.title} · ${chat.collection}`}
                  className="max-w-[9rem] truncate text-sm font-semibold cursor-pointer"
                >
                  {opening === chat.id ? "Opening…" : chat.title}
                </button>
                <button
                  type="button"
                  onClick={() => void closeChat(chat.id)}
                  aria-label={`Close ${chat.title}`}
                  className="text-faint hover:text-ink cursor-pointer"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            );
          })}
        </div>

        <div className="flex shrink-0 items-center gap-3">
          <ApiKeyPill />
          {envKinds.length === 0 ? (
            <Link
              href="/settings/organization"
              className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-bold text-amber-800 hover:bg-amber-100"
            >
              No environments — create one
            </Link>
          ) : (
            <Segmented
              options={envKinds.map((kind) => ({
                value: kind,
                label: ENV_LABEL[kind],
              }))}
              value={env}
              onChange={setEnv}
            />
          )}
        </div>
      </div>

      <div className="grid flex-1 grid-cols-1 overflow-hidden lg:grid-cols-2">
        <section className="flex min-h-0 flex-col border-r border-line">
          {messages.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center px-10">
              <div className="w-full max-w-md animate-in">
                <h2 className="display-tight font-display text-2xl font-bold text-ink">
                  Let&apos;s navigate your data.
                </h2>
                <ol className="mt-6 space-y-3 text-muted">
                  {[
                    ...(envKinds.length === 0
                      ? ["Create an environment in Settings → Organization"]
                      : []),
                    "Create a new collection",
                    "Index files to make them 'searchable'",
                    "Add a collection to this chat by clicking on it",
                  ].map((step, i) => (
                    <li key={i} className="flex gap-3">
                      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-soft text-xs font-bold text-brand">
                        {i + 1}
                      </span>
                      <span className="pt-0.5">{step}</span>
                    </li>
                  ))}
                </ol>
              </div>
            </div>
          ) : (
            <div
              ref={scrollRef}
              onScroll={trackPin}
              className="scroll-thin min-h-0 flex-1 space-y-5 overflow-y-auto p-6"
            >
              {messages.map((message) => (
                <ChatMessageView key={message.id} message={message} />
              ))}
            </div>
          )}

          <div className="shrink-0 p-6 pt-3">
            {selected && (
              <div className="mb-2 flex items-center gap-1.5">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line-strong bg-white px-2.5 py-1 text-xs font-semibold text-ink">
                  {selected}
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    aria-label={`Remove ${selected} from this chat`}
                    className="text-faint hover:text-ink cursor-pointer"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              </div>
            )}
            <div className="rounded-2xl border border-line-strong bg-white p-3 shadow-sm transition-shadow focus-within:border-brand focus-within:ring-2 focus-within:ring-brand/15">
              <div className="flex items-start gap-2">
                <button className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-lg text-muted hover:bg-panel cursor-pointer">
                  <Plus className="h-4 w-4" />
                </button>
                <textarea
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void handleSubmit();
                    }
                  }}
                  rows={2}
                  disabled={sending || !canQuery}
                  placeholder={
                    canQuery
                      ? selected
                        ? "Ask anything"
                        : "Select a collection to chat with…"
                      : "Your role cannot run queries."
                  }
                  className="flex-1 resize-none bg-transparent py-1.5 text-sm text-ink placeholder:text-faint focus:outline-none disabled:cursor-not-allowed"
                />
                <button
                  type="button"
                  onClick={() => void handleSubmit()}
                  disabled={!draft.trim() || !selected || sending || !canQuery}
                  title={!selected ? "Select a collection to chat with" : undefined}
                  className="mt-1 grid h-9 w-9 shrink-0 place-items-center rounded-md bg-brand text-white transition-transform enabled:hover:scale-105 disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
                >
                  {sending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>
          </div>
        </section>

        <section className="flex flex-col overflow-hidden dot-grid">
          <CollectionsPanel
            key={env}
            selected={selected}
            onSelect={(name) => setSelected((prev) => (prev === name ? null : name))}
          />
        </section>
      </div>
    </div>
  );
}
