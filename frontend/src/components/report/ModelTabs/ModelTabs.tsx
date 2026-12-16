"use client";

import { motion } from "motion/react";
import { useId } from "react";
import { cx } from "@/lib/cx";
import { SHORT_NAME, modelsIn, type ModelId } from "@/domain/model";
import { levelOf } from "@/domain/priority";
import styles from "./ModelTabs.module.css";

/** One tab per model, each with that model's priority score, so they can be compared. */
export function ModelTabs({ value, onChange, scores }: { value: ModelId; onChange: (m: ModelId) => void; scores: Partial<Record<ModelId, number>> }) {
  const id = useId();
  return (
    <div className={styles.tabs} role="tablist" aria-label="Model">
      {modelsIn(scores).map((m) => {
        const on = m === value;
        const score = scores[m] ?? 0;
        return (
          <button key={m} type="button" role="tab" aria-selected={on} className={cx(styles.tab, on && styles.on)} onClick={() => onChange(m)}>
            {on && <motion.span layoutId={`model-pill-${id}`} className={styles.pill} transition={{ type: "spring", damping: 30, stiffness: 380 }} />}
            <span className={styles.name}>{SHORT_NAME[m]}</span>
            <span className={styles.score} data-level={levelOf(score)}>
              <i />
              {score.toFixed(1)}
            </span>
          </button>
        );
      })}
    </div>
  );
}
