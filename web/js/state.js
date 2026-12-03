const STORAGE_KEY = "foodlabel-ai.preferences";
const HISTORY_KEY = "foodlabel-ai.history";

export const state = {
  files: [],
  profile: { allergens_to_avoid: [], diet: "none", goals: [] },
  options: { allergens: [], diets: [], goals: [] },
  lastRequest: null,
  activeController: null,
  objectUrls: [],
  history: [],
};

export function loadProfile() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
    if (Array.isArray(saved.allergens_to_avoid) && Array.isArray(saved.goals) && typeof saved.diet === "string") {
      state.profile = {
        allergens_to_avoid: saved.allergens_to_avoid,
        diet: saved.diet,
        goals: saved.goals,
      };
    }
  } catch {
    state.profile = { allergens_to_avoid: [], diet: "none", goals: [] };
  }
}

export function saveProfile() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state.profile));
  } catch {
    // Preferences still apply to this page if browser storage is unavailable.
  }
}

export function resetProfile() {
  state.profile = { allergens_to_avoid: [], diet: "none", goals: [] };
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Reset the in-memory profile even if browser storage is unavailable.
  }
}

export function loadHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    state.history = Array.isArray(saved)
      ? saved.filter((entry) => entry && typeof entry.date === "string" && entry.result && typeof entry.result === "object").slice(0, 10)
      : [];
  } catch {
    state.history = [];
  }
}

export function saveAnalysis(data) {
  const score = data.score?.score_0_100;
  const entry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    product_name: data.extracted?.product_name || "Your product",
    grade: data.score?.grade || "N/A",
    score: Number.isFinite(score) ? score : null,
    date: new Date().toISOString(),
    result: data,
  };
  const updatedHistory = [entry, ...state.history].slice(0, 10);
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(updatedHistory));
    state.history = updatedHistory;
    return true;
  } catch {
    return false;
  }
}

export function clearHistory() {
  state.history = [];
  try {
    localStorage.removeItem(HISTORY_KEY);
    return true;
  } catch {
    return false;
  }
}
