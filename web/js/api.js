const REQUEST_TIMEOUT_MS = 45000;

async function request(path, options = {}) {
  const controller = new AbortController();
  let timedOut = false;
  const timeout = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, REQUEST_TIMEOUT_MS);
  const externalSignal = options.signal;
  const forwardAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort();
    else externalSignal.addEventListener("abort", forwardAbort, { once: true });
  }
  try {
    const response = await fetch(path, { ...options, signal: controller.signal });
    if (!response.ok) {
      const error = new Error("Analysis request failed.");
      error.status = response.status;
      throw error;
    }
    return await response.json();
  } catch (error) {
    if (timedOut) {
      const timeoutError = new Error("The analysis request timed out.");
      timeoutError.name = "TimeoutError";
      throw timeoutError;
    }
    throw error;
  } finally {
    clearTimeout(timeout);
    if (externalSignal) externalSignal.removeEventListener("abort", forwardAbort);
  }
}

export function getOptions() {
  return request("/meta/options", { headers: { Accept: "application/json" } });
}

export function analyzeFiles(files, profile, signal) {
  const form = new FormData();
  const multiple = files.length > 1;
  for (const file of files) form.append(multiple ? "files" : "file", file);
  form.append("profile", JSON.stringify(profile));
  return request(multiple ? "/analyze/images" : "/analyze/image", { method: "POST", body: form, signal });
}

export function analyzeText(text, profile, signal) {
  return request("/analyze/text", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ text, profile }),
    signal,
  });
}
