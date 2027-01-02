import { useEffect, useRef } from 'react';

export interface Notice {
  chat_id?: string;
  from?: string;
  signal?: Signal;
}

export interface Signal {
  kind: 'offer-file' | 'accept' | 'decline' | 'cancel' | 'sdp';
  id: string;
  name?: string;
  size?: number;
  sdp?: RTCSessionDescriptionInit;
}

// One socket per signed-in person, like a private user channel with Laravel Echo.
export function useUserSocket(onNotice: (notice: Notice) => void) {
  const handler = useRef(onNotice);
  handler.current = onNotice;
  const current = useRef<WebSocket | null>(null);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: number;
    let stopped = false;
    let connectedBefore = false;
    let backoff = 3000;
    let ticks = 0;

    function connect() {
      if (stopped) return;
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
      try {
        socket = new WebSocket(`${scheme}://${window.location.host}/ws/user/`);
      } catch {
        retry = window.setTimeout(connect, backoff);
        backoff = Math.min(backoff * 2, 30000);
        return;
      }
      current.current = socket;
      socket.onopen = () => {
        backoff = 3000;
        // Catch up on anything missed while disconnected.
        if (connectedBefore) handler.current({});
        connectedBefore = true;
      };
      socket.onmessage = (e) => handler.current(JSON.parse(e.data));
      socket.onclose = () => {
        if (!stopped) {
          retry = window.setTimeout(connect, backoff);
          backoff = Math.min(backoff * 2, 30000);
        }
      };
    }

    connect();
    // Keep us shown as online and refresh badges. Poll faster when the socket is down.
    const ping = window.setInterval(() => {
      ticks += 1;
      if (socket?.readyState === WebSocket.OPEN) {
        if (ticks % 3 === 0) {
          socket.send('{}');
          handler.current({});
        }
      } else if (!document.hidden) {
        handler.current({});
      }
    }, 10000);

    return () => {
      stopped = true;
      window.clearInterval(ping);
      window.clearTimeout(retry);
      socket?.close();
    };
  }, []);

  return (chat_id: string, signal: Signal) => {
    if (current.current?.readyState === WebSocket.OPEN) {
      current.current.send(JSON.stringify({ chat_id, signal }));
    }
  };
}
