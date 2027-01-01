"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { truncateHash } from "@/lib/format";
import styles from "./CopyHash.module.css";

export function CopyHash({
  value,
  label,
  full = false,
}: {
  value: string;
  label?: string;
  full?: boolean;
}) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard API unavailable in non-secure context
    }
  }

  return (
    <span className={`${styles.wrap} ${full ? styles.full : ""}`} title={value}>
      <span>{full ? value : truncateHash(value)}</span>
      <button
        type="button"
        onClick={handleCopy}
        className={styles.btn}
        aria-label={copied ? "Copied hash" : `Copy ${label ?? "hash"}`}
      >
        {copied ? <Check size={13} strokeWidth={1.75} /> : <Copy size={13} strokeWidth={1.5} />}
      </button>
    </span>
  );
}
