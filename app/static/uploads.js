// Uploads that get past a proxy's request size limit (Cloudflare's free plan stops at 100 MB), with progress and a
// Cancel button. Both forms still work without this script, as plain form posts.
//
// Songs (form[data-upload]): one file per request. The server keeps a tally in the session and /library/upload/finish
// reports it. Cancel stops cleanly: a file still being sent is dropped (the server never sees it whole, so it isn't
// added); a file already sent is let finish; nothing after it is sent. The report then says what was kept.
//
// Game imports (form[data-chunked-import]): the file goes in pieces to /games/import/chunk, then /games/import/finish
// turns it into a game. A piece whose reply was lost is simply sent again: the server notices it already has it.
// Cancel deletes what arrived.

const BAR_LINES = [
  "Tuning the jukebox…",
  "Wiping down the bar…",
  "Polishing the mirror ball…",
  "Asking the drummer to count us in…",
  "Restocking the pretzels…",
  "Checking the songs are in tune…",
  "Pulling the pints, one track at a time…",
  "Sweeping up the dance floor…",
  "Last call for uploads…",
  "Sound check, one, two…",
];
const RETRIES = 3; // per request, for dropped connections and server hiccups
const MB = 1024 * 1024;

const megabytes = (n) => (n / MB).toFixed(1);
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function randomId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// POST a FormData. Resolves { status, json, sent } (status 0: the connection failed or was cancelled; sent: whether
// every byte had gone before that). `job.abort()` cancels it.
function post(url, data, { onProgress, onSent } = {}) {
  const request = new XMLHttpRequest();
  let sent = false;
  const promise = new Promise((resolve) => {
    request.open("POST", url);
    request.setRequestHeader("X-Requested-With", "xhr");
    request.responseType = "json";
    request.upload.addEventListener("progress", (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded, e.total); });
    request.upload.addEventListener("load", () => { sent = true; if (onSent) onSent(); });
    request.addEventListener("load", () => resolve({ status: request.status, json: request.response, sent: true }));
    const failed = () => resolve({ status: 0, json: null, sent });
    request.addEventListener("error", failed);
    request.addEventListener("abort", failed);
    request.send(data);
  });
  return { promise, abort: () => request.abort(), isSent: () => sent };
}

// The progress box under a form: a bar, a line of text with a rotating joke, and the Cancel button.
function progressBox(form) {
  const box = form.querySelector(".upload-progress");
  const bar = box.querySelector("progress");
  const text = box.querySelector("[data-upload-text]");
  const cancel = box.querySelector("[data-upload-cancel]");
  const submit = form.querySelector("button[type=submit]");
  let line = 0, status = "", timer = null;
  const show = () => { text.textContent = status ? `${status} ${timer ? BAR_LINES[line] : ""}`.trim() : BAR_LINES[line]; };
  const leaving = (event) => { event.preventDefault(); event.returnValue = ""; };
  return {
    cancel,
    start() {
      box.hidden = false;
      bar.value = 0;
      submit.disabled = true;
      cancel.hidden = false;
      cancel.disabled = false;
      line = Math.floor(Math.random() * BAR_LINES.length);
      status = "";
      timer = setInterval(() => { line = (line + 1) % BAR_LINES.length; show(); }, 2500);
      window.addEventListener("beforeunload", leaving); // leaving the page would cut the upload off
      show();
    },
    percent(value) { bar.value = Math.max(0, Math.min(100, Math.round(value))); },
    busy() { bar.removeAttribute("value"); }, // an indeterminate bar: the server is working
    say(message) { status = message; show(); },
    stop(message) {
      clearInterval(timer);
      timer = null;
      window.removeEventListener("beforeunload", leaving);
      submit.disabled = false;
      cancel.hidden = true;
      if (message !== undefined) { status = message; text.textContent = message; }
    },
  };
}

function setupSongUpload(form) {
  const input = form.querySelector("input[type=file]");
  const ui = progressBox(form);
  const maxBytes = Number(form.dataset.maxBytes) || Infinity;
  let run = null; // the upload in progress: { cancelled, job }

  ui.cancel.addEventListener("click", () => {
    if (!run || run.cancelled) return;
    run.cancelled = true;
    ui.cancel.disabled = true;
    if (run.job && !run.job.isSent()) run.job.abort(); // not all there yet, so the server won't add it
    else ui.say("Cancelling: letting the song already sent finish…");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (run) return;
    const files = [...input.files];
    const toSend = files.filter((f) => f.size <= maxBytes);
    const tooLarge = files.filter((f) => f.size > maxBytes).map((f) => f.name);
    const totalBytes = toSend.reduce((sum, f) => sum + f.size, 0) || 1;
    const uploadId = randomId();
    const fields = new FormData(form);
    fields.delete("files");
    run = { cancelled: false, job: null };
    const failed = [], unsure = [];
    let doneBytes = 0, finished = 0;
    ui.start();

    for (const [index, file] of toSend.entries()) {
      if (run.cancelled) break;
      const label = `Song ${index + 1} of ${toSend.length}`;
      let outcome = "failed";
      for (let attempt = 1; attempt <= RETRIES && !run.cancelled; attempt++) {
        const data = new FormData();
        for (const [key, value] of fields) data.append(key, value);
        data.append("upload_id", uploadId);
        data.append("files", file, file.name);
        run.job = post(form.action, data, {
          onProgress: (loaded, total) => {
            const share = total ? (loaded / total) * file.size : 0;
            ui.percent(((doneBytes + share) / totalBytes) * 100);
            ui.say(`${label}: ${Math.round(((doneBytes + share) / totalBytes) * 100)}% (${megabytes(doneBytes + share)} of ${megabytes(totalBytes)} MB).`);
          },
          onSent: () => ui.say(`${label}: sent. Filing it away.`),
        });
        const reply = await run.job.promise;
        if (reply.status >= 200 && reply.status < 300) { outcome = "ok"; break; }
        if (reply.status === 0 && reply.sent) { outcome = "unsure"; break; } // it may have been added: don't send it twice
        if (reply.status === 0 && run.cancelled) { outcome = "cancelled"; break; }
        if (reply.status >= 400 && reply.status < 500) break; // refused (too large for a proxy, signed out...): no retry
        if (attempt < RETRIES) { ui.say(`${label}: connection trouble, trying again…`); await pause(2000 * attempt); }
      }
      run.job = null;
      if (outcome === "failed" && run.cancelled) outcome = "cancelled"; // cancelled while waiting to try again
      if (outcome === "cancelled") break;
      if (outcome === "failed") failed.push(file.name);
      if (outcome === "unsure") unsure.push(file.name);
      doneBytes += file.size;
      finished = index + 1;
      ui.percent((doneBytes / totalBytes) * 100);
    }

    const cancelled = run.cancelled && finished < toSend.length;
    ui.stop(cancelled ? "Cancelled. Checking what was kept…" : "Uploaded. Tidying up…");
    ui.busy();
    const report = new FormData();
    report.append("csrf_token", fields.get("csrf_token"));
    report.append("upload_id", uploadId);
    report.append("plan_id", fields.get("plan_id") || "");
    report.append("not_sent", String(toSend.length - finished));
    if (cancelled) report.append("cancelled", "1");
    for (const name of tooLarge) report.append("too_large", name);
    for (const name of failed) report.append("failed", name);
    for (const name of unsure) report.append("unsure", name);
    const reply = await post(`${form.action}/finish`, report).promise;
    const target = reply.json && reply.json.redirect;
    if (target) window.location.href = target;
    else window.location.reload(); // the songs that went up are in the library either way
  });
}

