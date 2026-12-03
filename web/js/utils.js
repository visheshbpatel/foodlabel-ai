export function element(tag, options = {}) {
  const node = document.createElement(tag);
  if (options.className) node.className = options.className;
  if (options.text !== undefined) node.textContent = options.text;
  if (options.attrs) {
    for (const [name, value] of Object.entries(options.attrs)) {
      if (value !== undefined && value !== null) node.setAttribute(name, String(value));
    }
  }
  return node;
}

export function prettyName(value) {
  const names = {
    energy_kj: "Energy", energy_kcal: "Energy", sugars_g: "Sugars",
    added_sugars_g: "Added sugars", saturated_fat_g: "Saturated fat",
    trans_fat_g: "Trans fat", sodium_mg: "Sodium", salt_g: "Salt",
    fibre_g: "Fibre", protein_g: "Protein", carbs_g: "Carbohydrate",
    fat_g: "Fat", fruit_veg_percent: "Fruit & vegetables",
  };
  return names[value] || value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function formatNutrient(value, field) {
  if (value === null || value === undefined) return "Not available";
  const units = {
    energy_kj: "kJ", energy_kcal: "kcal", protein_g: "g", carbs_g: "g",
    sugars_g: "g", added_sugars_g: "g", fat_g: "g", saturated_fat_g: "g",
    trans_fat_g: "g", fibre_g: "g", salt_g: "g", sodium_mg: "mg",
  };
  return `${value} ${units[field] || ""}`.trim();
}

export function validateFiles(files, maxSizeBytes = 8 * 1024 * 1024) {
  if (!files.length) return "Choose at least one image.";
  if (files.length > 3) return "Choose up to 3 photos.";
  if (files.some((file) => !file.type.startsWith("image/"))) return "Please choose image files only.";
  if (files.some((file) => file.size > maxSizeBytes)) {
    return `Each photo must be ${Math.floor(maxSizeBytes / (1024 * 1024))} MB or smaller.`;
  }
  return "";
}

export function gradeColor(grade) {
  return ({ A: "var(--grade-a)", B: "var(--grade-b)", C: "var(--grade-c)", D: "var(--grade-d)", E: "var(--grade-e)" })[grade] || "var(--line)";
}
