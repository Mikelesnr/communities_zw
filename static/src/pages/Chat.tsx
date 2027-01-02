import { router } from '@inertiajs/react';
import React, { useEffect, useRef, useState } from 'react';
import Avatar from '../components/Avatar';
import Layout from '../components/Layout';
import { api } from '../lib/api';
import { ACCEPT, useFileTransfer } from '../lib/useFileTransfer';
import { Signal, useUserSocket } from '../lib/useUserSocket';
import Transfers from '../components/Transfers';
import { linkify } from '../lib/linkify';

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
  avatar?: string | null;
  online?: boolean;
}

interface ProfileCard {
  id: string;
  username: string;
  avatar: string | null;
  communities: string[];
  email: string | null;
  phone: string | null;
  is_me: boolean;
}

interface Message {
  id: string;
  sender: string;
  body: string;
  file: { name: string; is_image: boolean } | null;
  sent_at: string;
  avatar: string | null;
  author_id: string;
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
    peer_id?: string;
    avatar?: string | null;
    online?: boolean;
    contact?: { email: string | null; phone: string | null; share_email: boolean; share_phone: boolean };
  }[];
  me?: string;
  requests?: { id: string; name: string; peer_id: string; avatar: string | null }[];
}) {
  // null means the direct messages "community", as in Discord.
  // Coming back from Google, the address says which chat to reopen.
  const [query] = useState(() => new URLSearchParams(window.location.search));
  const asked = query.get('chat');
  const [communityId, setCommunityId] = useState<string | null>(() => {
    if (!asked) return communities[0]?.id ?? null;
    return communities.find((s) => s.channels.some((c) => c.id === asked))?.id ?? null;
  });
  const [chatId, setChatId] = useState<string | null>(asked);
  const [people, setPeople] = useState<Person[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [notice, setNotice] = useState(() => {
    if (query.get('call') === 'failed') return 'Could not create the call. Please try again.';
    return query.get('call') === 'unavailable' ? 'Calls are not set up yet.' : '';
  });
  const community = communities.find((s) => s.id === communityId);
  const title = (community?.channels ?? conversations).find((c) => c.id === chatId)?.name;

  function openCommunity(id: string | null) {
    setCommunityId(id);
    setChatId(null);
    setPeople(null);
    setPicked([]);
    setNotice('');
  }

  const [alerts, setAlerts] = useState(() => 'Notification' in window && Notification.permission === 'default');

  const signalRef = useRef<(chatId: string, signal: Signal) => void>(() => {});
  const transfers = useFileTransfer((id, signal) => signalRef.current(id, signal));

  signalRef.current = useUserSocket(({ chat_id, from, signal }) => {
    if (signal && chat_id) {
      transfers.receive(chat_id, signal, conversations.find((c) => c.id === chat_id)?.name ?? 'Someone');
      return;
    }
    router.reload({ only: ['communities', 'conversations', 'requests'] });
    const reading = chat_id === chatId && !document.hidden;
    if (from && !reading && 'Notification' in window && Notification.permission === 'granted') {
      try {
        // No message text, so nothing private shows on a locked screen.
        new Notification('communities_zw', { body: `New message from ${from}`, tag: chat_id });
      } catch {
        // Some mobile browsers need a service worker, which is a later step.
      }
    }
  });

  async function enableAlerts() {
    await Notification.requestPermission();
    setAlerts(false);
  }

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

  const [card, setCard] = useState<ProfileCard | null>(null);
  const showProfile = (id: string) =>
    run(async () => {
      const res = await api.get(`/api/profiles/${id}/`);
      setCard(res.data);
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
                <button className="flex cursor-pointer items-center gap-2" onClick={() => showProfile(r.peer_id)}>
                  <Avatar name={r.name} src={r.avatar} />
                  {r.name} wants to chat
                </button>
                <button className="nav-link !text-emerald-300" onClick={() => answer(r.id, 'accept')}>Accept</button>
                <button className="nav-link !text-rose-300" onClick={() => answer(r.id, 'block')}>Block</button>
              </div>
            ))}
          {(community?.channels ?? conversations).map((c) => (
            <button key={c.id} onClick={() => setChatId(c.id)} className={`nav-link !justify-start gap-2 !py-2 text-left ${c.id === chatId ? 'bg-slate-800' : ''}`}>
              <Avatar name={c.name} src={'avatar' in c ? (c.avatar as string | null) : null} />
              {'online' in c && c.online === true && <span title="Online" className="-ml-4 mt-5 size-2.5 rounded-full bg-green-500" />}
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
          {alerts && (
            <button className="nav-link" onClick={enableAlerts}>Turn on notifications</button>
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
              <button className="cursor-pointer" aria-label={`View ${p.username}'s profile`} onClick={() => showProfile(p.id)}>
                <Avatar name={p.username} src={p.avatar} />
                {p.online && <span title="Online" className="mx-auto block size-2 rounded-full bg-green-500" />}
              </button>
              <button className="nav-link mr-auto !justify-start" title="Send a message" onClick={() => startChat([p.id])}>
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
              <button className="nav-link min-w-11 text-2xl md:!hidden" aria-label="Back" onClick={() => setChatId(null)}>‹</button>
              <h1 className="min-w-0 flex-1 truncate font-semibold">{title}</h1>
              {chatId && !community?.channels.find((c) => c.id === chatId)?.is_emergency && (
                <form
                  method="post"
                  action={`/meet/start/${chatId}/`}
                  className={community ? 'ml-auto' : ''}
                  onSubmit={(e) => {
                    if (!window.confirm('Google Meet can show your Google name to others in the call. Continue?')) e.preventDefault();
                  }}
                >
                  <input type="hidden" name="csrfmiddlewaretoken" value={document.querySelector<HTMLMetaElement>('meta[name="csrf-token"]')?.content ?? ''} />
                  <button className="nav-link" title="Start a Google Meet call" aria-label="Call">📞<span className="ml-1 hidden md:inline">Call</span></button>
                </form>
              )}
              {!community && contact && (
                <label className="nav-link ml-auto" title="Send a file directly">
                  📎
                  <input
                    type="file"
                    className="sr-only"
                    aria-label="Send a file"
                    accept={ACCEPT}
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      e.target.value = '';
                      if (file && chatId) transfers.offer(chatId, file, title ?? '');
                    }}
                  />
                </label>
              )}
              {!community && conversations.find((c) => c.id === chatId)?.peer_id && (
                <button className="nav-link" onClick={() => showProfile(conversations.find((c) => c.id === chatId)!.peer_id!)}>
                  <span aria-hidden className="md:hidden">👤</span>
                  <span className="hidden md:inline">View profile</span>
                </button>
              )}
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
              onProfile={showProfile}
              moderator={Boolean(community?.can_invite)}
              locked={Boolean(community?.channels.find((c) => c.id === chatId)?.is_emergency)}
            />
          </>
        ) : (
          <p className="m-auto text-slate-500">Pick a conversation.</p>
        )}
      </div>
      <Transfers transfers={transfers} />
      {card && (
        <div className="fixed inset-0 z-20 grid place-items-center bg-black/60 p-4" onClick={() => setCard(null)}>
          <div role="dialog" aria-label="Profile" className="card flex w-full max-w-xs flex-col items-center gap-2 !bg-slate-900 text-center" onClick={(e) => e.stopPropagation()}>
            <Avatar name={card.username} src={card.avatar} className="size-24 !text-3xl" />
            <h2 className="text-lg font-semibold">{card.username}</h2>
            {card.communities.length > 0 && <p className="text-xs text-slate-400">{card.communities.join(', ')}</p>}
            {card.email && <p className="select-all break-all text-sm">{card.email}</p>}
            {card.phone && <p className="select-all text-sm">{card.phone}</p>}
            {!card.is_me && !card.email && !card.phone && <p className="text-xs text-slate-500">Contact details are private.</p>}
            {!card.is_me && (
              <button className="btn-primary" onClick={() => { setCard(null); startChat([card.id]); }}>
                Message
              </button>
            )}
            <button className="nav-link" onClick={() => setCard(null)}>Close</button>
          </div>
        </div>
      )}
    </Layout>
  );
}

