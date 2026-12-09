import { useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowDown, ArrowUp, GripVertical, Pencil, X } from "lucide-react";

export interface ItemListRow {
  id: string;
  label: string;
  detail?: string;
  stale?: boolean;
}

export interface ItemListEditorProps {
  rows: ItemListRow[];
  /** The persisted order (block `props.order` or `skills.order`). */
  order?: string[];
  onReorder: (ids: string[]) => void;
  /** Row-content editor (items only; selection-only sources omit it). */
  onEdit?: (id: string) => void;
  /** Context exclude (items) — omitted when the row is a checkbox list. */
  onRemove?: (id: string) => void;
  /** Checkbox list mode (Skills manager). */
  checked?: Set<string>;
  onCheckedChange?: (id: string, checked: boolean) => void;
  checkboxLabel?: (row: ItemListRow) => string;
  /** Optional category heading inserted whenever the value changes. */
  groupBy?: (row: ItemListRow) => string | undefined;
  testIdPrefix: string;
  /** Accessible list label. */
  ariaLabel?: string;
}

/** Visible order: known ids from `order`, then the remainder in snapshot
 * order. Unknown ids are tolerated (a deleted profile item never breaks
 * the list). */
export function orderRows(rows: ItemListRow[], order: string[] = []): ItemListRow[] {
  const byId = new Map(rows.map((row) => [row.id, row]));
  const seen = new Set<string>();
  const ordered: ItemListRow[] = [];
  for (const id of order) {
    const row = byId.get(id);
    if (row && !seen.has(id)) {
      ordered.push(row);
      seen.add(id);
    }
  }
  for (const row of rows) {
    if (!seen.has(row.id)) ordered.push(row);
  }
  return ordered;
}

const actionButton =
  "flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded text-[var(--as-muted-fg)] transition-colors hover:bg-[var(--as-muted)] hover:text-[var(--as-fg)] focus-visible:outline focus-visible:outline-[var(--as-accent)] disabled:pointer-events-none disabled:opacity-30";

/**
 * Plan 230 U1/U3 — one visible list editor shared by section items and the
 * Skills manager. Drag, ↑/↓, Home/End reorder; the checkbox (skills) or
 * remove action (items) changes inclusion through the caller's surgical
 * context writer.
 */
