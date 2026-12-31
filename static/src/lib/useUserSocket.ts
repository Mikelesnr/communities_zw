import { useEffect, useRef } from 'react';

export interface Notice {
  chat_id?: string;
  from?: string;
}

// One socket per signed-in person, like a private user channel with Laravel Echo.
export function useUserSocket(onNotice: (notice: Notice) => void) {
  const handler = useRef(onNotice);
  handler.current = onNotice;

  useEffect(() => {
    let socket: WebSocket;
    let retry: number;
    let stopped = false;
    let connectedBefore = false;

    function connect() {
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
      socket = new WebSocket(`${scheme}://${window.location.host}/ws/user/`);
      socket.onopen = () => {
        // Catch up on anything missed while disconnected.
        if (connectedBefore) handler.current({});
        connectedBefore = true;
      };
      socket.onmessage = (e) => handler.current(JSON.parse(e.data));
      socket.onclose = () => {
        if (!stopped) retry = window.setTimeout(connect, 3000);
      };
    }

    connect();
    // The ping keeps us shown as online, and refreshes other people's status.
    const ping = window.setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) socket.send('{}');
      handler.current({});
    }, 30000);

    return () => {
      stopped = true;
      window.clearInterval(ping);
      window.clearTimeout(retry);
      socket.close();
    };
  }, []);
}
