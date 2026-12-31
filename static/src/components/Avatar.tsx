import React, { useState } from 'react';

// The picture if there is one, otherwise the first letter of the name.
export default function Avatar({ name, src, className = 'size-8' }: { name: string; src?: string | null; className?: string }) {
  const [failed, setFailed] = useState('');

  if (src && failed !== src) {
    return <img src={src} alt="" onError={() => setFailed(src)} className={`${className} shrink-0 rounded-full object-cover`} />;
  }
  return (
    <span aria-hidden className={`${className} grid shrink-0 place-items-center rounded-full bg-emerald-600 text-xs font-semibold text-white`}>
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}
