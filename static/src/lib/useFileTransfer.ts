import { useRef, useState } from 'react';
import { api } from './api';
import type { Signal } from './useUserSocket';

export const ACCEPT = '.jpg,.jpeg,.png,.webp,.pdf,.txt,.docx,.xlsx,.mp3,.m4a,.ogg';
const MAX_BYTES = 10 * 1024 * 1024;
const CHUNK = 16 * 1024;

export interface Transfer {
  id: string;
  chatId: string;
  peer: string;
  name: string;
  size: number;
  incoming: boolean;
  status: string;
  progress: number;
  direct?: boolean; // no TURN: the two people can see each other's IP address
  url?: string;
}

const allowed = (name: string, size: number) =>
  size > 0 && size <= MAX_BYTES && ACCEPT.split(',').some((ext) => name.toLowerCase().endsWith(ext));

// Re-encode photos: smaller, and hidden data such as GPS location is dropped.
async function shrink(file: File): Promise<File> {
  if (!/\.(jpe?g|png|webp)$/i.test(file.name)) return file;
  const image = await createImageBitmap(file);
  const scale = Math.min(1, 1600 / Math.max(image.width, image.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise<Blob>((done, fail) =>
    canvas.toBlob((b) => (b ? done(b) : fail()), 'image/jpeg', 0.8),
  );
  return new File([blob], file.name.replace(/\.\w+$/, '.jpg'), { type: 'image/jpeg' });
}

// Wait until the browser has listed its routes, so one message carries them all.
function gathered(pc: RTCPeerConnection) {
  return new Promise<void>((done) => {
    const check = () => pc.iceGatheringState === 'complete' && done();
    pc.addEventListener('icegatheringstatechange', check);
    window.setTimeout(done, 4000);
    check();
  });
}

export function useFileTransfer(signal: (chatId: string, signal: Signal) => void) {
  const [transfers, setTransfers] = useState<Transfer[]>([]);
  // Kept in refs because socket callbacks must always see the latest values.
  const list = useRef(new Map<string, Transfer>());
  const files = useRef(new Map<string, File>());
  const peers = useRef(new Map<string, RTCPeerConnection>());

  const publish = () => setTransfers([...list.current.values()]);

  function update(id: string, changes: Partial<Transfer>) {
    const current = list.current.get(id);
    if (!current) return;
    list.current.set(id, { ...current, ...changes });
    publish();
  }

  function close(id: string) {
    peers.current.get(id)?.close();
    peers.current.delete(id);
    files.current.delete(id);
  }

  async function connect(id: string) {
    const { data } = await api.get('/api/ice/');
    const pc = new RTCPeerConnection({ iceServers: data.iceServers, iceTransportPolicy: data.relay ? 'relay' : 'all' });
    peers.current.set(id, pc);
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === 'failed') {
        update(id, { status: 'Could not connect' });
        close(id);
      }
    };
    update(id, { direct: !data.relay });
    return pc;
  }

  async function sendOffer(t: Transfer) {
    const file = files.current.get(t.id)!;
    const pc = await connect(t.id);
    const channel = pc.createDataChannel('file');
    channel.binaryType = 'arraybuffer';
    channel.bufferedAmountLowThreshold = CHUNK * 8;
    channel.onopen = async () => {
      const bytes = await file.arrayBuffer();
      for (let at = 0; at < bytes.byteLength; at += CHUNK) {
        // Do not queue faster than the network can carry.
        if (channel.bufferedAmount > CHUNK * 64) {
          await new Promise((done) => (channel.onbufferedamountlow = done));
        }
        if (channel.readyState !== 'open') return;
        channel.send(bytes.slice(at, at + CHUNK));
        update(t.id, { status: 'Sending', progress: Math.min(100, Math.round(((at + CHUNK) / bytes.byteLength) * 100)) });
      }
    };
    channel.onmessage = () => {
      update(t.id, { status: 'Delivered', progress: 100 });
      close(t.id);
    };
    await pc.setLocalDescription(await pc.createOffer());
    await gathered(pc);
    signal(t.chatId, { kind: 'sdp', id: t.id, sdp: pc.localDescription!.toJSON() });
  }

  async function answerOffer(t: Transfer, sdp: RTCSessionDescriptionInit) {
    const pc = await connect(t.id);
    pc.ondatachannel = ({ channel }) => {
      channel.binaryType = 'arraybuffer';
      const parts: ArrayBuffer[] = [];
      let got = 0;
      channel.onmessage = ({ data }) => {
        parts.push(data);
        got += data.byteLength;
        if (got > t.size) {
          update(t.id, { status: 'Stopped: larger than offered' });
          close(t.id);
          return;
        }
        update(t.id, { status: 'Receiving', progress: Math.round((got / t.size) * 100) });
        if (got === t.size) {
          // A generic type, so the browser saves the file rather than opening it.
          const url = URL.createObjectURL(new Blob(parts, { type: 'application/octet-stream' }));
          update(t.id, { status: 'Ready', url });
          channel.send('done');
        }
      };
    };
    await pc.setRemoteDescription(sdp);
    await pc.setLocalDescription(await pc.createAnswer());
    await gathered(pc);
    signal(t.chatId, { kind: 'sdp', id: t.id, sdp: pc.localDescription!.toJSON() });
  }

  const fail = (id: string) => () => {
    update(id, { status: 'Transfer failed' });
    close(id);
  };

  return {
    transfers,
    async offer(chatId: string, original: File, peer: string) {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      const file = await shrink(original).catch(() => original);
      const base = { id, chatId, peer, name: file.name, size: file.size, incoming: false, progress: 0 };
      const ok = allowed(file.name, file.size);
      list.current.set(id, { ...base, status: ok ? 'Waiting for them to accept' : 'Not sent: wrong type or over 10 MB' });
      publish();
      if (!ok) return;
      files.current.set(id, file);
      signal(chatId, { kind: 'offer-file', id, name: file.name, size: file.size });
    },
    receive(chatId: string, message: Signal, peer: string) {
      const t = list.current.get(message.id);
      if (message.kind === 'offer-file') {
        const { name = '', size = 0, id } = message;
        if (t || !allowed(name, size)) return;
        list.current.set(id, { id, chatId, peer, name: name.slice(-100), size, incoming: true, status: 'Offered', progress: 0 });
        publish();
      } else if (!t || t.chatId !== chatId) {
        return;
      } else if (message.kind === 'accept' && !t.incoming && !peers.current.has(t.id) && files.current.has(t.id)) {
        update(t.id, { status: 'Connecting' });
        sendOffer(t).catch(fail(t.id));
      } else if (message.kind === 'sdp' && message.sdp) {
        if (t.incoming && t.status === 'Connecting') answerOffer(t, message.sdp).catch(fail(t.id));
        else if (!t.incoming) peers.current.get(t.id)?.setRemoteDescription(message.sdp).catch(fail(t.id));
      } else if (message.kind === 'decline' || message.kind === 'cancel') {
        update(t.id, { status: message.kind === 'decline' ? 'Declined' : 'Cancelled' });
        close(t.id);
      }
    },
    accept(t: Transfer) {
      update(t.id, { status: 'Connecting' });
      signal(t.chatId, { kind: 'accept', id: t.id });
    },
    dismiss(t: Transfer) {
      if (!['Ready', 'Delivered', 'Declined', 'Cancelled'].includes(t.status)) {
        signal(t.chatId, { kind: t.status === 'Offered' ? 'decline' : 'cancel', id: t.id });
      }
      if (t.url) URL.revokeObjectURL(t.url);
      close(t.id);
      list.current.delete(t.id);
      publish();
    },
  };
}
