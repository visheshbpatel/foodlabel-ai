import { analyzeFiles, analyzeText, getOptions } from "./api.js";
import { renderAnalysis } from "./render.js";
import { clearHistory, loadHistory, loadProfile, resetProfile, saveAnalysis, saveProfile, state } from "./state.js";
import { compressImage, element, svgIcon, validateFiles } from "./utils.js";

const $ = (id) => document.getElementById(id);
const landing = $("landing");
const progress = $("progress");
const results = $("results");
const errorView = $("error-view");
const imageList = $("image-list");
const uploadMessage = $("upload-message");
const analyzeButton = $("analyze-button");
const progressMessages = ["Reading the label", "Understanding ingredients", "Scoring", "Finding alternatives"];
let progressTimer;
let toastTimer;
let lastMode = "files";
const historySection = $("history");
const historyList = $("history-list");

function showToast(message) {
  const toast = $("toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 3200);
}

function scrollToTop() {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: 0, behavior: reducedMotion ? "auto" : "smooth" });
}

function renderHistory() {
  historyList.replaceChildren();
  historySection.hidden = state.history.length === 0;
  $("history-empty").hidden = state.history.length > 0;
  $("first-run-tip").hidden = state.history.length > 0;
  for (const entry of state.history) {
    const item = element("button", {
      className: "history-card",
      attrs: {
        type: "button",
        "aria-label": `View ${entry.product_name || "Your product"}, grade ${entry.grade || "N/A"}, score ${entry.score ?? "not available"}`,
      },
    });
    const summary = element("span", { className: "history-summary" });
    summary.append(element("strong", { className: "history-name", text: entry.product_name || "Your product" }));
    summary.append(element("span", { className: "history-meta", text: `${entry.grade || "N/A"} · ${entry.score ?? "—"}/100` }));
    const parsedDate = new Date(entry.date);
    summary.append(element("time", {
      className: "history-date",
      text: Number.isNaN(parsedDate.getTime()) ? "Date unavailable" : parsedDate.toLocaleDateString(),
      attrs: Number.isNaN(parsedDate.getTime()) ? {} : { datetime: parsedDate.toISOString() },
    }));
    item.append(summary);
    item.addEventListener("click", () => {
      landing.hidden = true;
      progress.hidden = true;
      errorView.hidden = true;
      results.hidden = false;
      renderAnalysis(results, entry.result, resetToLanding, showToast);
      scrollToTop();
    });
    historyList.append(item);
  }
}

function revokePreviews() {
  for (const url of state.objectUrls) URL.revokeObjectURL(url);
  state.objectUrls = [];
}

function renderPreviews() {
  revokePreviews();
  imageList.replaceChildren();
  for (const [index, file] of state.files.entries()) {
    const url = URL.createObjectURL(file);
    state.objectUrls.push(url);
    const figure = element("div", { className: "image-thumb" });
    const image = element("img", { attrs: { src: url, alt: `Selected label photo ${index + 1}` } });
    const remove = element("button", { attrs: { type: "button", "aria-label": `Remove photo ${index + 1}` } });
    remove.append(svgIcon("close"));
    remove.addEventListener("click", () => {
      state.files.splice(index, 1);
      renderPreviews();
    });
    figure.append(image, remove);
    imageList.append(figure);
  }
  analyzeButton.disabled = state.files.length === 0;
  uploadMessage.textContent = "";
}

function selectFiles(selected, replace = false) {
  const candidate = replace ? Array.from(selected) : [...state.files, ...selected];
  const error = validateFiles(candidate);
  if (error) {
    uploadMessage.textContent = error;
    return;
  }
  state.files = candidate;
  renderPreviews();
}

function startProgressMessages() {
  let step = 0;
  $("progress-message").textContent = progressMessages[step];
  clearInterval(progressTimer);
  progressTimer = setInterval(() => {
    step = Math.min(step + 1, progressMessages.length - 1);
    $("progress-message").textContent = progressMessages[step];
  }, 4500);
}

function setLoading(preparingImages = false) {
  landing.hidden = true;
  results.hidden = true;
  errorView.hidden = true;
  progress.hidden = false;
  clearInterval(progressTimer);
  if (preparingImages) $("progress-message").textContent = "Preparing image…";
  else startProgressMessages();
}

function errorCopy(error) {
  if (error.name === "TimeoutError") return ["Taking longer than expected", "The server may be waking up (free hosting). Please try again."];
  if (error.name === "AbortError") return ["Analysis cancelled", "The request was cancelled. You can try again when you're ready."];
  if (!error.status) return ["Connection problem", "We couldn't reach the service. Check your connection and try again."];
  if (error.status === 413) return ["Photo is too large", "Choose a photo under 8 MB, or take a smaller image."];
  if (error.status === 422) return ["We couldn't read that label", "Retake the photo in good light. Keep the nutrition table and ingredients in focus, fill the frame, and avoid glare."];
  if (error.status === 429) return ["Please slow down", "Too many requests were made in a short time. Wait a little and try again."];
  if (error.status >= 500) return ["Something went wrong", "The analysis service had a problem. Please try again in a moment."];
  return ["We couldn't analyze that label", "Check the label text or choose a clearer image, then try again."];
}

