// Team chat dialogs: new message, new channel, browse channels, conversation details, start a meeting, chat settings.
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Hash, Lock, Search, Video, ExternalLink, Check, LogOut, UserPlus, X, Link2 } from "lucide-react";
import { apiError } from "@/lib/api";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Avatar, convTitle } from "@/pages/chat/ChatParts";

/** Search and tick people. */
const PeoplePicker = ({ s, selected, onChange, exclude = [], testid }) => {
  const [q, setQ] = useState("");
  const list = useMemo(() => [...s.people.values()].filter((p) => p.id !== s.me && !exclude.includes(p.id)
    && (!q || `${p.name} ${p.designation} ${p.location}`.toLowerCase().includes(q.toLowerCase()))), [s.people, s.me, exclude, q]);
  const toggle = (id) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);
  return (
    <div data-testid={testid}>
      {selected.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mb-2">
          {selected.map((id) => (
            <span key={id} className="inline-flex items-center gap-1 rounded-full bg-[#FFF1E6] text-[#9A3412] text-xs font-semibold pl-2.5 pr-1 py-1">
              {s.people.get(id)?.name}
              <button type="button" onClick={() => toggle(id)} aria-label={`Remove ${s.people.get(id)?.name}`} className="h-5 w-5 rounded-full flex items-center justify-center hover:bg-orange-200"><X className="h-3 w-3" /></button>
            </span>
          ))}
        </div>
      )}
      <div className="relative">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search people" className="pl-9" data-testid={testid && `${testid}-search`} />
      </div>
      <div className="mt-2 max-h-64 overflow-y-auto -mx-1 px-1 space-y-0.5">
        {list.length === 0 && <p className="text-sm text-gray-500 py-4 text-center">No one matches “{q}”.</p>}
        {list.map((p) => {
          const on = selected.includes(p.id);
          return (
            <button type="button" key={p.id} onClick={() => toggle(p.id)} data-testid={testid && `${testid}-person-${p.id}`}
              className={`w-full flex items-center gap-3 px-2 py-2 rounded-lg text-left ${on ? "bg-[#FFF1E6]" : "hover:bg-gray-50"}`}>
              <Avatar person={p} size={32} online={s.online.has(p.id)} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-gray-900 truncate">{p.name}</span>
                <span className="block text-xs text-gray-500 truncate">{[p.designation, p.location].filter(Boolean).join(" · ") || "Team member"}</span>
              </span>
              <span className={`h-5 w-5 rounded-md border flex items-center justify-center ${on ? "bg-[#F26B21] border-[#F26B21] text-white" : "border-gray-300"}`}>{on && <Check className="h-3.5 w-3.5" />}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};

export const NewMessageDialog = ({ open, onOpenChange, s, actions, onOpened }) => {
  const [sel, setSel] = useState([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setSel([]); }, [open]);
  const go = async () => {
    setBusy(true);
    try { const c = await actions.createDirect(sel); onOpenChange(false); onOpened(c.id); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>New message</DialogTitle><DialogDescription>Pick one person, or a few for a group message.</DialogDescription></DialogHeader>
        <PeoplePicker s={s} selected={sel} onChange={setSel} testid="chat-new-people" />
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={go} disabled={!sel.length || busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="chat-new-start">
            {sel.length > 1 ? "Start group message" : "Message"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

export const NewChannelDialog = ({ open, onOpenChange, s, actions, onOpened }) => {
  const [f, setF] = useState({ name: "", topic: "", private: false, members: [] });
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setF({ name: "", topic: "", private: false, members: [] }); }, [open]);
  const go = async () => {
    setBusy(true);
    try {
      const c = await actions.createChannel({ name: f.name, topic: f.topic, private: f.private, member_ids: f.members });
      onOpenChange(false); onOpened(c.id); toast.success(`#${c.name} is ready`);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md max-h-[90dvh] overflow-y-auto">
        <DialogHeader><DialogTitle>New channel</DialogTitle><DialogDescription>A place for a team, a client or a topic.</DialogDescription></DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="ch-name">Name</Label>
            <div className="relative"><Hash className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
              <Input id="ch-name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="erode-team" className="pl-9" maxLength={40} data-testid="chat-channel-name" /></div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ch-topic">What it's for <span className="text-gray-400 font-normal">(optional)</span></Label>
            <Input id="ch-topic" value={f.topic} onChange={(e) => setF({ ...f, topic: e.target.value })} placeholder="Daily work for the Erode office" maxLength={200} />
          </div>
          <label className="flex items-center justify-between gap-3 rounded-lg border border-gray-200 px-3 py-2.5">
            <span><span className="block text-sm font-medium text-gray-900 flex items-center gap-1.5"><Lock className="h-3.5 w-3.5" /> Private</span>
              <span className="block text-xs text-gray-500">Only people you add can find and read it.</span></span>
            <Switch checked={f.private} onCheckedChange={(v) => setF({ ...f, private: v })} data-testid="chat-channel-private" />
          </label>
          <div className="space-y-1.5"><Label>Add people <span className="text-gray-400 font-normal">(optional)</span></Label>
            <PeoplePicker s={s} selected={f.members} onChange={(m) => setF({ ...f, members: m })} testid="chat-channel-people" /></div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={go} disabled={f.name.trim().length < 2 || busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="chat-channel-create">Create channel</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

export const BrowseChannelsDialog = ({ open, onOpenChange, actions, onOpened }) => {
  const [rows, setRows] = useState(null);
  useEffect(() => { if (open) { setRows(null); actions.browse().then(setRows).catch(() => setRows([])); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const join = async (c) => {
    try { if (!c.member) await actions.join(c.id); onOpenChange(false); onOpened(c.id); }
    catch (e) { toast.error(apiError(e)); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Channels</DialogTitle><DialogDescription>Join a public channel, or open one you're in.</DialogDescription></DialogHeader>
        <div className="max-h-[60dvh] overflow-y-auto space-y-1" data-testid="chat-browse">
          {rows === null && <p className="text-sm text-gray-500 py-6 text-center">Loading…</p>}
          {rows?.length === 0 && <p className="text-sm text-gray-500 py-6 text-center">No channels yet.</p>}
          {rows?.map((c) => (
            <div key={c.id} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-gray-50">
              <span className="h-9 w-9 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0">{c.private ? <Lock className="h-4 w-4" /> : <Hash className="h-4 w-4" />}</span>
              <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-gray-900 truncate">{c.name}</span>
                <span className="block text-xs text-gray-500 truncate">{c.topic || "No description"} · {c.members} member{c.members === 1 ? "" : "s"}</span></span>
              <Button size="sm" variant={c.member ? "outline" : "default"} onClick={() => join(c)} data-testid={`chat-browse-${c.id}`}
                className={c.member ? "" : "bg-[#F26B21] hover:bg-[#E05A10] text-white"}>{c.member ? "Open" : "Join"}</Button>
            </div>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
};

export const DetailsSheet = ({ open, onOpenChange, s, conv, actions, onLeft }) => {
  const [edit, setEdit] = useState(null);
  const [adding, setAdding] = useState(null);
  useEffect(() => { if (open) { setEdit(null); setAdding(null); } }, [open, conv?.id]);
  if (!conv) return null;
  const channel = conv.kind === "channel";
  const manage = channel && ((conv.admins || []).includes(s.me) || s.canAdmin);
  const canAdd = channel && (manage || !conv.private);
  const run = async (fn, ok) => { try { await fn(); if (ok) toast.success(ok); } catch (e) { toast.error(apiError(e)); } };
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full sm:max-w-md overflow-y-auto" data-testid="chat-details">
        <SheetHeader><SheetTitle className="flex items-center gap-2">{channel ? (conv.private ? <Lock className="h-4 w-4" /> : <Hash className="h-4 w-4" />) : null}{convTitle(conv, s.people, s.me)}</SheetTitle></SheetHeader>
        <div className="mt-4 space-y-5">
          {channel && (edit ? (
            <div className="space-y-3 rounded-lg border border-gray-200 p-3">
              <div className="space-y-1.5"><Label>Name</Label><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} maxLength={40} disabled={conv.everyone} /></div>
              <div className="space-y-1.5"><Label>What it's for</Label><Textarea value={edit.topic} onChange={(e) => setEdit({ ...edit, topic: e.target.value })} maxLength={200} rows={2} /></div>
              {!conv.everyone && <label className="flex items-center justify-between text-sm"><span>Private</span><Switch checked={edit.private} onCheckedChange={(v) => setEdit({ ...edit, private: v })} /></label>}
              <div className="flex gap-2 justify-end"><Button variant="outline" size="sm" onClick={() => setEdit(null)}>Cancel</Button>
                <Button size="sm" className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => run(async () => { await actions.update(conv.id, edit); setEdit(null); }, "Saved")}>Save</Button></div>
            </div>
          ) : (
            <div>
              <p className="text-sm text-gray-600">{conv.topic || "No description yet."}</p>
              {manage && <button type="button" className="mt-1 text-xs font-semibold text-[#F26B21]" onClick={() => setEdit({ name: conv.name, topic: conv.topic || "", private: !!conv.private })}>Edit channel</button>}
            </div>
          ))}
          <label className="flex items-center justify-between gap-3 rounded-lg border border-gray-200 px-3 py-2.5">
            <span><span className="block text-sm font-medium text-gray-900">Mute</span><span className="block text-xs text-gray-500">No badge or phone alerts from this conversation.</span></span>
            <Switch checked={!!conv.muted} onCheckedChange={(v) => run(() => actions.mute(conv.id, v))} data-testid="chat-mute" />
          </label>
          <div>
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm font-semibold text-gray-900">{(conv.members || []).length} member{(conv.members || []).length === 1 ? "" : "s"}</span>
              {canAdd && !adding && <Button size="sm" variant="outline" onClick={() => setAdding([])} data-testid="chat-add-people"><UserPlus className="h-4 w-4 mr-1.5" /> Add people</Button>}
            </div>
            {adding && (
              <div className="rounded-lg border border-gray-200 p-3 mb-3">
                <PeoplePicker s={s} selected={adding} onChange={setAdding} exclude={conv.members || []} testid="chat-add-picker" />
                <div className="flex gap-2 justify-end mt-2"><Button variant="outline" size="sm" onClick={() => setAdding(null)}>Cancel</Button>
                  <Button size="sm" disabled={!adding.length} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => run(async () => { await actions.members(conv.id, adding, []); setAdding(null); }, "Added")}>Add</Button></div>
              </div>
            )}
            <div className="space-y-0.5">
              {(conv.members || []).map((id) => s.people.get(id) || { id, name: "Former teammate" }).sort((a, b) => a.name.localeCompare(b.name)).map((p) => (
                <div key={p.id} className="flex items-center gap-3 rounded-lg px-1 py-1.5">
                  <Avatar person={p} size={32} online={s.online.has(p.id)} />
                  <span className="min-w-0 flex-1"><span className="block text-sm text-gray-900 truncate">{p.id === s.me ? `${p.name} (you)` : p.name}</span>
                    <span className="block text-xs text-gray-500 truncate">{(conv.admins || []).includes(p.id) ? "Channel admin" : [p.designation, p.location].filter(Boolean).join(" · ")}</span></span>
                  {manage && p.id !== s.me && <button type="button" className="text-xs text-gray-500 hover:text-red-600" onClick={() => run(() => actions.members(conv.id, [], [p.id]), "Removed")}>Remove</button>}
                </div>
              ))}
            </div>
          </div>
          <Button variant="outline" className="w-full text-red-600 hover:text-red-700" data-testid="chat-leave"
            onClick={() => run(async () => { await actions.leave(conv.id); onOpenChange(false); onLeft(); }, channel ? `You left #${conv.name}` : "Hidden from your list")}>
            <LogOut className="h-4 w-4 mr-2" /> {channel ? "Leave channel" : "Hide conversation"}
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
};

const PROVIDERS = [
  { key: "google", label: "Google Meet", hint: "Opens a new meeting in Google Meet. Copy its link and paste it here." },
  { key: "zoom", label: "Zoom", hint: "Paste your Zoom meeting link." },
  { key: "teams", label: "Microsoft Teams", hint: "Paste your Teams meeting link." },
  { key: "jitsi", label: "Jitsi Meet", hint: "Free, no app needed: a link is made for you." },
];

export const MeetingDialog = ({ open, onOpenChange, s, conv, actions }) => {
  const [provider, setProvider] = useState("google");
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const saved = s.prefs?.meeting_url || "";
  useEffect(() => { if (open) { setProvider("google"); setUrl(""); setTitle(""); } }, [open]);
  const share = async (p, link) => {
    setBusy(true);
    try {
      await actions.meeting(conv.id, { provider: p, url: link, title });
      onOpenChange(false);
      toast.success("Meeting shared — tap Join to go in");
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const savedProvider = /meet\.google\.com/.test(saved) ? "google" : /zoom\.us/.test(saved) ? "zoom" : /teams\.(microsoft|live)\.com/.test(saved) ? "teams" : /meet\.jit\.si/.test(saved) ? "jitsi" : "other";
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle className="flex items-center gap-2"><Video className="h-5 w-5 text-[#F26B21]" /> Start a meeting</DialogTitle>
          <DialogDescription>The link goes into {conv?.kind === "channel" ? `#${conv.name}` : "this conversation"} with a Join button.</DialogDescription></DialogHeader>
        {saved && (
          <button type="button" disabled={busy} onClick={() => share(savedProvider, saved)} data-testid="chat-meeting-saved"
            className="w-full flex items-center gap-3 rounded-xl border border-orange-200 bg-[#FFF8F1] px-3 py-3 text-left hover:bg-[#FFF1E6]">
            <Link2 className="h-5 w-5 text-[#F26B21]" />
            <span className="min-w-0"><span className="block text-sm font-semibold text-gray-900">Use my meeting link</span><span className="block text-xs text-gray-600 truncate">{saved}</span></span>
          </button>
        )}
        <div className="space-y-1.5">
          <Label htmlFor="mt-title">Title <span className="text-gray-400 font-normal">(optional)</span></Label>
          <Input id="mt-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Quick catch-up" maxLength={120} />
        </div>
        <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Meeting app">
          {PROVIDERS.map((p) => (
            <button type="button" key={p.key} role="radio" aria-checked={provider === p.key} onClick={() => { setProvider(p.key); setUrl(""); }} data-testid={`chat-provider-${p.key}`}
              className={`rounded-lg border px-3 py-2.5 text-sm font-medium text-left ${provider === p.key ? "border-[#F26B21] bg-[#FFF1E6] text-[#9A3412]" : "border-gray-200 hover:bg-gray-50 text-gray-700"}`}>{p.label}</button>
          ))}
        </div>
        <p className="text-xs text-gray-500">{PROVIDERS.find((p) => p.key === provider)?.hint}</p>
        {provider === "google" && (
          <a href="https://meet.google.com/new" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#C2410C]" data-testid="chat-open-google">
            <ExternalLink className="h-4 w-4" /> Open Google Meet
          </a>
        )}
        {provider !== "jitsi" && (
          <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder={provider === "google" ? "https://meet.google.com/abc-defg-hij" : provider === "zoom" ? "https://zoom.us/j/…" : "https://teams.microsoft.com/l/meetup-join/…"}
            inputMode="url" data-testid="chat-meeting-url" />
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button disabled={busy || (provider !== "jitsi" && !url.trim())} onClick={() => share(provider, provider === "jitsi" ? "" : url.trim())}
            className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="chat-meeting-share">{provider === "jitsi" ? "Create and share" : "Share in chat"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

export const PrefsDialog = ({ open, onOpenChange, s, actions }) => {
  const [f, setF] = useState({ meeting_url: "", alerts: "mentions" });
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setF({ meeting_url: s.prefs?.meeting_url || "", alerts: s.prefs?.alerts || "mentions" }); }, [open, s.prefs]);
  const save = async () => {
    setBusy(true);
    try { await actions.savePrefs(f); onOpenChange(false); toast.success("Saved"); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const opts = [["all", "Every message", "Everything in your channels and messages"], ["mentions", "Direct messages, @mentions and meetings", "Recommended"], ["none", "None", "Only the badge in the app"]];
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Chat settings</DialogTitle></DialogHeader>
        <div className="space-y-5">
          <div className="space-y-1.5">
            <Label htmlFor="my-link">My meeting link</Label>
            <Input id="my-link" value={f.meeting_url} onChange={(e) => setF({ ...f, meeting_url: e.target.value })} placeholder="https://meet.google.com/… or Zoom / Teams link" inputMode="url" data-testid="chat-pref-link" />
            <p className="text-xs text-gray-500">Your regular Google Meet, Zoom or Teams room. Then “Start a meeting” shares it in one tap.</p>
          </div>
          <div className="space-y-1.5" role="radiogroup" aria-label="Phone alerts">
            <Label>Phone alerts</Label>
            {opts.map(([k, l, d]) => (
              <button type="button" key={k} role="radio" aria-checked={f.alerts === k} onClick={() => setF({ ...f, alerts: k })} data-testid={`chat-pref-alerts-${k}`}
                className={`w-full flex items-center justify-between gap-3 rounded-lg border px-3 py-2.5 text-left ${f.alerts === k ? "border-[#F26B21] bg-[#FFF1E6]" : "border-gray-200 hover:bg-gray-50"}`}>
                <span><span className="block text-sm font-medium text-gray-900">{l}</span><span className="block text-xs text-gray-500">{d}</span></span>
                {f.alerts === k && <Check className="h-4 w-4 text-[#F26B21]" />}
              </button>
            ))}
            <p className="text-xs text-gray-500">Phone alerts need alerts switched on for this device in Settings.</p>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={save} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="chat-pref-save">Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
