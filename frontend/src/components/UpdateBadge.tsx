import { useEffect, useRef, useState, type JSX } from "react";
import { useTranslation } from "react-i18next";
import { Check, Copy } from "lucide-react";

import { getUpdateCheck, type UpdateCheck } from "@/api/version";
import { copyText } from "@/lib/clipboard";
import { isDesktop } from "@/lib/desktop";

const UPDATE_COMMAND =
  "curl -fsSL https://neuronection.com/install/career.sh | bash";

let updateCheckPromise: Promise<UpdateCheck | null> | null = null;

/** Fetched once per app boot from the public update-check endpoint and
 * cached so the badge never refetches; a failure reads as "no update". */
export function loadUpdateCheck(): Promise<UpdateCheck | null> {
  if (updateCheckPromise === null) {
    updateCheckPromise = getUpdateCheck().catch(() => null);
  }
  return updateCheckPromise;
}

export function clearUpdateCheckCache(): void {
  updateCheckPromise = null;
}

/** Discreet update indicator around the sidebar version text (ADR-0048:
 * check-only — the dot is a status, not an interruption; there is nothing
 * to dismiss and it clears itself once the app is on the offered
 * version). Click opens a popover with the release links and, on a
 * self-hosted web instance, the copyable upgrade command: the browser
 * cannot update the host, so the one-liner is the honest action. */
export function UpdateBadge({
  version,
  className = "text-[11px]",
}: {
  version: string;
  className?: string;
}): JSX.Element {
  const { t } = useTranslation();
  const [check, setCheck] = useState<UpdateCheck | null>(null);
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const rootRef = useRef<HTMLSpanElement>(null);
  const web = !isDesktop();

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1500);
    return () => window.clearTimeout(timer);
  }, [copied]);

  useEffect(() => {
    let alive = true;
    void loadUpdateCheck().then((value) => {
      if (alive) setCheck(value);
    });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const latest = check?.update_available ? check.latest_version : null;

  return (
    <span ref={rootRef} className="relative inline-flex items-center">
      <button
        type="button"
        aria-expanded={open}
        title={latest ? t("update.tooltip", { version: latest }) : undefined}
        onClick={() => setOpen((value) => !value)}
        className={`relative inline-flex items-center rounded font-medium text-slate-500 transition-colors hover:text-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-600 ${className}`}
      >
        v{version}
        {latest !== null && (
          <span
            aria-hidden
            className="absolute -right-1 -top-0.5 size-1.5 rounded-full bg-primary-600"
          />
        )}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={t("update.title")}
          className="absolute bottom-full left-0 z-50 mb-2 w-56 rounded-[var(--as-radius)] border border-slate-200 bg-white p-3 text-left shadow-lg"
        >
          <p className="text-xs font-semibold text-slate-900">
            {latest ? t("update.tooltip", { version: latest }) : `v${version}`}
          </p>
          <div className="mt-2 flex flex-col gap-1 text-xs">
            <a
              href={check?.release_url ?? "#"}
              target="_blank"
              rel="noreferrer"
              className="text-primary-600 hover:underline"
            >
              {t("update.releaseNotes")}
            </a>
            <a
              href={(check?.release_url ?? "").split("/tag/")[0]}
              target="_blank"
              rel="noreferrer"
              className="text-primary-600 hover:underline"
            >
              {t("update.allReleases")}
            </a>
          </div>
          {latest !== null && web && (
            <div className="mt-2 border-t border-slate-200 pt-2">
              <p className="text-xs font-semibold text-slate-900">{t("update.howToUpdate")}</p>
              <p className="mt-1 text-[11px] text-slate-600">{t("update.runOnServer")}</p>
              <div className="mt-1 flex items-start gap-1">
                <code className="block flex-1 break-all rounded bg-slate-100 px-1.5 py-1 font-mono text-[10px] leading-snug text-slate-700">
                  {UPDATE_COMMAND}
                </code>
                <button
                  type="button"
                  onClick={() => {
                    void copyText(UPDATE_COMMAND).then((ok) => {
                      if (ok) setCopied(true);
                    });
                  }}
                  aria-label={t("update.copyCommand")}
                  title={t("update.copyCommand")}
                  className="shrink-0 rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-600"
                >
                  {copied ? <Check size={12} aria-hidden /> : <Copy size={12} aria-hidden />}
                </button>
              </div>
              <span className="sr-only" aria-live="polite">
                {copied ? t("update.copied") : ""}
              </span>
            </div>
          )}
        </div>
      )}
    </span>
  );
}