function showError(error) {
  clearInterval(progressTimer);
  progress.hidden = true;
  results.hidden = true;
  landing.hidden = true;
  errorView.hidden = false;
  const [title, message] = errorCopy(error);
  $("error-title").textContent = title;
  $("error-message").textContent = message;
}

function retryLast() {
  errorView.hidden = true;
  if (lastMode === "text") submitText();
  else submitFiles();
}

async function runAnalysis(operation, mode) {
  lastMode = mode;
  state.activeController = new AbortController();
  setLoading(mode === "files");
  try {
    const data = await operation(state.activeController.signal);
    clearInterval(progressTimer);
    state.activeController = null;
    progress.hidden = true;
    landing.hidden = true;
    results.hidden = false;
    renderAnalysis(results, data, resetToLanding, showToast);
    const saved = saveAnalysis(data);
    renderHistory();
    if (!saved) showToast("Analysis shown, but browser storage could not save it to history.");
    scrollToTop();
  } catch (error) {
    state.activeController = null;
    showError(error);
  }
}

function submitFiles() {
  if (!state.files.length) return;
  runAnalysis(async (signal) => {
    const files = await Promise.all(state.files.map((file) => compressImage(file)));
    startProgressMessages();
    return analyzeFiles(files, state.profile, signal);
  }, "files");
}

function submitText() {
  const text = $("label-text").value.trim();
  if (!text) {
    $("label-text").focus();
    return;
  }
  runAnalysis((signal) => analyzeText(text, state.profile, signal), "text");
}

function resetToLanding() {
  state.files = [];
  $("label-text").value = "";
  revokePreviews();
  renderPreviews();
  errorView.hidden = true;
  results.hidden = true;
  progress.hidden = true;
  landing.hidden = false;
  scrollToTop();
}

function renderPreferenceOptions(options) {
  const target = $("preference-options");
  target.replaceChildren();
  const group = (title, key, selected, onChange, type = "checkbox") => {
    const fieldset = element("fieldset", { className: "preference-group" });
    fieldset.append(element("legend", { text: title }));
    const chips = element("div", { className: "chip-list" });
    for (const choice of options[key]) {
      const label = element("label", { className: "chip" });
      const input = element("input", { attrs: { type, name: key, value: choice } });
      input.checked = type === "radio" ? choice === selected : selected.includes(choice);
      input.addEventListener("change", () => onChange(choice, input.checked));
      label.append(input, element("span", { text: choice.replaceAll("_", " ") }));
      chips.append(label);
    }
    fieldset.append(chips);
    return fieldset;
  };
  target.append(group("Allergens to avoid", "allergens", state.profile.allergens_to_avoid, (choice, checked) => {
    state.profile.allergens_to_avoid = checked ? [...state.profile.allergens_to_avoid, choice] : state.profile.allergens_to_avoid.filter((value) => value !== choice);
    saveProfile();
  }));
  target.append(group("Diet", "diets", state.profile.diet, (choice) => {
    state.profile.diet = choice;
    saveProfile();
    renderPreferenceOptions(options);
  }, "radio"));
  target.append(group("Goals", "goals", state.profile.goals, (choice, checked) => {
    state.profile.goals = checked ? [...state.profile.goals, choice] : state.profile.goals.filter((value) => value !== choice);
    saveProfile();
  }));
}

function togglePreferences(show) {
  $("preferences").hidden = !show;
  $("preferences-open").setAttribute("aria-expanded", String(show));
  if (show) {
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    $("preferences").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "nearest" });
  }
}

function attachEvents() {
  $("camera-input").addEventListener("change", (event) => selectFiles(event.target.files, true));
  $("photos-input").addEventListener("change", (event) => selectFiles(event.target.files));
  $("camera-input").addEventListener("click", (event) => { event.currentTarget.value = ""; });
  $("photos-input").addEventListener("click", (event) => { event.currentTarget.value = ""; });
  analyzeButton.addEventListener("click", submitFiles);
  $("text-analyze-button").addEventListener("click", submitText);
  $("cancel-button").addEventListener("click", () => state.activeController?.abort());
  $("retry-button").addEventListener("click", retryLast);
  $("preferences-open").addEventListener("click", () => togglePreferences($("preferences").hidden));
  $("preferences-close").addEventListener("click", () => togglePreferences(false));
  $("preferences-reset").addEventListener("click", () => {
    resetProfile();
    renderPreferenceOptions(state.options);
  });
  $("history-clear").addEventListener("click", () => {
    if (!clearHistory()) showToast("History was cleared for this visit, but browser storage could not be updated.");
    renderHistory();
  });
}

async function initialize() {
  loadProfile();
  loadHistory();
  renderHistory();
  attachEvents();
  try {
    const options = await getOptions();
    if (!options || !Array.isArray(options.allergens) || !Array.isArray(options.diets) || !Array.isArray(options.goals)) throw new Error("Invalid preference options.");
    state.options = options;
    if (!options.diets.includes(state.profile.diet)) state.profile.diet = options.diets[0] || "none";
    state.profile.allergens_to_avoid = state.profile.allergens_to_avoid.filter((item) => options.allergens.includes(item));
    state.profile.goals = state.profile.goals.filter((item) => options.goals.includes(item));
    renderPreferenceOptions(options);
  } catch {
    $("preference-options").replaceChildren(element("p", { className: "muted", text: "Preferences could not be loaded. You can still analyze a label." }));
  }
}

initialize();