// Full class names, so Tailwind can find them. Dark enough for white text in both themes.
// Green is left out because it marks your own messages.
const BUBBLE_COLORS = [
  'bg-sky-800',
  'bg-violet-800',
  'bg-rose-800',
  'bg-amber-800',
  'bg-fuchsia-800',
  'bg-indigo-800',
  'bg-cyan-800',
  'bg-stone-700',
];

// The same person always gets the same colour, on every device.
function bubbleColor(authorId: string) {
  let hash = 0;
  for (const char of authorId) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return BUBBLE_COLORS[hash % BUBBLE_COLORS.length];
}

// Remounted per channel (see key above), so each room gets its own socket.
function Room({
  channelId,
  me,
  moderator,
  locked,
  onProfile,
}: {
  channelId: string;
  me: string;
  moderator: boolean;
  locked: boolean;
  onProfile: (id: string) => void;
}) {
  const [typing, setTyping] = useState('');
  const [open, setOpen] = useState('');
  const typingTimer = useRef<number>(undefined);
  const lastTyped = useRef(0);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [mode, setMode] = useState<'connecting' | 'ws' | 'http'>('connecting');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState('');
  const socket = useRef<WebSocket | null>(null);
  const refreshRef = useRef<() => Promise<void>>(async () => {});
  const bumpRef = useRef<() => void>(() => {});
  const list = useRef<HTMLDivElement>(null);

  // History and live messages can overlap, so merge them by id.
  function merge(incoming: Message[]) {
    setMessages((current) => {
      const byId = new Map([...current, ...incoming].map((m) => [m.id, m]));
      return [...byId.values()].sort((a, b) => a.sent_at.localeCompare(b.sent_at));
    });
  }

  useEffect(() => {
    let stopped = false;
    let retry: number | undefined;
    let pollTimer: number | undefined;
    let inFlight = false;
    let loadSeq = 0;
    let backoff = 5000;

    bumpRef.current = () => {
      loadSeq += 1;
    };

    async function loadMessages() {
      if (stopped || inFlight) return;
      inFlight = true;
      const seq = ++loadSeq;
      try {
        const res = await api.get(`/api/channels/${channelId}/messages/`);
        if (!stopped && seq === loadSeq) setMessages(res.data.messages);
      } catch {
        // Keep current messages; the next poll or reconnect will retry.
      } finally {
        inFlight = false;
      }
    }
    refreshRef.current = loadMessages;

    function startPolling() {
      if (pollTimer !== undefined) return;
      pollTimer = window.setInterval(() => {
        if (!document.hidden) loadMessages();
      }, 3000);
    }

    function stopPolling() {
      if (pollTimer !== undefined) {
        window.clearInterval(pollTimer);
        pollTimer = undefined;
      }
    }

    function onVisibility() {
      if (!document.hidden && pollTimer !== undefined) loadMessages();
    }
    document.addEventListener('visibilitychange', onVisibility);

    // Load history immediately so the chat works even if WebSockets never open.
    loadMessages();

    // Laravel Echo handles this part for you with Reverb.
    function connect() {
      if (stopped) return;
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
      let ws: WebSocket;
      try {
        ws = new WebSocket(`${scheme}://${window.location.host}/ws/channels/${channelId}/`);
      } catch {
        setMode('http');
        startPolling();
        retry = window.setTimeout(connect, backoff);
        backoff = Math.min(backoff * 2, 30000);
        return;
      }
      socket.current = ws;
      ws.onopen = () => {
        backoff = 5000;
        stopPolling();
        setMode('ws');
        setSendError('');
        // Loaded on every (re)connect, to pick up anything missed.
        loadMessages();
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
        if (stopped) return;
        setMode('http');
        startPolling();
        retry = window.setTimeout(connect, backoff);
        backoff = Math.min(backoff * 2, 30000);
      };
    }

    connect();
    return () => {
      stopped = true;
      stopPolling();
      document.removeEventListener('visibilitychange', onVisibility);
      window.clearTimeout(retry);
      window.clearTimeout(typingTimer.current);
      socket.current?.close();
    };
  }, [channelId]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [messages.length]);

  function emit(data: { action: string; id?: string; body?: string }) {
    if (socket.current?.readyState === WebSocket.OPEN) {
      socket.current.send(JSON.stringify(data));
      return;
    }
    if (data.action === 'typing' || !data.id) return;
    setSendError('');
    api
      .post(`/api/channels/${channelId}/messages/${data.id}/`, {
        action: data.action,
        body: data.body ?? '',
      })
      .then(() => refreshRef.current())
      .catch((err: any) => {
        setSendError(err?.response?.data?.error ?? 'That did not work.');
      });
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

  async function send(e: React.SyntheticEvent) {
    e.preventDefault();
    const body = draft.trim();
    if (!body || sending) return;
    setSendError('');
    if (socket.current?.readyState === WebSocket.OPEN) {
      socket.current.send(JSON.stringify({ body }));
      setDraft('');
      return;
    }
    setSending(true);
    try {
      const res = await api.post(`/api/channels/${channelId}/messages/`, { body });
      if (res.data?.message) {
        bumpRef.current();
        merge([res.data.message]);
      }
      setDraft('');
    } catch (err: any) {
      setSendError(err?.response?.data?.error ?? 'Could not send message. Please try again.');
    } finally {
      setSending(false);
    }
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
              <div className="flex max-w-[85%] items-end gap-2">
                {!mine && (
                  <button className="cursor-pointer" aria-label={`View ${m.sender}'s profile`} onClick={() => onProfile(m.author_id)}>
                    <Avatar name={m.sender} src={m.avatar} />
                  </button>
                )}
              <div
                role="button"
                tabIndex={0}
                onKeyDown={(e) => e.key === 'Enter' && setOpen(open === m.id ? '' : m.id)}
                onClick={() => setOpen(open === m.id ? '' : m.id)}
                className={`cursor-pointer min-w-0 rounded-2xl px-3 py-2 text-left ${
                  mine ? 'rounded-br-sm bg-emerald-700 text-white' : `rounded-bl-sm text-white ${bubbleColor(m.author_id)}`
                }`}
              >
                {!mine && <span className="block text-xs font-semibold text-white/80">{m.sender}</span>}
                {m.file ? (
                  // Opening the file must not also open the message menu.
                  <a href={`/api/messages/${m.id}/file/`} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="block break-all underline">
                    {m.file.is_image ? (
                      <img src={`/api/messages/${m.id}/file/`} alt={m.file.name} className="max-h-64 max-w-full rounded-lg" />
                    ) : (
                      `📄 ${m.file.name}`
                    )}
                  </a>
                ) : (
                  <span className="whitespace-pre-wrap break-words">{linkify(m.body)}</span>
                )}
                <span className="ml-2 whitespace-nowrap text-[0.65rem] opacity-70">
                  {m.edited && 'edited '}
                  {new Date(m.sent_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                </span>
              </div>
              </div>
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
                  {!locked && mine && !m.file && (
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
      {sendError && <p className="text-xs text-rose-300">{sendError}</p>}
      {mode === 'connecting' && <p className="text-xs text-amber-300">Connecting...</p>}
      {mode === 'http' && (
        <p className="text-xs text-slate-400">Live connection unavailable — using auto-refresh.</p>
      )}
      <form onSubmit={send} className="flex gap-2">
        <input
          className="field min-w-0 !rounded-full !px-4"
          value={draft}
          maxLength={2000}
          onChange={(e) => type(e.target.value)}
          placeholder="Write a message"
          aria-label="Message"
        />
        <button className="btn-primary !rounded-full !px-5" disabled={sending || !draft.trim()}>
          Send
        </button>
      </form>
    </section>
  );
}