function setupChunkedImport(form) {
  const input = form.querySelector("input[type=file]");
  const ui = progressBox(form);
  const maxBytes = Number(form.dataset.maxBytes) || Infinity;
  const base = form.action; // .../games/import
  let run = null;

  ui.cancel.addEventListener("click", () => {
    if (!run || run.cancelled) return;
    run.cancelled = true;
    ui.cancel.disabled = true;
    if (run.job) run.job.abort();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (run) return;
    const file = input.files[0];
    if (!file) return;
    const box = form.querySelector(".upload-progress");
    if (file.size > maxBytes) {
      box.hidden = false;
      box.querySelector("[data-upload-text]").textContent = `That file is larger than the ${Math.floor(maxBytes / MB)} MB limit.`;
      return;
    }
    const chunkBytes = Number(form.dataset.chunkBytes) || 16 * MB;
    const csrf = new FormData(form).get("csrf_token");
    const uploadId = randomId();
    run = { cancelled: false, job: null };
    ui.start();
    let offset = 0, error = "";

    while (offset < file.size && !run.cancelled && !error) {
      const piece = file.slice(offset, offset + chunkBytes);
      let moved = false;
      for (let attempt = 1; attempt <= RETRIES && !run.cancelled; attempt++) {
        const data = new FormData();
        data.append("csrf_token", csrf);
        data.append("upload_id", uploadId);
        data.append("offset", String(offset));
        data.append("total", String(file.size));
        data.append("chunk", piece, "piece");
        const start = offset;
        run.job = post(`${base}/chunk`, data, {
          onProgress: (loaded, total) => {
            const done = start + (total ? (loaded / total) * piece.size : 0);
            ui.percent((done / file.size) * 100);
            ui.say(`${Math.round((done / file.size) * 100)}% (${megabytes(done)} of ${megabytes(file.size)} MB).`);
          },
        });
        const reply = await run.job.promise;
        run.job = null;
        const size = reply.json && typeof reply.json.size === "number" ? reply.json.size : null;
        if ((reply.status === 200 || reply.status === 409) && size !== null) { offset = size; moved = true; break; }
        if (reply.status >= 400 && reply.status < 500) {
          error = (reply.json && reply.json.error) || (reply.status === 413
            ? "A piece of the file was refused as too large by the server or a proxy in front of it."
            : "The server refused the file. Reload the page and try again.");
          break;
        }
        if (attempt < RETRIES && !run.cancelled) { ui.say("Connection trouble, trying again…"); await pause(2000 * attempt); }
      }
      if (!moved && !run.cancelled && !error) error = "The upload was interrupted. Check your connection and try again.";
    }

    if (run.cancelled || error) {
      const data = new FormData();
      data.append("csrf_token", csrf);
      data.append("upload_id", uploadId);
      await post(`${base}/discard`, data).promise; // if this fails, the server sweeps the piece away later
      ui.stop(error || "Import cancelled. Nothing was imported.");
      ui.percent(0);
      run = null;
      return;
    }

    ui.cancel.hidden = true; // too late to cancel: the game is being set up
    ui.busy();
    ui.say("Uploaded. Setting up the game…");
    const data = new FormData();
    data.append("csrf_token", csrf);
    data.append("upload_id", uploadId);
    data.append("total", String(file.size));
    const reply = await post(`${base}/finish`, data).promise;
    const target = reply.json && reply.json.redirect;
    if (target) { ui.stop(); window.location.href = target; return; }
    ui.stop("The game couldn't be set up. Reload the page to see whether it was imported, then try again if not.");
    ui.percent(0);
    run = null;
  });
}

export function setupUploads() {
  if (!window.XMLHttpRequest || !window.FormData || !window.crypto) return; // the plain forms still work
  const songs = document.querySelector("form[data-upload]");
  if (songs) setupSongUpload(songs);
  const games = document.querySelector("form[data-chunked-import]");
  if (games) setupChunkedImport(games);
}
