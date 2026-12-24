import React, { useEffect, useState } from 'react';
import { api, createIdempotencyKey } from '../lib/api';

interface ZoneOption {
  id: string;
  name: string;
  slug: string;
  status: string;
}

interface IncidentSummary {
  id: string;
  zone_id: string;
  status: string;
  is_silent: boolean;
  created_at: string;
  replayed?: boolean;
}

interface DashboardProps {
  user?: { username?: string; has_oversight?: boolean };
  zones?: ZoneOption[];
  matrix_configured?: boolean;
}

export default function Dashboard({
  user,
  zones,
  matrix_configured = false,
}: DashboardProps) {
  const safeUser = {
    username: user?.username ?? 'unknown',
    has_oversight: Boolean(user?.has_oversight),
  };
  const safeZones = Array.isArray(zones) ? zones : [];
  const approvedZones = safeZones.filter(
    (z) => z.status === 'approved' || safeUser.has_oversight,
  );

  const [selectedSlug, setSelectedSlug] = useState<string>(approvedZones[0]?.slug ?? '');
  const [isSilent, setIsSilent] = useState(false);
  const [note, setNote] = useState('');
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastIncident, setLastIncident] = useState<IncidentSummary | null>(null);

  useEffect(() => {
    if (!approvedZones.some((z) => z.slug === selectedSlug)) {
      setSelectedSlug(approvedZones[0]?.slug ?? '');
    }
  }, [approvedZones, selectedSlug]);

  async function triggerPanic() {
    if (!selectedSlug) {
      setError('Select an approved zone first.');
      return;
    }

    setSubmitting(true);
    setError(null);

    const idempotencyKey = pendingKey ?? createIdempotencyKey();
    setPendingKey(idempotencyKey);

    let coords: { latitude?: number; longitude?: number; accuracy_meters?: number } = {};
    if (typeof navigator !== 'undefined' && navigator.geolocation) {
      try {
        const pos = await new Promise<GeolocationPosition>((resolve, reject) =>
          navigator.geolocation.getCurrentPosition(resolve, reject, {
            enableHighAccuracy: true,
            timeout: 4000,
          }),
        );
        coords = {
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy_meters: pos.coords.accuracy,
        };
      } catch {
        // Proceed without coordinates if permission is denied or times out.
      }
    }

    try {
      const res = await api.post(
        '/api/incidents/panic/',
        {
          zone_slug: selectedSlug,
          is_silent: isSilent,
          note: note.trim() || null,
          ...coords,
        },
        {
          headers: { 'Idempotency-Key': idempotencyKey },
        },
      );

      setLastIncident({ ...res.data, replayed: res.status === 200 });
      setPendingKey(null);
      setNote('');
    } catch (err: any) {
      const msg =
        err?.response?.data?.error ??
        'Request failed before confirmation. Retry will reuse the same Idempotency-Key.';
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto max-w-2xl px-4 py-8 space-y-6">
      <header className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-semibold">communities_zw</h1>
          <p className="text-sm text-slate-400">
            Signed in as <span className="text-slate-200">{safeUser.username}</span>
          </p>
        </div>
        <span
          className={`rounded-full px-3 py-1 text-xs font-medium ${
            matrix_configured
              ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
              : 'bg-amber-950 text-amber-300 border border-amber-800'
          }`}
        >
          {matrix_configured ? 'Matrix Live' : 'Matrix Stubbed'}
        </span>
      </header>

      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div>
          <label className="block text-sm font-medium text-slate-300 mb-1" htmlFor="zone-select">
            Active Zone
          </label>
          <select
            id="zone-select"
            value={selectedSlug}
            onChange={(e) => {
              setSelectedSlug(e.target.value);
              setPendingKey(null);
            }}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          >
            {approvedZones.length === 0 && <option value="">No approved zones yet</option>}
            {approvedZones.map((zone) => (
              <option key={zone.id} value={zone.slug}>
                {zone.name} ({zone.slug})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-sm font-medium text-slate-300 mb-1" htmlFor="panic-note">
            Optional Context Note
          </label>
          <input
            id="panic-note"
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Gate forced, suspicious vehicle, medical assist..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
          />
        </div>

        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input
            type="checkbox"
            checked={isSilent}
            onChange={(e) => setIsSilent(e.target.checked)}
            className="rounded border-slate-700 bg-slate-950"
          />
          Silent dispatch (suppresses audible alert on responder clients)
        </label>

        <button
          type="button"
          disabled={submitting || !selectedSlug}
          onClick={triggerPanic}
          className="w-full rounded-lg bg-rose-600 px-4 py-3 text-sm font-semibold text-white hover:bg-rose-500 disabled:opacity-50"
        >
          {submitting
            ? 'Dispatching Panic Case...'
            : pendingKey
              ? 'Retry Panic Case (Same Key)'
              : 'Trigger Panic Alert'}
        </button>

        {error && (
          <div className="rounded-lg border border-rose-800 bg-rose-950/60 p-3 text-sm text-rose-200">
            {error}
          </div>
        )}

        {lastIncident && (
          <div className="rounded-lg border border-emerald-800 bg-emerald-950/50 p-3 text-sm text-emerald-200 space-y-1">
            <div className="font-medium">
              Incident {lastIncident.replayed ? 'Replayed (200)' : 'Created (201)'}: {lastIncident.id}
            </div>
            <div className="text-xs text-emerald-300/80">
              Status: {lastIncident.status} · Silent: {String(lastIncident.is_silent)}
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
