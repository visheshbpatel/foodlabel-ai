const REQUEST_TIMEOUT_MS = 90000;
const RETRY_DELAY_MS = 3000;

async function requestOnce(path, options, onDebug) {
  const startedAt = onDebug ? performance.now() : 0;
  const controller = new AbortController();
  let timedOut = false;
  let responseStatus;
  let debugReported = false;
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
    onDebug?.({ stage: "upload-start" });
    const response = await fetch(path, { ...options, signal: controller.signal });
    responseStatus = response.status;
    if (!response.ok) {
      const error = new Error("Analysis request failed.");
      error.status = response.status;
      if (onDebug) {
        onDebug({
          stage: "upload-error",
          durationMs: performance.now() - startedAt,
          status: response.status,
          error: error.message,
        });
        debugReported = true;
      }
      throw error;
    }
    const data = await response.json();
    if (onDebug) {
      onDebug({
        stage: "upload-complete",
        durationMs: performance.now() - startedAt,
        status: response.status,
      });
    }
    return data;
  } catch (error) {
    let reportedError = error;
    if (timedOut) {
      reportedError = new Error("The analysis request timed out.");
      reportedError.name = "TimeoutError";
    }
    if (onDebug && !debugReported) {
      onDebug?.({
        stage: "upload-error",
        durationMs: performance.now() - startedAt,
        status: responseStatus,
        error: reportedError instanceof Error ? reportedError.message : String(reportedError),
      });
    }
    throw reportedError;
  } finally {
    clearTimeout(timeout);
    if (externalSignal) externalSignal.removeEventListener("abort", forwardAbort);
  }
}

function waitForRetry(signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      const error = new Error("The request was cancelled.");
      error.name = "AbortError";
      reject(error);
      return;
    }
    const cleanup = () => signal?.removeEventListener("abort", onAbort);
    const timer = setTimeout(() => {
      cleanup();
      resolve();
    }, RETRY_DELAY_MS);
    const onAbort = () => {
      clearTimeout(timer);
      cleanup();
      const error = new Error("The request was cancelled.");
      error.name = "AbortError";
      reject(error);
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

async function request(path, options = {}, onDebug) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await requestOnce(path, options, onDebug);
    } catch (error) {
      const retryableStatus = [502, 503, 504].includes(error.status);
      const retryableNetworkError = !error.status && error instanceof TypeError;
      if (attempt > 0 || (!retryableStatus && !retryableNetworkError)) throw error;
      await waitForRetry(options.signal);
    }
  }
}

export function getOptions() {
  return request("/meta/options", { headers: { Accept: "application/json" } });
}

export function analyzeFiles(files, profile, signal, onDebug) {
  const form = new FormData();
  const multiple = files.length > 1;
  for (const file of files) form.append(multiple ? "files" : "file", file);
  form.append("profile", JSON.stringify(profile));
  return request(multiple ? "/analyze/images" : "/analyze/image", { method: "POST", body: form, signal }, onDebug);
}

export function analyzeText(text, profile, signal) {
  return request("/analyze/text", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ text, profile }),
    signal,
  });
}
