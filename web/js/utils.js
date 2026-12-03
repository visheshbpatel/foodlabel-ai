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

export function svgIcon(name, className = "icon") {
  const paths = {
    share: [["path", { d: "M12 16V4m0 0L7 9m5-5 5 5M5 14v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5" }]],
    print: [["path", { d: "M7 8V4h10v4M7 17H5a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-2" }], ["path", { d: "M7 14h10v7H7z" }]],
    close: [["path", { d: "m18 6-12 12M6 6l12 12" }]],
    sparkle: [["path", { d: "m12 3 1.8 6.2L20 11l-6.2 1.8L12 19l-1.8-6.2L4 11l6.2-1.8L12 3Z" }]],
    warning: [["path", { d: "M12 3 2.8 20h18.4L12 3Z" }], ["path", { d: "M12 9v5m0 3h.01" }]],
    caution: [["path", { d: "M12 3 2.8 20h18.4L12 3Z" }], ["path", { d: "M12 9v5m0 3h.01" }]],
    info: [["circle", { cx: "12", cy: "12", r: "9" }], ["path", { d: "M12 11v5m0-8h.01" }]],
  };
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", className);
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  for (const [tag, attributes] of paths[name] || []) {
    const shape = document.createElementNS(svg.namespaceURI, tag);
    for (const [attribute, value] of Object.entries(attributes)) shape.setAttribute(attribute, value);
    svg.append(shape);
  }
  return svg;
}
