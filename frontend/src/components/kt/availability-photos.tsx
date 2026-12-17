"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";

type Photo = { id: string; uploaded_at: string };

function PhotoImage({ photo }: { photo: Photo }) {
  return <figure><Image unoptimized src={`/api/v1/media/${photo.id}/content`} alt="Farmer crop progress" width={240} height={160} className="h-32 w-full rounded-lg object-cover" />
    <figcaption className="text-xs">Uploaded {new Date(photo.uploaded_at).toLocaleDateString()}</figcaption></figure>;
}

export function PhotoPicker({ cycleId, selected, onChange, disabled = false }: {
  cycleId: string; selected: string[]; onChange: (ids: string[]) => void; disabled?: boolean;
}) {
  const [result, setResult] = useState<{ cycleId: string; photos: Photo[]; error?: string } | null>(null);
  useEffect(() => {
    let active = true;
    if (cycleId) void api<Photo[]>(`/crop-cycles/${cycleId}/shareable-photos`).then(
      (photos) => { if (active) setResult({ cycleId, photos }); },
      () => { if (active) setResult({ cycleId, photos: [], error: "Could not load crop photos." }); },
    );
    return () => { active = false; };
  }, [cycleId]);
  const current = result?.cycleId === cycleId ? result : null;
  return <div className="space-y-2">
    <p className="font-medium">Photos to share with verified buyers (optional)</p>
    <p className="text-xs">Choose up to 12 crop progress photos. Your progress notes stay private.</p>
    {!current ? <p>Loading photos…</p> : current.error ? <p role="alert">{current.error}</p> : current.photos.length === 0 ? <p className="text-sm">Add a photo to this crop’s progress updates first.</p> :
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{current.photos.map((photo) => <label key={photo.id} className="space-y-1 rounded-lg border p-2">
        <input type="checkbox" aria-label={`Share photo uploaded ${new Date(photo.uploaded_at).toLocaleDateString()}`} checked={selected.includes(photo.id)} disabled={disabled || (!selected.includes(photo.id) && selected.length >= 12)} onChange={(e) => onChange(e.target.checked ? [...selected, photo.id] : selected.filter((id) => id !== photo.id))} />
        <PhotoImage photo={photo} />
      </label>)}</div>}
  </div>;
}

export function ListingPhotoEditor({ listing, onSaved }: {
  listing: { id: string; crop_cycle_id: string; show_photos: boolean; shared_photo_ids: string[] }; onSaved: () => Promise<void>;
}) {
  const [selected, setSelected] = useState(listing.shared_photo_ids);
  const [busy, setBusy] = useState(false);
  async function save(sharing: boolean) {
    setBusy(true);
    try {
      await api(`/availability/${listing.id}`, { method: "PATCH", json: { show_photos: sharing, shared_photo_ids: sharing ? selected : [] } });
      if (!sharing) setSelected([]);
      await onSaved();
      toast.success(sharing ? "Selected photos shared." : "Photo sharing stopped.");
    } catch (err) { toast.error(err instanceof ApiError ? err.message : "Could not save photo sharing."); }
    finally { setBusy(false); }
  }
  return <details className="rounded-lg border p-3"><summary>Manage buyer photos · {listing.show_photos ? "Sharing enabled" : "Private"}</summary>
    <div className="mt-3 space-y-3"><PhotoPicker cycleId={listing.crop_cycle_id} selected={selected} onChange={setSelected} disabled={busy} />
      <div className="flex flex-wrap gap-2"><Button type="button" size="sm" disabled={busy || selected.length === 0} onClick={() => void save(true)}>Save shared photos</Button>
        <Button type="button" size="sm" variant="secondary" disabled={busy || !listing.show_photos} onClick={() => void save(false)}>Stop sharing photos</Button></div>
    </div></details>;
}

export function BuyerPhotoGallery({ availabilityId }: { availabilityId: string }) {
  const [photos, setPhotos] = useState<Photo[] | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    void api<Photo[]>(`/availability/${availabilityId}/photos`).then(
      (items) => { if (active) setPhotos(items); },
      () => { if (active) setError(true); },
    );
    return () => { active = false; };
  }, [availabilityId]);
  if (error) return <p className="text-xs">Crop photos could not be loaded.</p>;
  if (!photos) return <p className="text-xs">Loading crop photos…</p>;
  if (!photos.length) return null;
  return <div className="mt-3 space-y-2"><p className="text-sm font-medium">Farmer-uploaded photos</p>
    <p className="text-xs">Photos are shared by the farmer; they do not certify crop quality.</p>
    <div className="grid grid-cols-2 gap-2">{photos.map((photo) => <PhotoImage key={photo.id} photo={photo} />)}</div></div>;
}
