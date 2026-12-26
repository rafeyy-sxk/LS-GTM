"use client";

import { Command } from "cmdk";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

const ITEMS = [
  ["Overview", "/overview"],
  ["Demand Radar", "/demand"],
  ["Signals", "/signals"],
  ["Communities", "/communities"],
  ["Filters", "/filters"],
  ["Qualified", "/qualified"],
  ["Dossiers", "/dossiers"],
  ["Pipeline", "/pipeline"],
  ["Drafts", "/outreach"],
  ["Replies", "/replies"],
  ["Settings", "/settings"],
];

export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const router = useRouter();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 bg-black/40 p-4" onClick={() => setOpen(false)}>
      <Command className="mx-auto mt-24 max-w-lg overflow-hidden rounded-2xl border border-border bg-card shadow-2xl" onClick={(event) => event.stopPropagation()}>
        <Command.Input placeholder="Jump to a view…" className="w-full border-b border-border bg-transparent px-4 py-3 text-sm outline-none" />
        <Command.List className="max-h-72 overflow-auto p-2">
          {ITEMS.map(([label, href]) => (
            <Command.Item
              key={href}
              className="cursor-pointer rounded-lg px-3 py-2 text-sm aria-selected:bg-zinc-100 aria-selected:text-foreground dark:aria-selected:bg-zinc-800"
              onSelect={() => {
                router.push(href);
                setOpen(false);
              }}
            >
              {label}
            </Command.Item>
          ))}
        </Command.List>
      </Command>
    </div>
  );
}