export function ItemListEditor({
  rows,
  order = [],
  onReorder,
  onEdit,
  onRemove,
  checked,
  onCheckedChange,
  checkboxLabel,
  groupBy,
  testIdPrefix,
  ariaLabel,
}: ItemListEditorProps) {
  const { t } = useTranslation();
  const [dragId, setDragId] = useState<string | null>(null);
  const dragIdRef = useRef<string | null>(null);
  const [dragOverId, setDragOverId] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  const ordered = useMemo(() => orderRows(rows, order), [rows, order]);
  const ids = ordered.map((row) => row.id);

  const labelOf = (id: string) =>
    ordered.find((row) => row.id === id)?.label ?? id.slice(0, 8);

  const commit = (nextIds: string[], id: string) => {
    onReorder(nextIds);
    const position = nextIds.indexOf(id) + 1;
    if (position > 0) {
      setStatus(t("cvBuilder.list.moved", { name: labelOf(id), position }));
    }
  };

  const move = (id: string, delta: number) => {
    const index = ids.indexOf(id);
    const target = index + delta;
    if (index < 0 || target < 0 || target >= ids.length) return;
    const next = [...ids];
    next.splice(target, 0, next.splice(index, 1)[0]);
    commit(next, id);
  };

  const moveTo = (id: string, target: number) => {
    const index = ids.indexOf(id);
    if (index < 0 || target < 0 || target >= ids.length || target === index) return;
    const next = [...ids];
    next.splice(target, 0, next.splice(index, 1)[0]);
    commit(next, id);
  };

  const dropOn = (id: string) => {
    const moving = dragIdRef.current;
    if (!moving || moving === id) {
      dragIdRef.current = null;
      setDragId(null);
      setDragOverId(null);
      return;
    }
    const next = ids.filter((entry) => entry !== moving);
    next.splice(next.indexOf(id), 0, moving);
    commit(next, moving);
    dragIdRef.current = null;
    setDragId(null);
    setDragOverId(null);
  };

  return (
    <div
      className="min-w-0 overflow-hidden rounded-lg border border-[var(--as-border)]"
      data-testid={`${testIdPrefix}-editor`}
    >
      <ul
        className="space-y-0.5 p-1"
        aria-label={ariaLabel}
        data-testid={`${testIdPrefix}-list`}
      >
        {ordered.map((row, index) => {
          const group = groupBy?.(row);
          const previousGroup =
            index > 0 ? groupBy?.(ordered[index - 1]) : undefined;
          const showGroup = Boolean(group) && group !== previousGroup;
          return (
            <li key={row.id} data-testid={`${testIdPrefix}-group-row-${row.id}`}>
              {showGroup && (
                <p
                  className="px-1 pt-1.5 pb-0.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--as-muted-fg)]"
                  data-testid={`${testIdPrefix}-group-${group}`}
                >
                  {group}
                </p>
              )}
              <div
                draggable
                onDragStart={(event) => {
                  if (event.dataTransfer) {
                    event.dataTransfer.effectAllowed = "move";
                    event.dataTransfer.setData("text/plain", row.label);
                  }
                  setDragId(row.id);
                  dragIdRef.current = row.id;
                }}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragOverId(row.id);
                }}
                onDrop={(event) => {
                  event.preventDefault();
                  dropOn(row.id);
                }}
                onDragEnd={() => {
                  setDragId(null);
                  dragIdRef.current = null;
                  setDragOverId(null);
                }}
                className={`ca-list-row flex min-h-11 min-w-0 items-center gap-1 rounded-md px-1 py-0.5 text-xs transition-colors ${
                  dragOverId === row.id ? "cv-drop-slot" : ""
                } ${dragId === row.id ? "opacity-40" : ""}`}
                data-testid={`${testIdPrefix}-row-${row.id}`}
              >
                <span
                  draggable
                  role="button"
                  tabIndex={0}
                  onKeyDown={(event) => {
                    if (event.key === "ArrowUp") {
                      event.preventDefault();
                      move(row.id, -1);
                    } else if (event.key === "ArrowDown") {
                      event.preventDefault();
                      move(row.id, 1);
                    } else if (event.key === "Home") {
                      event.preventDefault();
                      moveTo(row.id, 0);
                    } else if (event.key === "End") {
                      event.preventDefault();
                      moveTo(row.id, ids.length - 1);
                    }
                  }}
                  className={`flex h-11 w-8 shrink-0 select-none cursor-grab items-center justify-center text-[var(--as-muted-fg)] ${
                    dragId === row.id ? "cursor-grabbing" : ""
                  } focus-visible:outline focus-visible:outline-[var(--as-accent)]`}
                  aria-label={t("cvBuilder.list.orderAria", { name: row.label })}
                  title={t("cvBuilder.items.dragTitle")}
                  data-testid={`${testIdPrefix}-handle-${row.id}`}
                >
                  <GripVertical className="h-3.5 w-3.5" aria-hidden />
                </span>
                {onCheckedChange && checked ? (
                  <input
                    id={`${testIdPrefix}-check-${row.id}`}
                    type="checkbox"
                    checked={checked.has(row.id)}
                    onChange={(event) =>
                      onCheckedChange(row.id, event.target.checked)
                    }
                    aria-label={
                      checkboxLabel?.(row) ??
                      t("cvBuilder.list.includeAria", { name: row.label })
                    }
                    data-testid={`${testIdPrefix}-check-${row.id}`}
                    className="h-4 w-4 shrink-0 accent-[var(--as-accent)]"
                  />
                ) : null}
                {onCheckedChange && checked ? (
                  <label
                    htmlFor={`${testIdPrefix}-check-${row.id}`}
                    className="ca-list-label flex min-h-11 min-w-[6rem] flex-1 cursor-pointer flex-col justify-center text-left"
                  >
                    <span className="flex items-start gap-1">
                      <span
                        className="line-clamp-2 min-w-0 break-words"
                        title={row.label}
                        data-testid={`${testIdPrefix}-label-${row.id}`}
                      >
                        {row.label}
                      </span>
                      {row.stale && (
                        <span
                          className="shrink-0 text-[10px] text-amber-700"
                          data-testid={`${testIdPrefix}-stale-${row.id}`}
                        >
                          {t("cvBuilder.items.profileChanged")}
                        </span>
                      )}
                    </span>
                    {row.detail && !groupBy && (
                      <span className="block truncate text-[10px] text-[var(--as-muted-fg)]">
                        {row.detail}
                      </span>
                    )}
                  </label>
                ) : onEdit ? (
                  <button
                    type="button"
                    className="ca-list-label flex min-h-11 min-w-[6rem] flex-1 cursor-pointer flex-col justify-center text-left"
                    aria-label={t("cvBuilder.sections.editItem", { name: row.label })}
                    title={t("cvBuilder.sections.editItem", { name: row.label })}
                    data-testid={`${testIdPrefix}-open-${row.id}`}
                    onClick={() => onEdit(row.id)}
                  >
                    <span className="flex items-start gap-1">
                      <span
                        className="line-clamp-2 min-w-0 break-words"
                        title={row.label}
                        data-testid={`${testIdPrefix}-label-${row.id}`}
                      >
                        {row.label}
                      </span>
                      {row.stale && (
                        <span
                          className="shrink-0 text-[10px] text-amber-700"
                          data-testid={`${testIdPrefix}-stale-${row.id}`}
                        >
                          {t("cvBuilder.items.profileChanged")}
                        </span>
                      )}
                    </span>
                    {row.detail && !groupBy && (
                      <span className="block truncate text-[10px] text-[var(--as-muted-fg)]">
                        {row.detail}
                      </span>
                    )}
                  </button>
                ) : (
                  <span className="ca-list-label min-w-[6rem] flex-1">
                    <span className="flex items-start gap-1">
                      <span
                        className="line-clamp-2 min-w-0 break-words"
                        title={row.label}
                        data-testid={`${testIdPrefix}-label-${row.id}`}
                      >
                        {row.label}
                      </span>
                      {row.stale && (
                        <span
                          className="shrink-0 text-[10px] text-amber-700"
                          data-testid={`${testIdPrefix}-stale-${row.id}`}
                        >
                          {t("cvBuilder.items.profileChanged")}
                        </span>
                      )}
                    </span>
                    {row.detail && !groupBy && (
                      <span className="block truncate text-[10px] text-[var(--as-muted-fg)]">
                        {row.detail}
                      </span>
                    )}
                  </span>
                )}
                <span className="ca-row-actions ml-auto flex shrink-0 items-center gap-0.5">
                  {onEdit && (
                    <button
                      type="button"
                      className={actionButton}
                      aria-label={t("cvBuilder.sections.editItem", { name: row.label })}
                      title={t("cvBuilder.sections.editItem", { name: row.label })}
                      data-testid={`${testIdPrefix}-edit-${row.id}`}
                      onClick={() => onEdit(row.id)}
                    >
                      <Pencil className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  )}
                  <span
                    className="ca-order-cluster flex shrink-0 items-center gap-0.5"
                    data-testid={`${testIdPrefix}-order-${row.id}`}
                  >
                    <button
                      type="button"
                      className={actionButton}
                      aria-label={t("cvBuilder.items.moveUpAria", { name: row.label })}
                      data-testid={`${testIdPrefix}-up-${row.id}`}
                      disabled={index === 0}
                      onClick={() => move(row.id, -1)}
                    >
                      <ArrowUp className="h-3.5 w-3.5" aria-hidden />
                    </button>
                    <button
                      type="button"
                      className={actionButton}
                      aria-label={t("cvBuilder.items.moveDownAria", { name: row.label })}
                      data-testid={`${testIdPrefix}-down-${row.id}`}
                      disabled={index === ordered.length - 1}
                      onClick={() => move(row.id, 1)}
                    >
                      <ArrowDown className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  </span>
                  {onRemove && (
                    <button
                      type="button"
                      className={`${actionButton} text-[var(--as-muted-fg)] hover:text-red-600`}
                      aria-label={t("cvBuilder.sections.removeItem", { name: row.label })}
                      title={t("cvBuilder.sections.removeItem", { name: row.label })}
                      data-testid={`${testIdPrefix}-remove-${row.id}`}
                      onClick={() => onRemove(row.id)}
                    >
                      <X className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  )}
                </span>
              </div>
            </li>
          );
        })}
      </ul>
      <p
        role="status"
        aria-live="polite"
        className="sr-only"
        data-testid={`${testIdPrefix}-status`}
      >
        {status}
      </p>
    </div>
  );
}
