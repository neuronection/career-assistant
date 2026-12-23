import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Check, X } from "lucide-react";

import {
  dismissNotifications,
  fetchNotifications,
  markNotificationsRead,
  notificationLink,
} from "@/api/engagement";
import type { NotificationItem } from "@/types/wire";

/**
 * The notifications inbox (plan 84): a full-page view of the same persisted
 * notification rows the bell summarises. Preferences stay at
 * `/settings/notifications`; this page only reads, marks read, dismisses and
 * follows a row's app link.
 */
export function NotificationsInbox() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    setLoadError(false);
    void fetchNotifications({ limit: 100 })
      .then((r) => {
        setItems(r.items);
        setLoadError(false);
      })
      .catch(() => setLoadError(true))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const openItem = (item: NotificationItem) => {
    setError(null);
    const link = notificationLink(item);
    if (item.status === "unread") {
      setItems((prev) =>
        prev.map((x) =>
          x.id === item.id
            ? { ...x, status: "read", read_at: new Date().toISOString() }
            : x,
        ),
      );
    }
    // Navigating is the row's primary action; the mark-read call is an
    // optional side effect and must never swallow the link.
    void markNotificationsRead([item.id]).catch(() =>
      setError(t("notificationsPage.actionError")),
    );
    if (link) navigate(link);
  };

  const dismiss = (item: NotificationItem) => {
    setError(null);
    const previous = items;
    setItems((prev) => prev.filter((x) => x.id !== item.id));
    void dismissNotifications([item.id]).catch(() => {
      setItems(previous);
      setError(t("notificationsPage.actionError"));
    });
  };

  const markAll = () => {
    setError(null);
    const previous = items;
    setItems((prev) =>
      prev.map((x) =>
        x.status === "unread"
          ? { ...x, status: "read", read_at: new Date().toISOString() }
          : x,
      ),
    );
    void markNotificationsRead([]).catch(() => {
      setItems(previous);
      setError(t("notificationsPage.actionError"));
    });
  };

  const unread = items.filter((x) => x.status === "unread").length;

  return (
    <div className="mx-auto w-full max-w-3xl p-4 sm:p-6">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            {t("notificationBell.title")}
          </h1>
          <p className="text-sm text-slate-500">
            {t("notificationBell.unreadCount", { count: unread })}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={markAll}
            disabled={unread === 0}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 disabled:opacity-50"
          >
            <Check className="h-3.5 w-3.5" aria-hidden />
            {t("notificationBell.markAllRead")}
          </button>
          <Link
            to="/settings/notifications"
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            {t("notificationsPage.preferences")}
          </Link>
        </div>
      </header>

      {loadError ? (
        <div
          role="alert"
          className="mb-3 flex items-center justify-between gap-2 rounded-lg border border-[var(--as-danger)] px-3 py-2 text-xs text-[var(--as-danger)]"
        >
          <span>{t("notificationsPage.loadError")}</span>
          <button
            type="button"
            onClick={() => load()}
            className="rounded border border-current px-2 py-1 font-medium"
          >
            {t("common.retry")}
          </button>
        </div>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="mb-3 rounded-lg border border-[var(--as-danger)] px-3 py-2 text-xs text-[var(--as-danger)]"
        >
          {error}
        </p>
      ) : null}

      {loading ? (
        <p className="py-10 text-center text-sm text-slate-400">
          {t("common.loading")}
        </p>
      ) : items.length === 0 ? (
        loadError ? null : (
          <p className="rounded-xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-400">
            {t("notificationBell.empty")}
          </p>
        )
      ) : (
        <ul className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          {items.map((item) => (
            <li
              key={item.id}
              className={`flex items-start gap-1 border-b border-slate-100 last:border-b-0 ${
                item.status === "read" || item.status === "dismissed"
                  ? "opacity-60"
                  : ""
              }`}
            >
              <button
                type="button"
                onClick={() => openItem(item)}
                className="flex-1 px-4 py-3 text-left hover:bg-slate-50"
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium text-slate-900">
                    {item.title}
                  </span>
                  {item.status === "unread" ? (
                    <span
                      aria-hidden
                      className="h-2 w-2 shrink-0 rounded-full bg-primary-500"
                    />
                  ) : null}
                </span>
                {item.body ? (
                  <span className="mt-0.5 line-clamp-2 block text-xs text-slate-500">
                    {item.body}
                  </span>
                ) : null}
              </button>
              <button
                type="button"
                aria-label={t("notificationBell.dismissAria")}
                onClick={() => dismiss(item)}
                className="mr-1 mt-2 rounded p-2 text-slate-300 hover:bg-slate-100 hover:text-slate-500"
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
