"use client";

import { useEffect, useRef, useState } from "react";
import { FileText, ImageIcon, Loader2, Upload, Video } from "lucide-react";
import { type MediaAsset, useMediaAssets, useUploadMedia } from "@/hooks/use-messaging";
import { cn } from "@/lib/utils";
import { apiClient } from "@/lib/axios";

const ACCEPT: Record<string, string> = { IMAGE: "image/jpeg,image/png", VIDEO: "video/mp4", DOCUMENT: "application/pdf" };
const ICON = { IMAGE: ImageIcon, VIDEO: Video, DOCUMENT: FileText };

export function MediaPicker({ kind, value, onChange }: { kind: "IMAGE" | "VIDEO" | "DOCUMENT"; value?: string; onChange: (id: string) => void }) {
  const { data = [] } = useMediaAssets();
  const upload = useUploadMedia();
  const input = useRef<HTMLInputElement>(null);
  const items = data.filter((a: MediaAsset) => a.kind === kind);
  const Icon = ICON[kind];

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {items.map((a) => (
          <button key={a.id} type="button" onClick={() => onChange(a.id)}
            className={cn("flex w-28 flex-col items-center gap-1 rounded-lg border p-2 text-xs",
              value === a.id ? "border-primary ring-2 ring-primary/30" : "hover:bg-muted")}>
            {kind === "IMAGE" ? (
              <MediaThumb id={a.id} />
            ) : (
              <Icon className="size-8 text-muted-foreground" />
            )}
            <span className="w-full truncate">{a.file_name}</span>
          </button>
        ))}
        <button type="button" onClick={() => input.current?.click()}
          className="flex w-28 flex-col items-center justify-center gap-1 rounded-lg border border-dashed p-2 text-xs text-muted-foreground hover:bg-muted">
          {upload.isPending ? <Loader2 className="size-6 animate-spin" /> : <Upload className="size-6" />}
          Upload
        </button>
      </div>
      <input ref={input} type="file" hidden accept={ACCEPT[kind]}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) upload.mutate(f, { onSuccess: (a) => onChange(a.id) });
          e.target.value = "";
        }} />
      <p className="text-xs text-muted-foreground">
        {kind === "IMAGE" ? "JPG or PNG, up to 5 MB." : kind === "VIDEO" ? "MP4, up to 16 MB." : "PDF, up to 10 MB."}
      </p>
    </div>
  );
}

function MediaThumb({ id }: { id: string }) {
  // The file is behind auth, so fetch it as a blob.
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let made: string | null = null;
    apiClient
      .get(`/messaging/media/${id}/content`, { responseType: "blob" })
      .then((r) => {
        made = URL.createObjectURL(r.data);
        setUrl(made);
      })
      .catch(() => undefined);
    return () => {
      if (made) URL.revokeObjectURL(made);
    };
  }, [id]);
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={url} alt="" className="h-16 w-full rounded object-cover" />
  ) : (
    <div className="h-16 w-full animate-pulse rounded bg-muted" />
  );
}
