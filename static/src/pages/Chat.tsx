import { router } from '@inertiajs/react';
import React, { useEffect, useRef, useState } from 'react';
import Layout from '../components/Layout';
import { api } from '../lib/api';

interface Community {
  id: string;
  name: string;
  can_invite: boolean;
  channels: { id: string; name: string; is_emergency: boolean; unread: number }[];
}

interface Person {
  id: string;
  username: string;
  role?: string;
}

interface Message {
  id: string;
  sender: string;
  body: string;
  sent_at: string;
  edited: boolean;
  reactions: Record<string, string[]>;
}

export default function Chat({
  communities = [],
  conversations = [],
  me = '',
  requests = [],
}: {
  communities?: Community[];
  conversations?: {
    id: string;
    name: string;
    unread: number;
    contact?: { email: string | null; phone: string | null; share_email: boolean; share_phone: boolean };
  }[];
  me?: string;
  requests?: { id: string; name: string }[];
}) {
  // null means the direct messages "community", as in Discord.
  const [communityId, setCommunityId] = useState<string | null>(communities[0]?.id ?? null);
  const [chatId, setChatId] = useState<string | null>(null);
  const [people, setPeople] = useState<Person[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [notice, setNotice] = useState('');
  const community = communities.find((s) => s.id === communityId);
  const title = (community?.channels ?? conversations).find((c) => c.id === chatId)?.name;

  function openCommunity(id: string | null) {
    setCommunityId(id);
    setChatId(null);
    setPeople(null);
    setPicked([]);
    setNotice('');
  }

  // Refresh badges (and pick up new DMs) every 10 seconds.
  useEffect(() => {
    const timer = window.setInterval(() => router.reload({ only: ['communities', 'conversations', 'requests'] }), 10000);
    return () => window.clearInterval(timer);
  }, []);

  const total = (items: { id: string; unread: number }[]) =>
    items.reduce((sum, c) => sum + (c.id === chatId ? 0 : c.unread), 0);

  const badge = (count: number) =>
    count > 0 && (
      <span className="ml-auto min-w-5 rounded-full bg-rose-600 px-1.5 text-center text-xs font-bold leading-5 text-white">
        {count > 99 ? '99+' : count}
      </span>
    );

  async function run(action: () => Promise<void>) {
    try {
      setNotice('');
      await action();
    } catch (err: any) {
      setNotice(err?.response?.data?.error ?? 'That did not work.');
    }
  }

  const showPeople = () =>
    run(async () => {
      const res = await api.get(community ? `/api/zones/${community.id}/members/` : '/api/people/');
      setPeople(res.data.people);
    });

  const startChat = (ids: string[]) =>
    run(async () => {
      const name = ids.length > 1 ? window.prompt('Group name')?.trim() : '';
      if (ids.length > 1 && !name) return;
      const res = await api.post('/api/conversations/', { member_ids: ids, name });
      if (res.data.pending) {
        setNotice('Message request sent. You can chat once it is accepted.');
        return;
      }
      router.reload({
        onSuccess: () => {
          openCommunity(null);
          setChatId(res.data.id);
        },
      });
    });

  const addChannel = () =>
    run(async () => {
      const name = window.prompt('Channel name');
      if (!name) return;
      await api.post(`/api/zones/${communityId}/channels/`, { name });
      router.reload();
    });

  const invite = () =>
    run(async () => {
      const res = await api.post(`/api/zones/${communityId}/invite/`);
      setNotice(res.data.url);
    });

  const manage = (person: Person, action: 'promote' | 'remove') =>
    run(async () => {
      if (!window.confirm(`${action} ${person.username}?`)) return;
      await api.post(`/api/zones/${communityId}/members/${person.id}/`, { action });
      await showPeople();
    });

  const create = () =>
    run(async () => {
      const name = window.prompt('Community name')?.trim();
      if (!name) return;
      const res = await api.post('/api/communities/', { name });
      router.reload({ onSuccess: () => openCommunity(res.data.id) });
    });

  const leave = () =>
    run(async () => {
      if (!window.confirm(`Leave ${community?.name}?`)) return;
      await api.post(`/api/zones/${communityId}/leave/`);
      router.reload({ onSuccess: () => openCommunity(null) });
    });

  const contact = conversations.find((c) => c.id === chatId)?.contact;

  const answer = (id: string, action: 'accept' | 'block') =>
    run(async () => {
      if (action === 'block' && !window.confirm('Block this person?')) return;
      await api.post(`/api/conversations/${id}/answer/`, { action });
      if (action === 'block') setChatId(null);
      router.reload();
    });

  const share = (email: boolean, phone: boolean) =>
    run(async () => {
      await api.post(`/api/conversations/${chatId}/share/`, { email, phone });
      router.reload({ only: ['conversations'] });
    });

  const bubble = (active: boolean) =>
    `relative size-12 shrink-0 cursor-pointer font-semibold ${active ? 'rounded-xl bg-emerald-600' : 'rounded-3xl bg-slate-800'}`;

  return (
    <Layout full>
      {/* On phones: rail and list, or the open chat. From md up: all three. */}
      <div className={`${chatId ? 'hidden md:flex' : 'flex'} w-full md:w-auto`}>
        <nav aria-label="Communities" className="flex flex-col gap-2 overflow-y-auto bg-slate-900 p-2">
          <button aria-label="Direct messages" className={bubble(!community)} onClick={() => openCommunity(null)}>
            DM
            <span className="absolute -right-1 -top-1">{badge(total(conversations) + requests.length)}</span>
          </button>
          {communities.map((s) => (
            <button key={s.id} title={s.name} aria-label={s.name} className={bubble(s.id === communityId)} onClick={() => openCommunity(s.id)}>
              {s.name.slice(0, 2).toUpperCase()}
              <span className="absolute -right-1 -top-1">{badge(total(s.channels))}</span>
            </button>
          ))}
          <button aria-label="Create a community" title="Create a community" className={bubble(false)} onClick={create}>
            +
          </button>
        </nav>
        <aside className="flex min-w-0 flex-1 flex-col gap-1 overflow-y-auto border-r border-slate-800 p-3 md:w-60 md:flex-none">
          <h2 className="mb-2 font-semibold">{community?.name ?? 'Direct messages'}</h2>
          {!community &&
            requests.map((r) => (
              <div key={r.id} className="card !p-2 text-sm">
                <p>{r.name} wants to chat</p>
                <button className="nav-link !text-emerald-300" onClick={() => answer(r.id, 'accept')}>Accept</button>
                <button className="nav-link !text-rose-300" onClick={() => answer(r.id, 'block')}>Block</button>
              </div>
            ))}
          {(community?.channels ?? conversations).map((c) => (
            <button key={c.id} onClick={() => setChatId(c.id)} className={`nav-link flex items-center gap-2 !py-2 text-left ${c.id === chatId ? 'bg-slate-800' : ''}`}>
              <span className="grid size-8 shrink-0 place-items-center rounded-full bg-emerald-600 text-xs font-semibold text-white">
                {c.name.slice(0, 1).toUpperCase()}
              </span>
              <span className="truncate">{c.name}</span>
              {c.id !== chatId && badge(c.unread)}
            </button>
          ))}
          <button className="btn-primary mt-3" onClick={showPeople}>
            {community ? 'Members' : 'New message'}
          </button>
          {community?.can_invite && (
            <>
              <button className="nav-link" onClick={addChannel}>Add channel</button>
              <button className="nav-link" onClick={invite}>Create invite link</button>
            </>
          )}
          {community && (
            <button className="nav-link !text-rose-300" onClick={leave}>Leave community</button>
          )}
          {notice && <p className="select-all break-all text-xs text-amber-300">{notice}</p>}
          {people?.length === 0 && <p className="text-xs text-slate-500">No one else yet.</p>}
          {people?.map((p) => (
            <div key={p.id} className="flex flex-wrap items-center gap-1 text-sm">
              {!community && (
                <input
                  type="checkbox"
                  aria-label={`Add ${p.username} to group`}
                  checked={picked.includes(p.id)}
                  onChange={() => setPicked(picked.includes(p.id) ? picked.filter((i) => i !== p.id) : [...picked, p.id])}
                />
              )}
              <button className="nav-link mr-auto" title="Send a message" onClick={() => startChat([p.id])}>
                {p.username}
                {p.role === 'community_admin' && <span className="ml-1 text-xs text-emerald-400">admin</span>}
              </button>
              {community?.can_invite && p.role === 'member' && (
                <>
                  <button className="nav-link !px-1 text-xs" onClick={() => manage(p, 'promote')}>Make admin</button>
                  <button className="nav-link !px-1 text-xs !text-rose-300" onClick={() => manage(p, 'remove')}>Remove</button>
                </>
              )}
            </div>
          ))}
          {picked.length > 1 && (
            <button className="btn-primary" onClick={() => startChat(picked)}>Create group</button>
          )}
        </aside>
      </div>
      <div className={`${chatId ? 'flex' : 'hidden md:flex'} min-w-0 flex-1 flex-col`}>
        {chatId ? (
          <>
            <header className="flex items-center gap-2 border-b border-slate-800 px-3 py-2">
              <button className="nav-link md:hidden" onClick={() => setChatId(null)}>Back</button>
              <h1 className="truncate font-semibold">{title}</h1>
            </header>
            {contact && chatId && (
              <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 px-3 py-1 text-xs">
                {contact.email && <span className="select-all">{contact.email}</span>}
                {contact.phone && <span className="select-all">{contact.phone}</span>}
                <label className="ml-auto flex items-center gap-1">
                  <input type="checkbox" checked={contact.share_email} onChange={() => share(!contact.share_email, contact.share_phone)} />
                  Share my email
                </label>
                <label className="flex items-center gap-1">
                  <input type="checkbox" checked={contact.share_phone} onChange={() => share(contact.share_email, !contact.share_phone)} />
                  Share my phone
                </label>
                <button className="nav-link !text-rose-300" onClick={() => answer(chatId, 'block')}>Block</button>
              </div>
            )}
            <Room
              key={chatId}
              channelId={chatId}
              me={me}
              moderator={Boolean(community?.can_invite)}
              locked={Boolean(community?.channels.find((c) => c.id === chatId)?.is_emergency)}
            />
          </>
        ) : (
          <p className="m-auto text-slate-500">Pick a conversation.</p>
        )}
      </div>
    </Layout>
  );
}

// Remounted per channel (see key above), so each room gets its own socket.
function Room({
  channelId,
  me,
  moderator,
  locked,
}: {
  channelId: string;
  me: string;
  moderator: boolean;
  locked: boolean;
}) {
  const [typing, setTyping] = useState('');
  const [open, setOpen] = useState('');
  const typingTimer = useRef<number>(undefined);
  const lastTyped = useRef(0);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [online, setOnline] = useState(false);
  const socket = useRef<WebSocket | null>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let stopped = false;
    let retry: number;

    // History and live messages can overlap, so merge them by id.
    function merge(incoming: Message[]) {
      setMessages((current) => {
        const byId = new Map([...current, ...incoming].map((m) => [m.id, m]));
        return [...byId.values()].sort((a, b) => a.sent_at.localeCompare(b.sent_at));
      });
    }

    // Laravel Echo handles this part for you with Reverb.
    function connect() {
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
      const ws = new WebSocket(`${scheme}://${window.location.host}/ws/channels/${channelId}/`);
      socket.current = ws;
      ws.onopen = async () => {
        setOnline(true);
        // Loaded on every (re)connect, to pick up anything missed.
        const res = await api.get(`/api/channels/${channelId}/messages/`);
        if (!stopped) merge(res.data.messages);
      };
      ws.onmessage = (e) => {
        const data = JSON.parse(e.data);
        if (data.typing) {
          if (data.typing === me) return;
          setTyping(data.typing);
          window.clearTimeout(typingTimer.current);
          typingTimer.current = window.setTimeout(() => setTyping(''), 3000);
        } else if (data.deleted) {
          setMessages((current) => current.filter((m) => m.id !== data.id));
        } else {
          merge([data]);
        }
      };
      ws.onclose = () => {
        setOnline(false);
        if (!stopped) retry = window.setTimeout(connect, 3000);
      };
    }

    connect();
    return () => {
      stopped = true;
      window.clearTimeout(retry);
      socket.current?.close();
    };
  }, [channelId]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [messages.length]);

  function emit(data: object) {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(data));
  }

  function type(value: string) {
    setDraft(value);
    // At most one typing signal every two seconds.
    if (value && Date.now() - lastTyped.current > 2000) {
      lastTyped.current = Date.now();
      emit({ action: 'typing' });
    }
  }

  function edit(m: Message) {
    const body = window.prompt('Edit message', m.body)?.trim();
    if (body) emit({ action: 'edit', id: m.id, body });
  }

  // Whatever is on screen counts as read.
  const lastId = messages.at(-1)?.id;
  useEffect(() => {
    api.post(`/api/channels/${channelId}/read/`).catch(() => {});
  }, [channelId, lastId]);

  function send(e: React.SyntheticEvent) {
    e.preventDefault();
    const body = draft.trim();
    if (!body || socket.current?.readyState !== WebSocket.OPEN) return;
    socket.current.send(JSON.stringify({ body }));
    setDraft('');
  }

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 p-3">
      <div ref={list} className="flex-1 space-y-3 overflow-y-auto">
        {messages.length === 0 && <p className="text-sm text-slate-500">No messages yet.</p>}
        {messages.map((m) => {
          const mine = m.sender === me;
          const used = Object.entries(m.reactions ?? {});
          return (
            <div key={m.id} className={`flex flex-col ${mine ? 'items-end' : 'items-start'}`}>
              <button
                onClick={() => setOpen(open === m.id ? '' : m.id)}
                className={`max-w-[80%] rounded-2xl px-3 py-2 text-left ${
                  mine ? 'rounded-br-sm bg-emerald-700 text-white' : 'rounded-bl-sm bg-slate-800 text-slate-100'
                }`}
              >
                {!mine && <span className="block text-xs font-semibold text-emerald-300">{m.sender}</span>}
                <span className="whitespace-pre-wrap break-words">{m.body}</span>
                <span className="ml-2 whitespace-nowrap text-[0.65rem] opacity-70">
                  {m.edited && 'edited '}
                  {new Date(m.sent_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
              </button>
              {used.length > 0 && (
                <p className="text-xs">
                  {used.map(([emoji, names]) => (
                    <span key={emoji} title={names.join(', ')} className="mr-1 rounded-full bg-slate-800 px-2">
                      {emoji} {names.length}
                    </span>
                  ))}
                </p>
              )}
              {open === m.id && (
                <div className="flex flex-wrap gap-1 text-sm">
                  {['👍', '❤️', '😂', '🙏'].map((emoji) => (
                    <button key={emoji} className="nav-link !px-2" onClick={() => emit({ action: 'react', id: m.id, body: emoji })}>
                      {emoji}
                    </button>
                  ))}
                  {!locked && mine && (
                    <button className="nav-link" onClick={() => edit(m)}>Edit</button>
                  )}
                  {!locked && (mine || moderator) && (
                    <button className="nav-link" onClick={() => window.confirm('Delete this message?') && emit({ action: 'delete', id: m.id })}>
                      Delete
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {typing && <p className="text-xs text-slate-400">{typing} is typing...</p>}
      {!online && <p className="text-sm text-amber-300">Connecting...</p>}
      <form onSubmit={send} className="flex gap-2">
        <input
          className="field !rounded-full !px-4"
          value={draft}
          maxLength={2000}
          onChange={(e) => type(e.target.value)}
          placeholder="Write a message"
          aria-label="Message"
        />
        <button className="btn-primary !rounded-full !px-5" disabled={!online || !draft.trim()}>
          Send
        </button>
      </form>
    </section>
  );
}
