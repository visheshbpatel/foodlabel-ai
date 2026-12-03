import { element, formatNutrient, gradeColor, prettyName, svgIcon } from "./utils.js";

function card(className = "") {
  return element("article", { className: `section-card ${className}`.trim() });
}

function paragraph(text, className = "") {
  return element("p", { text: text || "", className });
}

function sectionTitle(text) {
  return element("h2", { text });
}

function list(items, className = "reason-list") {
  const ul = element("ul", { className });
  for (const item of items || []) ul.append(element("li", { text: typeof item === "string" ? item : item.text }));
  return ul;
}

function gradeRing(score) {
  const wrap = element("div", { className: "grade-wrap" });
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "grade-svg");
  svg.setAttribute("viewBox", "0 0 120 120");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Grade ${score.grade}, score ${score.score_0_100} out of 100`);
  const circle = document.createElementNS(svg.namespaceURI, "circle");
  circle.setAttribute("cx", "60"); circle.setAttribute("cy", "60"); circle.setAttribute("r", "51");
  circle.setAttribute("fill", "none"); circle.setAttribute("stroke", "var(--line)"); circle.setAttribute("stroke-width", "9");
  svg.append(circle);
  const progress = document.createElementNS(svg.namespaceURI, "circle");
  progress.setAttribute("cx", "60"); progress.setAttribute("cy", "60"); progress.setAttribute("r", "51");
  progress.setAttribute("fill", "none"); progress.setAttribute("stroke", gradeColor(score.grade)); progress.setAttribute("stroke-width", "9");
  progress.setAttribute("stroke-linecap", "round");
  progress.setAttribute("stroke-dasharray", "320 320");
  progress.setAttribute("stroke-dashoffset", "320");
  progress.setAttribute("transform", "rotate(-90 60 60)");
  svg.append(progress);
  const letter = document.createElementNS(svg.namespaceURI, "text");
  letter.setAttribute("x", "60"); letter.setAttribute("y", "53"); letter.setAttribute("text-anchor", "middle"); letter.setAttribute("dominant-baseline", "middle"); letter.setAttribute("class", "grade-letter");
  letter.textContent = score.grade;
  const number = document.createElementNS(svg.namespaceURI, "text");
  number.setAttribute("x", "60"); number.setAttribute("y", "91"); number.setAttribute("text-anchor", "middle"); number.setAttribute("class", "grade-score");
  number.textContent = `0/100`;
  svg.append(letter, number);
  wrap.append(svg, element("span", { className: "grade-caption", text: "Health grade" }));
  const target = Math.max(0, Math.min(100, Number(score.score_0_100) || 0));
  const circumference = 320;
  const updateScore = (value) => {
    progress.setAttribute("stroke-dashoffset", String(circumference - (value / 100) * circumference));
    number.textContent = `${Math.round(value)}/100`;
  };
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    updateScore(target);
  } else {
    requestAnimationFrame(() => {
      progress.classList.add("grade-progress");
      progress.setAttribute("stroke-dashoffset", String(circumference - (target / 100) * circumference));
      const start = performance.now();
      const count = (now) => {
        const progressRatio = Math.min(1, (now - start) / 900);
        const eased = 1 - (1 - progressRatio) ** 3;
        number.textContent = `${Math.round(target * eased)}/100`;
        if (progressRatio < 1) requestAnimationFrame(count);
      };
      requestAnimationFrame(count);
    });
  }
  return wrap;
}

function renderAlertBanner(personal) {
  if (!personal?.allergen_alerts?.length) return null;
  const banner = element("div", { className: "alert-banner", attrs: { role: "alert" } });
  banner.append(element("strong", { text: "Allergen alert" }), paragraph(` Contains: ${personal.allergen_alerts.join(", ")}. Always double-check the physical pack.`));
  return banner;
}

function renderHero(data, onRetry) {
  const score = data.score || {};
  const hero = card("hero-card");
  if (!score.rated) {
    const unrated = element("div", { className: "unrated-card" });
    unrated.append(sectionTitle("We couldn't rate this one"));
    unrated.append(element("h3", { text: data.extracted?.product_name || "Your product" }));
    unrated.append(paragraph(score.unrated_reason || "There wasn't enough readable nutrition information to calculate a grade."));
    unrated.append(paragraph("Try a clear, well-lit photo with the nutrition table filling the frame.", "muted"));
    const retry = element("button", { className: "button button-primary", text: "Try again", attrs: { type: "button" } });
    retry.addEventListener("click", onRetry);
    unrated.append(retry);
    hero.append(unrated);
    return hero;
  }
  const info = element("div");
  info.append(element("h2", { text: data.extracted?.product_name || "Your product" }));
  if (data.category) info.append(paragraph(data.category, "product-category"));
  const chips = element("div", { className: "chips-row" });
  chips.append(element("span", { className: "confidence-chip", text: `${score.confidence || "low"} confidence` }));
  const source = ({ vision: "Read by vision model", ocr: "Read by OCR", merged: "Vision model + OCR", text: "Pasted text" })[data.extraction_source] || "Label analyzed";
  chips.append(element("span", { className: "badge", text: source }));
  info.append(chips);
  hero.append(info, gradeRing(score));
  return hero;
}

function renderPersonal(personal) {
  if (!personal) {
    const prompt = card();
    prompt.append(sectionTitle("Is this good for you?"));
    prompt.append(paragraph("No personal fit check was returned for this analysis. Add preferences before your next scan to see how a product may fit your choices.", "muted"));
    return prompt;
  }
  const section = card("personal-card");
  section.dataset.verdict = personal.verdict || "okay";
  section.append(sectionTitle("Is this good for you?"));
  section.append(element("strong", { text: personal.headline || "Preference check complete." }));
  if (personal.reasons?.length) section.append(list(personal.reasons));
  return section;
}

function renderFacts(score) {
  const section = card("facts-card");
  section.append(sectionTitle("Why this grade"));
  section.append(paragraph("Points for nutrients and ingredients in the label.", "facts-subtitle"));
  const table = element("div", { className: "facts-table", attrs: { role: "table", "aria-label": "Score breakdown" } });
  const entries = Object.entries(score.breakdown || {});
  const max = Math.max(1, ...entries.map(([, points]) => Math.abs(points)));
  for (const [key, points] of entries) {
    const row = element("div", { className: "fact-row", attrs: { role: "row" } });
    row.append(element("span", { className: "fact-name", text: prettyName(key), attrs: { role: "cell" } }));
    row.append(element("span", { className: "fact-points", text: `${points} pts`, attrs: { role: "cell" } }));
    const bar = element("span", { className: "fact-bar", attrs: { "aria-hidden": "true" } });
    bar.style.width = `${Math.max(0, Math.abs(points)) / max * 100}%`;
    const negative = ["energy_kj", "sugars_g", "saturated_fat_g", "sodium_mg"].includes(key);
    bar.style.backgroundColor = negative
      ? gradeColor(score.grade === "E" ? "E" : "D")
      : "var(--brand)";
    row.append(bar);
    table.append(row);
  }
  section.append(table);
  const details = element("details", { className: "how-details" });
  details.append(element("summary", { text: "How is this calculated?" }), list(score.notes || [], "notes-list"));
  section.append(details);
  return section;
}

function renderFlags(flags) {
  const section = card();
  section.append(sectionTitle("What we noticed"));
  if (!flags?.length) {
    section.append(paragraph("No specific flags were identified from the available label information.", "muted"));
    return section;
  }
  const groups = [
    ["allergen", "Allergens"], ["additive", "Additives"], ["nutrient", "Nutrients"],
  ];
  const allGroups = element("div", { className: "flag-groups" });
  const severityOrder = { warning: 0, caution: 1, info: 2 };
  for (const [category, title] of groups) {
    const groupFlags = flags.filter((flag) => flag.category === category).sort((a, b) => severityOrder[a.severity] - severityOrder[b.severity]);
    if (!groupFlags.length) continue;
    const group = element("section");
    group.append(element("h3", { text: title }));
    const items = element("div", { className: "flag-list" });
    for (const flag of groupFlags) {
      const item = element("article", { className: `flag-card severity-${flag.severity}` });
      item.append(svgIcon(({ warning: "warning", caution: "caution", info: "info" })[flag.severity] || "info", "flag-icon"));
      const copy = element("div");
      copy.append(element("strong", { text: flag.name }), paragraph(flag.reason));
      item.append(copy);
      items.append(item);
    }
    group.append(items);
    allGroups.append(group);
  }
  section.append(allGroups);
  return section;
}

function renderAlternatives(alternatives, grade) {
  const section = card();
  section.append(sectionTitle("Better choices"));
  if (!alternatives?.length) {
    section.append(paragraph(["A", "B"].includes(grade) ? "This product already has a high grade, so no swaps were suggested." : "No alternatives are available for this product yet.", "muted"));
    return section;
  }
  const items = element("div", { className: "alternatives-list" });
  for (const alternative of alternatives) {
    const item = element("article", { className: "alternative-card" });
    const top = element("div", { className: "alternative-top" });
    const title = element("h3", { text: [alternative.brand, alternative.name].filter(Boolean).join(" — ") || alternative.name });
    top.append(title);
    if (alternative.grade) {
      const badge = element("span", { className: "grade-badge", text: alternative.grade });
      badge.style.backgroundColor = gradeColor(alternative.grade);
      top.append(badge);
    }
    item.append(top);
    if (alternative.score_0_100 !== null && alternative.score_0_100 !== undefined) item.append(paragraph(`${alternative.score_0_100}/100`, "muted"));
    item.append(paragraph(alternative.reason));
    if (alternative.source === "Open Food Facts") item.append(paragraph("Open Food Facts", "source-line"));
    items.append(item);
  }
  section.append(items);
  return section;
}

function renderDetails(extracted, rawText) {
  const details = element("details", { className: "details-accordion" });
  details.append(element("summary", { text: "Details" }));
  const body = element("div");
  const basis = {
    per_100g: "per 100 g",
    per_100ml: "per 100 ml",
    per_serving: "per serving",
    unknown: "basis unknown",
  }[extracted?.nutrition?.basis] || "basis unknown";
  body.append(element("h3", { text: `Nutrition (${basis})` }));
  const nutrition = extracted?.nutrition || {};
  const table = element("table", { className: "nutrition-table" });
  const tbody = element("tbody");
  for (const [key, value] of Object.entries(nutrition)) {
    if (["basis", "serving_size_g"].includes(key) || value === null || value === undefined) continue;
    const row = element("tr");
    row.append(element("td", { text: prettyName(key) }), element("td", { text: formatNutrient(value, key) }));
    tbody.append(row);
  }
  if (nutrition.serving_size_g !== null && nutrition.serving_size_g !== undefined) {
    const row = element("tr");
    row.append(element("td", { text: "Serving size" }), element("td", { text: `${nutrition.serving_size_g} g` }));
    tbody.append(row);
  }
  table.append(tbody);
  body.append(table);
  body.append(element("h3", { text: "Ingredients" }));
  body.append(paragraph(extracted?.ingredients?.join(", ") || "No ingredients were identified.", "ingredients"));
  if (extracted?.allergen_statement?.length) {
    body.append(element("h3", { text: "Allergen statement" }), paragraph(extracted.allergen_statement.join(", ")));
  }
  body.append(element("h3", { text: "Extraction notes" }));
  body.append(list(extracted?.extraction_notes || [], "notes-list"));
  if (rawText) {
    body.append(element("h3", { text: "Raw OCR text" }));
    body.append(element("pre", { className: "raw-text", text: rawText }));
  }
  details.append(body);
  return details;
}

export function renderAnalysis(container, data, onRetry, notify) {
  container.replaceChildren();
  const alert = renderAlertBanner(data.personal);
  if (alert) container.append(alert);
  container.append(renderHero(data, onRetry));
  container.append(renderPersonal(data.personal));
  if (data.explanation) {
    const explanation = card("explanation");
    explanation.append(sectionTitle("The short version"), paragraph(data.explanation));
    container.append(explanation);
  }
  if (data.score) container.append(renderFacts(data.score));
  container.append(renderFlags(data.flags));
  container.append(renderAlternatives(data.alternatives, data.score?.grade));
  container.append(renderDetails(data.extracted, data.raw_ocr_text));
  const footer = card();
  footer.append(paragraph(data.disclaimer || "General guidance only, not medical advice.", "muted"));
  const actions = element("div", { className: "result-actions" });
  const share = element("button", { className: "button button-secondary", attrs: { type: "button" } });
  share.append(svgIcon("share"), element("span", { text: "Share result" }));
  share.addEventListener("click", async () => {
    const product = data.extracted?.product_name || "This product";
    const grade = data.score?.grade || "not rated";
    const score = data.score?.score_0_100;
    const personal = data.personal?.headline ? ` ${data.personal.headline}` : "";
    const text = `${product}: grade ${grade}${Number.isFinite(score) ? `, score ${score}/100.` : "."}${personal} General guidance only, not medical advice.`;
    try {
      if (navigator.share) {
        await navigator.share({ title: "FoodLabel AI result", text });
        return;
      }
      await navigator.clipboard.writeText(text);
      notify("Summary copied to clipboard.");
    } catch (error) {
      if (error?.name !== "AbortError") notify("Could not share or copy the summary on this device.");
    }
  });
  const print = element("button", { className: "button button-secondary", attrs: { type: "button" } });
  print.append(svgIcon("print"), element("span", { text: "Save as PDF" }));
  print.addEventListener("click", () => window.print());
  actions.append(share, print);
  footer.append(actions);
  const scan = element("button", { className: "button button-primary", text: "Scan another", attrs: { type: "button" } });
  scan.addEventListener("click", onRetry);
  footer.append(scan);
  container.append(footer);
  for (const [index, section] of [...container.children].entries()) {
    section.style.setProperty("--stagger-index", String(index));
  }
}
