import { useRef, useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { Field } from "@/components/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Camera, RefreshCw, RotateCcw } from "lucide-react";
import { mediaUrl, siteUrl, ORANGE_BTN } from "./websiteKit";

const WIDEST = 2400;
/** Pictures from a phone are large. They are made smaller here, so that the upload is quick on a mobile connection too. */
const shrink = async (file) => {
  try {
    const bmp = await window.createImageBitmap(file, { imageOrientation: "from-image" });
    const k = Math.min(1, WIDEST / Math.max(bmp.width, bmp.height));
    if (k === 1 && file.size < 4 * 1024 * 1024) return file;
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.88));
    return blob ? new File([blob], "photo.jpg", { type: "image/jpeg" }) : file;
  } catch { return file; }
};

const shownOn = (pages) => {
  if (!pages.length) return "Not shown at the moment";
  const names = pages.slice(0, 3).map((p) => p.title), more = pages.length - names.length;
  return `On: ${names.join(", ")}${more > 0 ? ` and ${more} more page${more > 1 ? "s" : ""}` : ""}`;
};

const PhotoCard = ({ photo, canManage, busy, uploading, onPick, onBack, onWords }) => {
  const ref = useRef(null), own = photo.own;
  return (
    <Card className="border-gray-200/80 shadow-sm overflow-hidden flex flex-col" data-testid={`photo-${photo.key}`}>
      <div className="relative aspect-[6/5] bg-gray-100">
        <img src={own ? mediaUrl(own.image) : siteUrl(photo.thumb)} alt={own ? own.alt : photo.shows} loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
        {own && <span className="absolute left-2.5 top-2.5 rounded-full bg-white px-2.5 py-1 text-xs font-medium text-gray-900 shadow-sm">Your own picture</span>}
        {uploading && <span className="absolute inset-0 bg-white/70 flex items-center justify-center text-sm font-medium text-gray-800"><RefreshCw className="h-4 w-4 mr-2 animate-spin text-[#F26B21]" /> Uploading…</span>}
      </div>
      <CardContent className="p-4 flex flex-col gap-3 flex-1">
        <div className="space-y-1 flex-1 min-w-0">
          <p className="text-sm font-medium text-gray-900 break-words">{own ? own.alt || "Without a description" : photo.shows}</p>
          <p className="text-[13px] text-gray-500 break-words">{shownOn(photo.pages)}</p>
          {!own && photo.by && <p className="text-[13px] text-gray-400">Stock photograph by {photo.by}</p>}
        </div>
        {canManage && (
          <div className="flex flex-wrap gap-2">
            <input ref={ref} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" data-testid={`photo-file-${photo.key}`}
              onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onPick(photo, f); }} />
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => ref.current?.click()}><Camera className="h-3.5 w-3.5 mr-1.5" /> {own ? "Change" : "Use my own"}</Button>
            {own && <Button type="button" size="sm" variant="ghost" className="text-gray-600" disabled={busy} onClick={() => onWords(photo)}>Description</Button>}
            {own && <Button type="button" size="sm" variant="ghost" className="text-gray-600" disabled={busy} onClick={() => onBack(photo)} data-testid={`photo-back-${photo.key}`}><RotateCcw className="h-3.5 w-3.5 mr-1.5" /> Stock photograph</Button>}
          </div>
        )}
      </CardContent>
    </Card>
  );
};

/** v4.14 The photographs of the website: which one is shown where, and a picture of our own in the place of any of them. */
export default function PhotosTab({ data, canManage, busy, run }) {
  const [uploading, setUploading] = useState("");
  const [draft, setDraft] = useState(null);         // {photo, image, alt}
  const photos = data.photos || [];
  const pick = async (photo, file) => {
    setUploading(photo.key);
    try {
      const fd = new FormData();
      fd.append("file", await shrink(file));
      const r = await api.post("/website/media?photo=true", fd);
      setDraft({ photo, image: r.data.path, alt: "" });
    } catch (err) { toast.error(apiError(err)); }
    setUploading("");
  };
  const save = async (e) => {
    e.preventDefault();
    const { photo, image, alt } = draft;
    if (await run(() => api.put("/website-settings", { photos: { [photo.key]: { image, alt } } }), "Picture saved")) setDraft(null);
  };
  return (
    <div className="space-y-4" data-testid="website-photos">
      <Card className="border-gray-200/80 shadow-sm">
        <CardContent className="p-5 space-y-1.5">
          <h3 className="font-semibold text-gray-900">Photographs</h3>
          <p className="text-sm text-gray-600">The website shows everyday work in stock photographs. Pictures of your own say more: your people at work, a finished installation, your products. Hold the phone sideways, take them in good light, and at least 1,000 pixels wide.</p>
          <p className="text-sm text-gray-500">Only pictures you took or may use, and only people who have agreed to be on the website. No names, screens or papers of a client.</p>
        </CardContent>
      </Card>
      {photos.length
        ? <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {photos.map((p) => <PhotoCard key={p.key} photo={p} canManage={canManage} busy={busy || !!uploading} uploading={uploading === p.key} onPick={pick}
            onBack={(x) => run(() => api.put("/website-settings", { photos: { [x.key]: { image: "" } } }), "Stock photograph is back")} onWords={(x) => setDraft({ photo: x, image: x.own.image, alt: x.own.alt || "" })} />)}
        </div>
        : <p className="text-sm text-gray-500">The photographs appear here after the website has been published once.</p>}
      <Dialog open={!!draft} onOpenChange={(o) => !o && !busy && setDraft(null)}>
        <DialogContent className="max-w-lg">
          {draft && (
            <form onSubmit={save} className="space-y-4">
              <DialogHeader>
                <DialogTitle>Put this picture on the website?</DialogTitle>
                <DialogDescription>{shownOn(draft.photo.pages)}. The edges are cut to fit each place.</DialogDescription>
              </DialogHeader>
              <img src={mediaUrl(draft.image)} alt="" className="w-full max-h-72 object-cover rounded-xl bg-gray-100" />
              <Field label="What does it show?" hint="Read aloud to people who can't see the picture, and used by Google. Example: A fitter mounts a solar panel on a factory roof">
                <Input value={draft.alt} onChange={(e) => setDraft({ ...draft, alt: e.target.value })} maxLength={160} autoFocus data-testid="photo-alt" />
              </Field>
              <DialogFooter className="gap-2">
                <Button type="button" variant="outline" onClick={() => setDraft(null)} disabled={busy}>Cancel</Button>
                <Button type="submit" disabled={busy} className={ORANGE_BTN} data-testid="photo-save">{busy ? "Publishing…" : "Save and publish"}</Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
