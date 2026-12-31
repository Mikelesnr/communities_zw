import React from 'react';
import type { useFileTransfer } from '../lib/useFileTransfer';

export default function Transfers({ transfers: t }: { transfers: ReturnType<typeof useFileTransfer> }) {
  if (t.transfers.length === 0) return null;
  return (
    <div className="fixed right-3 bottom-20 z-10 flex max-h-[60vh] w-72 flex-col gap-2 overflow-y-auto">
      {t.transfers.map((item) => (
        <div key={item.id} className="card !bg-slate-900 !p-3 text-sm shadow-lg">
          <p className="break-all font-medium">{item.name}</p>
          <p className="text-xs text-slate-400">
            {item.incoming ? 'From' : 'To'} {item.peer}, {Math.ceil(item.size / 1024)} KB
          </p>
          <p className="text-xs">
            {item.status}
            {item.progress > 0 && item.progress < 100 && ` ${item.progress}%`}
          </p>
          {item.status === 'Offered' && (
            <p className="text-xs text-amber-300">Only accept files you expect. A direct transfer may show each of you the other's IP address if relay is not set up.</p>
          )}
          {item.direct && <p className="text-xs text-amber-300">Direct connection: your IP address is visible to them.</p>}
          <div className="mt-1 flex gap-2">
            {item.status === 'Offered' && (
              <button className="btn-primary !py-1" onClick={() => t.accept(item)}>Accept</button>
            )}
            {item.url && (
              <a className="btn-primary !py-1" href={item.url} download={item.name}>Save</a>
            )}
            <button className="nav-link" onClick={() => t.dismiss(item)}>
              {item.status === 'Offered' ? 'Decline' : 'Close'}
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
