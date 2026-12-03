const STORAGE_KEY = "foodlabel-ai.preferences";

export const state = {
  files: [],
  profile: { allergens_to_avoid: [], diet: "none", goals: [] },
  options: { allergens: [], diets: [], goals: [] },
  lastRequest: null,
  activeController: null,
  objectUrls: [],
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
