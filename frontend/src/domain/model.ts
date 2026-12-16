/* The frozen models: three on the 148 features (notebook 14b) and the CNN on the raw squares (notebook 11_4_cnn).
   Every photo is checked by all of them; reports saved before the CNN was added have only the first three. */
export type ModelId = "mlp" | "cnn" | "svm" | "softmax";

/** The three tabs. The "Neural network" tab opens a menu of the networks below. */
export type TabId = "nn" | "svm" | "softmax";
export const TAB_ORDER: TabId[] = ["nn", "svm", "softmax"];
export const NEURAL_MODELS: ModelId[] = ["mlp", "cnn"];
export const tabOf = (m: ModelId): TabId => (NEURAL_MODELS.includes(m) ? "nn" : (m as TabId));

/** Every model, in display order. The first one is the default view (and the report card preview). */
export const MODEL_ORDER: ModelId[] = ["mlp", "cnn", "svm", "softmax"];
export const DEFAULT_MODEL: ModelId = "mlp";
export const SHORT_NAME: Record<ModelId, string> = { mlp: "MLP", cnn: "CNN", svm: "SVM", softmax: "Softmax" };
export const TAB_NAME: Record<TabId, string> = { nn: "Neural network", svm: "SVM", softmax: "Softmax" };
/** One line under each network in the menu. */
export const NEURAL_HINT: Record<string, string> = {
  mlp: "148 features → 2 hidden layers",
  cnn: "Raw pixels → small CNN, from scratch",
};

/** The models that have a result, in display order. */
export const modelsIn = (results: Partial<Record<ModelId, unknown>>): ModelId[] => MODEL_ORDER.filter((m) => results[m]);

/** Scores on a whole data split, 0–1. */
export interface Metrics {
  macroF1: number;
  potholeRecall: number; // share of real potholes found
  cleanRoadFlagged: number; // share of clean squares wrongly called damage
}

export interface ModelInfo {
  id: ModelId;
  title: string;
  description: string;
  status: string; // "first pass", "tuned + Phase 12"
  validation: Metrics;
  test: Metrics | null; // null until the final test (Phase 13) has run
}
