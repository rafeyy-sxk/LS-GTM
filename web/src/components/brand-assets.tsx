"use client";

import Image from "next/image";
import { logoKey } from "@/lib/brand";
import { cn } from "@/lib/utils";

export function Icon3D({
  name,
  size = 56,
  className,
  alt = "",
}: {
  name: string;
  size?: number;
  className?: string;
  alt?: string;
}) {
  return (
    <Image
      src={`/assets/3d/${name}.png`}
      alt={alt}
      width={size}
      height={size}
      sizes={`${size}px`}
      className={cn("icon-3d h-auto w-auto select-none", className)}
      style={{ width: size, height: size }}
    />
  );
}

export function BrandLogo({ source, size = 20, className }: { source?: string | null; size?: number; className?: string }) {
  const key = logoKey(source);
  if (!key) {
    return <Icon3D name="globe" size={size} className={className} alt="" />;
  }
  return (
    <Image
      src={`/assets/logos/${key}.png`}
      alt=""
      width={size}
      height={size}
      sizes={`${size}px`}
      className={cn("rounded-sm bg-white object-contain", className)}
      style={{ width: size, height: size }}
    />
  );
}

export function SourceChip({ source, label }: { source?: string | null; label?: string }) {
  if (!source) return null;
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-background/80 px-2 py-0.5 text-xs font-medium">
      <BrandLogo source={source} size={14} />
      <span className="capitalize">{label || source.replace(/^community:/, "").replace(/^intent:/, "").replaceAll("-", " ")}</span>
    </span>
  );
}

export function EmptyState({ icon, title, detail }: { icon: string; title: string; detail?: string }) {
  return (
    <div className="flex items-center gap-4 rounded-2xl border border-dashed border-border bg-card/70 px-4 py-5">
      <Icon3D name={icon} size={64} />
      <div>
        <div className="font-medium">{title}</div>
        {detail && <p className="mt-1 text-sm text-muted-foreground">{detail}</p>}
      </div>
    </div>
  );
}
