"use client";

import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { cx } from "@/lib/cx";
import { DEFAULT_MODEL, NEURAL_HINT, NEURAL_MODELS, SHORT_NAME, TAB_NAME, TAB_ORDER, tabOf, type ModelId, type TabId } from "@/domain/model";
import { levelOf } from "@/domain/priority";
import styles from "./ModelTabs.module.css";

type Scores = Partial<Record<ModelId, number>>;
type Pos = { left: number; width: number; top?: number; bottom?: number };

function Score({ value }: { value: number | undefined }) {
  if (value === undefined) return <span className={styles.score}>–</span>;
  return (
    <span className={styles.score} data-level={levelOf(value)}>
      <i />
      {value.toFixed(1)}
    </span>
  );
}

/**
 * One tab per kind of model, each with its priority score, so they can be compared. The "Neural network" tab
 * opens a menu of the two networks (MLP on the 148 features, CNN on the raw squares). A network that didn't run
 * on this check (reports saved before the CNN was added) is listed but can't be picked.
 * The menu is portalled to <body> with fixed positioning, like Select, so drawers and sheets don't clip it.
 */
export function ModelTabs({ value, onChange, scores }: { value: ModelId; onChange: (m: ModelId) => void; scores: Scores }) {
  const id = useId();
  const nnTab = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLUListElement>(null);
  const [net, setNet] = useState<ModelId>(tabOf(value) === "nn" ? value : DEFAULT_MODEL); // the network the tab shows
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pos, setPos] = useState<Pos | null>(null);
  const current = tabOf(value);
  const ran = (m: ModelId) => scores[m] !== undefined;

  useEffect(() => {
    if (tabOf(value) === "nn") setNet(value);
  }, [value]);

  const place = useCallback(() => {
    const r = nnTab.current?.getBoundingClientRect();
    if (!r) return;
    const width = Math.min(Math.max(r.width, 270), window.innerWidth - 16);
    const left = Math.min(Math.max(8, r.left), window.innerWidth - width - 8);
    const below = window.innerHeight - r.bottom;
    const needed = NEURAL_MODELS.length * 60 + 20;
    setPos(below < needed && r.top > below ? { left, width, bottom: window.innerHeight - r.top + 6 } : { left, width, top: r.bottom + 6 });
  }, []);

  const show = () => {
    place();
    setActive(Math.max(0, NEURAL_MODELS.indexOf(net)));
    setOpen(true);
  };
  const hide = (refocus = true) => {
    setOpen(false);
    if (refocus) nnTab.current?.focus();
  };
  const choose = (i: number) => {
    const m = NEURAL_MODELS[i];
    if (!m || !ran(m)) return;
    setNet(m);
    onChange(m);
    hide();
  };
  const step = (from: number, dir: 1 | -1) => {
    const n = NEURAL_MODELS.length;
    for (let k = 1; k <= n; k++) {
      const i = (from + dir * k + n) % n;
      if (ran(NEURAL_MODELS[i])) return i;
    }
    return from;
  };

  useEffect(() => {
    if (!open) return;
    menu.current?.focus();
    const outside = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!nnTab.current?.contains(t) && !menu.current?.contains(t)) hide(false);
    };
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place]);

  const onMenuKey = (e: KeyboardEvent) => {
    const keys: Record<string, () => void> = {
      ArrowDown: () => setActive((a) => step(a, 1)),
      ArrowUp: () => setActive((a) => step(a, -1)),
      Home: () => setActive(step(-1, 1)),
      End: () => setActive(step(NEURAL_MODELS.length, -1)),
      Enter: () => choose(active),
      " ": () => choose(active),
      Escape: () => hide(),
      Tab: () => hide(false),
    };
    if (!keys[e.key]) return;
    if (e.key !== "Tab") e.preventDefault();
    e.stopPropagation(); // Escape here shouldn't also close a surrounding drawer
    keys[e.key]();
  };

  const pick = (t: TabId) => {
    if (t === "nn") return open ? hide(false) : show();
    hide(false);
    onChange(t);
  };

  return (
    <>
      <div className={styles.tabs} role="tablist" aria-label="Model">
        {TAB_ORDER.map((t) => {
          const on = t === current;
          const nn = t === "nn";
          return (
            <button
              key={t}
              ref={nn ? nnTab : undefined}
              type="button"
              role="tab"
              aria-selected={on}
              aria-haspopup={nn ? "menu" : undefined}
              aria-expanded={nn ? open : undefined}
              aria-controls={nn && open ? `${id}-menu` : undefined}
              className={cx(styles.tab, on && styles.on)}
              onClick={() => pick(t)}
              onKeyDown={nn ? (e) => ["ArrowDown", "Enter", " "].includes(e.key) && (e.preventDefault(), show()) : undefined}
            >
              {on && <motion.span layoutId={`model-pill-${id}`} className={styles.pill} transition={{ type: "spring", damping: 30, stiffness: 380 }} />}
              <span className={styles.name}>{TAB_NAME[t]}</span>
              {nn ? (
                <span className={styles.sub}>
                  <span className={styles.variant}>{SHORT_NAME[net]}</span>
                  <Score value={scores[net]} />
                  <svg className={cx(styles.chev, open && styles.chevOpen)} viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
                    <path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </span>
              ) : (
                <Score value={scores[t as ModelId]} />
              )}
            </button>
          );
        })}
      </div>
      {typeof document !== "undefined" &&
        createPortal(
          <AnimatePresence>
            {open && pos && (
              <motion.ul
                ref={menu}
                id={`${id}-menu`}
                role="menu"
                tabIndex={-1}
                aria-label="Neural network"
                aria-activedescendant={`${id}-${active}`}
                className={styles.menu}
                style={{ left: pos.left, width: pos.width, top: pos.top, bottom: pos.bottom }}
                initial={{ opacity: 0, y: pos.top !== undefined ? -6 : 6, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, transition: { duration: 0.12 } }}
                transition={{ duration: 0.18 }}
                onKeyDown={onMenuKey}
              >
                {NEURAL_MODELS.map((m, i) => {
                  const ok = ran(m);
                  const chosen = current === "nn" && m === value;
                  return (
                    <li
                      key={m}
                      id={`${id}-${i}`}
                      role="menuitemradio"
                      aria-checked={chosen}
                      aria-disabled={!ok || undefined}
                      className={cx(styles.item, i === active && styles.active, !ok && styles.disabled)}
                      onPointerMove={() => ok && setActive(i)}
                      onClick={() => choose(i)}
                    >
                      <span className={styles.check} aria-hidden="true">
                        {chosen ? "✓" : ""}
                      </span>
                      <span className={styles.itemText}>
                        <span className={styles.itemName}>{SHORT_NAME[m]}</span>
                        <span className={styles.hint}>{ok ? NEURAL_HINT[m] : "Didn't run on this check"}</span>
                      </span>
                      <Score value={scores[m]} />
                    </li>
                  );
                })}
              </motion.ul>
            )}
          </AnimatePresence>,
          document.body,
        )}
    </>
  );
}
