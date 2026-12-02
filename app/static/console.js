// Host console: drives the game and plays each song's clip window in this browser.
import { connectLive, statusText } from "./live.js";
import { clampNumber, clipProgress, fadeVolume, formatClock } from "./playback.js";
import { renderCardCheck, renderWinningCards } from "./card_view.js";

const root = document.querySelector("#console");

if (root) {
  const gameId = root.dataset.game;
  const csrf = root.dataset.csrf;
  const $ = (selector) => root.querySelector(selector);
  const audio = $("#host-audio");
  const preload = $("#preload-audio");
  const errorBox = $("#console-error");
  const pauseButton = $("#btn-pause");
  const ruleRound = $("#rule-round");
  const rulesForm = $("#rules-form");
  const autoBox = $("#auto-next");
  const autoSeconds = $("#auto-seconds");
  const fadeSeconds = $("#fade-seconds");
  const autoStatus = $("#auto-status");
  const effectAudio = $("#effect-audio");
  const effectsBox = $("#effects");
  const bgAudio = $("#bg-audio");
  const bgStatus = $("#bg-status");
  const startPlays = $("#start-plays");
  const bgVolume = $("#bg-volume");
  const bgAfter = $("#bg-after");
  const evenBox = $("#even-volume");

  let state = JSON.parse(document.querySelector("#initial-state").textContent);
  let playing = null; // the song whose start/end window is playing
  let preloaded = "";
  let formRound = null; // round number the rules form shows
  let formSignature = ""; // what the server last said that round contains
  let countdownTimer = null; // running while we wait to play the next song automatically
  let autoHold = false; // a team has called a valid bingo: don't auto-play until the host moves on
  let windowStop = false; // we paused the audio ourselves at the end of the clip window
  let activeEffect = null; // the sound effect that is playing, if any
  let bgQueue = []; // background music: the library in a shuffled order
  let bgIndex = -1;
  let bgActive = false; // the host has started it (it may be paused)
  let bgErrors = 0; // tracks in a row that failed to play
  let effectsSignature = ""; // so the effect buttons are only rebuilt when the list changes
  let knownClaims = new Set(state.claims.map((c) => c.id));
  let checkedCard = null; // the printed card on screen: { number, at (the game moment it was checked at) }

  // Playback settings are remembered in this browser (they belong to the host's setup, not the game).
  const SETTINGS_KEY = "musicbingo.console";
  try {
    const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
    autoBox.checked = Boolean(saved.auto);
    autoSeconds.value = clampNumber(saved.autoSeconds, 0, 120, 10);
    fadeSeconds.value = clampNumber(saved.fade, 0, 10, 0);
    bgVolume.value = clampNumber(saved.bgVolume, 0, 100, 40);
    bgAfter.checked = Boolean(saved.bgAfter);
    startPlays.checked = saved.startPlays !== false; // on unless the host turned it off
    evenBox.checked = saved.even !== false;
  } catch { /* storage unavailable: keep the defaults in the page */ }
  const saveSettings = () => {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify({
        auto: autoBox.checked, autoSeconds: autoSeconds.value, fade: fadeSeconds.value,
        bgVolume: bgVolume.value, bgAfter: bgAfter.checked, startPlays: startPlays.checked, even: evenBox.checked,
      }));
    } catch { /* ignore */ }
  };

  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const showError = (message) => { errorBox.textContent = message; errorBox.hidden = false; };
  const clearError = () => { errorBox.hidden = true; };
  const factLine = (text) => el("div", `Fun fact: ${text}`, "song-fact");
  const songLine = (s) => `${s.title}${s.artist ? " \u2014 " + s.artist : ""}`;

  async function post(action, fields = {}, options = {}) {
    const body = new FormData();
    body.set("csrf_token", csrf);
    Object.entries(fields).forEach(([key, value]) => {
      if (Array.isArray(value)) value.forEach((item) => body.append(key, item)); // e.g. several shape ids
      else body.set(key, value);
    });
    let response;
    try {
      response = await fetch(`/games/${gameId}/run/${action}`, { method: "POST", body });
    } catch {
      showError("Could not reach the server.");
      return null;
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (!options.quiet) showError(typeof data.detail === "string" ? data.detail : "That didn't work.");
      return null;
    }
    clearError();
    return data;
  }

  // ---- evening out volumes: each song's gain (from its measured loudness) is applied through Web Audio, with a
  // limiter after it so a raised clip can't distort. Browsers only allow this after a click or key press in the
  // page, so it starts then; until it does, songs play at their own volume.
  let leveller = null;
  function startLeveller() {
    if (leveller) return;
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    try {
      const context = new Context();
      const gain = context.createGain();
      const limiter = context.createDynamicsCompressor();
      limiter.threshold.value = -1;
      limiter.knee.value = 0;
      limiter.ratio.value = 20;
      limiter.attack.value = 0.003;
      limiter.release.value = 0.25;
      context.createMediaElementSource(audio).connect(gain).connect(limiter).connect(context.destination);
      leveller = { context, gain };
      document.removeEventListener("pointerdown", startLeveller, true);
      document.removeEventListener("keydown", startLeveller, true);
      applyLevel();
    } catch { /* no Web Audio: songs play at their own volume */ }
  }
  document.addEventListener("pointerdown", startLeveller, true);
  document.addEventListener("keydown", startLeveller, true);
  let levelGain = 1; // this clip's gain as a multiplier
  let fadeLevel = 1; // where the fade in/out has got to
  // The fade and the levelling go into the gain node together (a routed <audio> element's own volume isn't
  // honoured by every browser); without Web Audio the fade uses the element's volume as before.
  function setOutput() {
    if (!leveller) { audio.volume = fadeLevel; return; }
    audio.volume = 1;
    const param = leveller.gain.gain;
    const now = leveller.context.currentTime;
    param.cancelScheduledValues(now);
    param.setTargetAtTime(levelGain * fadeLevel, now, 0.02);
  }
  function applyLevel() {
    const db = evenBox.checked && playing ? playing.gain_db || 0 : 0;
    levelGain = 10 ** (db / 20);
    setOutput();
    let text = "";
    if (evenBox.checked) {
      if (!leveller) text = "Volume levelling starts after you click anywhere in this window.";
      else if (playing) text = Math.abs(db) < 0.05 ? "This clip plays at its own volume." : `This clip plays ${Math.abs(db).toFixed(1)} dB ${db > 0 ? "louder" : "quieter"}.`;
      if (state.unmeasured) text += ` ${state.unmeasured} song${state.unmeasured === 1 ? " hasn't" : "s haven't"} been measured yet (Volume levels on the game page).`;
    }
    $("#level-status").textContent = text.trim();
  }
  evenBox.addEventListener("change", () => { saveSettings(); applyLevel(); });
  audio.addEventListener("play", () => { if (leveller && leveller.context.state !== "running") leveller.context.resume(); });

  // ---- audio: play only the saved start..end window of each clip
  function playSong(song) {
    if (!song) return;
    playing = song;
    applyLevel();
    const begin = () => {
      audio.currentTime = (song.start_ms || 0) / 1000;
      audio.play().catch(() => showError("Your browser blocked autoplay. Press Replay to play the clip."));
    };
    if (audio.src.endsWith(song.audio_url) && audio.readyState >= 1) {
      begin();
    } else {
      audio.src = song.audio_url;
      audio.addEventListener("loadedmetadata", begin, { once: true });
      audio.load();
    }
  }

  // ---- clip progress: a bar and the time inside the clip window, here and (via the server) on the phone remote
  function showProgress() {
    const strip = $("#now-strip");
    const song = state.game.status === "active" ? state.current_song : null;
    strip.hidden = !song;
    if (!song) return;
    const here = playing && playing.id === song.id && audio.src.endsWith(song.audio_url);
    const { elapsed, length } = here ? clipProgress(audio.currentTime, song.start_ms, song.end_ms, audio.duration)
      : { elapsed: 0, length: NaN };
    const share = length > 0 ? Math.min(1, elapsed / length) : 0;
    $("#now-label").textContent = !here ? "Current song (not playing)" : audio.paused ? "Paused" : "Now playing";
    $("#now-song").textContent = songLine(song);
    $("#clip-fill").style.width = `${(share * 100).toFixed(1)}%`;
    $("#clip-time").textContent = `${formatClock(elapsed)} / ${formatClock(length)}`;
    const bar = $("#clip-bar");
    bar.setAttribute("aria-valuemax", String(Math.round(length) || 0));
    bar.setAttribute("aria-valuenow", String(Math.round(elapsed)));
    bar.setAttribute("aria-valuetext", `${formatClock(elapsed)} of ${formatClock(length)}`);
  }
  // Tell the server where the clip is whenever it starts, stops or jumps; phones fill in the time in between.
  let reportTimer = null;
  function reportPlayback() {
    clearTimeout(reportTimer);
    reportTimer = setTimeout(() => {
      if (!playing || state.game.status !== "active") return;
      const { elapsed, length } = clipProgress(audio.currentTime, playing.start_ms, playing.end_ms, audio.duration);
      const body = new FormData();
      body.set("csrf_token", csrf);
      body.set("song_id", playing.id);
      body.set("elapsed", elapsed.toFixed(2));
      body.set("length", Number.isFinite(length) ? length.toFixed(2) : "");
      body.set("paused", audio.paused ? "1" : "");
      // Only the phone's progress bar depends on this, so a failure is not worth an error message here.
      fetch(`/games/${gameId}/run/playback`, { method: "POST", body }).catch(() => {});
    }, 150); // play/pause/seek events arrive in bursts: send the settled position once
  }
  ["playing", "pause", "seeked", "durationchange"].forEach((name) => audio.addEventListener(name, () => { showProgress(); reportPlayback(); }));
  setInterval(() => { if (playing && !audio.paused) showProgress(); }, 250);

  // Every 50 ms: apply the fade curve, and stop at the end of the saved window.
  setInterval(() => {
    if (!playing || audio.paused) return;
    const start = (playing.start_ms || 0) / 1000;
    const end = playing.end_ms ? playing.end_ms / 1000 : audio.duration;
    const fade = fadeVolume(audio.currentTime, start, end, clampNumber(fadeSeconds.value, 0, 10, 0));
    if (fade !== fadeLevel) { fadeLevel = fade; setOutput(); }
    if (playing.end_ms && audio.currentTime >= end) {
      windowStop = true;
      audio.pause();
      onClipFinished();
    }
  }, 50);
  audio.addEventListener("play", () => { pauseButton.textContent = "Pause"; });
  audio.addEventListener("pause", () => {
    pauseButton.textContent = "Resume";
    if (windowStop) windowStop = false; // the clip ended by itself; keep the countdown going
    else cancelCountdown(); // the host paused: don't start the next song behind their back
  });
  audio.addEventListener("ended", onClipFinished);

  // ---- background music: the whole library, shuffled, for before and after the game
  const bgAllowed = () => state.game.status !== "active";
  const bgLevel = () => clampNumber(bgVolume.value, 0, 100, 40) / 100;
  async function startBackground() {
    if (!bgAllowed()) return;
    let data;
    try {
      const response = await fetch(`/games/${gameId}/run/background`);
      if (!response.ok) throw new Error();
      data = await response.json();
    } catch {
      bgStatus.textContent = "Couldn't load your library. Try again.";
      return;
    }
    if (!data.songs.length) {
      bgStatus.textContent = data.excluded
        ? "Every song in your library is in this game's playlist, so there is nothing else to play. Upload more songs."
        : "Your library is empty. Upload some songs first.";
      return;
    }
    bgQueue = data.songs;
    bgIndex = -1;
    bgErrors = 0;
    bgActive = true;
    playNextBackground();
  }
  function playNextBackground() {
    if (!bgActive || !bgQueue.length) return;
    bgIndex = (bgIndex + 1) % bgQueue.length; // when the shuffled list runs out, go round again
    const track = bgQueue[bgIndex];
    bgAudio.src = track.audio_url;
    bgAudio.volume = bgLevel();
    bgStatus.textContent = `Playing: ${songLine(track)}`;
    bgAudio.play().catch(() => { bgStatus.textContent = "Your browser blocked the sound. Press Play again."; });
    renderBackground();
  }
  function stopBackground(fade = false) {
    if (!bgActive) return;
    bgActive = false;
    bgStatus.textContent = "";
    if (!fade || bgAudio.paused) { bgAudio.pause(); renderBackground(); return; }
    const from = bgAudio.volume;
    let step = 0;
    const timer = setInterval(() => { // ease out over about a second so the game doesn't start with a jolt
      step += 1;
      bgAudio.volume = Math.max(0, from * (1 - step / 10));
      if (step >= 10) { clearInterval(timer); bgAudio.pause(); bgAudio.volume = bgLevel(); }
    }, 80);
    renderBackground();
  }
  function renderBackground() {
    if (bgActive && !bgAllowed()) { stopBackground(true); return; }
    $("#bg-play").disabled = !bgAllowed();
    ["#bg-pause", "#bg-skip", "#bg-stop"].forEach((id) => { $(id).disabled = !bgActive; });
    $("#bg-pause").textContent = bgActive && bgAudio.paused ? "Resume" : "Pause";
  }
  $("#bg-play").addEventListener("click", startBackground);
  $("#bg-skip").addEventListener("click", playNextBackground);
  $("#bg-stop").addEventListener("click", () => stopBackground(true));
  $("#bg-pause").addEventListener("click", () => { if (bgAudio.paused) bgAudio.play(); else bgAudio.pause(); });
  bgAudio.addEventListener("play", renderBackground);
  bgAudio.addEventListener("pause", renderBackground);
  bgAudio.addEventListener("playing", () => { bgErrors = 0; });
  bgAudio.addEventListener("ended", playNextBackground);
  bgAudio.addEventListener("error", () => { // a missing or unplayable file: move on, but give up if everything fails
    if (!bgActive) return;
    bgErrors += 1;
    if (bgErrors > Math.min(10, bgQueue.length)) { stopBackground(); bgStatus.textContent = "Couldn't play those tracks."; }
    else playNextBackground();
  });
  bgVolume.addEventListener("input", () => { bgAudio.volume = bgLevel(); saveSettings(); });
  bgAfter.addEventListener("change", saveSettings);
  startPlays.addEventListener("change", saveSettings);

  // ---- sound effects: the list comes from the server, so the buttons follow it
  function renderEffects() {
    const effects = state.effects || [];
    const signature = JSON.stringify(effects);
    if (signature !== effectsSignature) {
      effectsSignature = signature;
      effectsBox.replaceChildren(...effects.map((effect, index) => {
        const button = el("button", `${effect.label} (${index + 1})`, "secondary");
        button.type = "button";
        button.dataset.effect = effect.id;
        button.addEventListener("click", () => triggerEffect(effect));
        return button;
      }));
    }
    [...effectsBox.children].forEach((button) => {
      const on = Boolean(activeEffect) && button.dataset.effect === activeEffect.id;
      button.classList.toggle("playing", on);
      button.setAttribute("aria-pressed", String(on));
    });
  }
  function stopEffect() {
    effectAudio.pause();
    activeEffect = null;
    renderEffects();
  }
  function triggerEffect(effect) {
    if (activeEffect && activeEffect.id === effect.id && effect.loop) { stopEffect(); return; } // press again to stop a loop
    cancelCountdown(); // a pending automatic next song must not start under an effect
    if (bgActive && !bgAudio.paused) bgAudio.pause(); // an effect takes over from background music too
    if (!audio.paused) audio.pause();
    effectAudio.pause();
    effectAudio.src = effect.url;
    effectAudio.loop = Boolean(effect.loop);
    effectAudio.volume = 1;
    activeEffect = effect;
    effectAudio.play().catch(() => {
      activeEffect = null;
      renderEffects();
      showError("Your browser blocked the sound. Click the button again.");
    });
    renderEffects();
  }
  effectAudio.addEventListener("ended", () => { activeEffect = null; renderEffects(); });
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.target.closest?.("input, textarea, select, [contenteditable]")) return;
    const effects = state.effects || [];
    const index = Number(event.key) - 1;
    if (Number.isInteger(index) && index >= 0 && index < effects.length) { event.preventDefault(); triggerEffect(effects[index]); }
    else if (event.key === "Escape" && activeEffect) stopEffect();
  });

  // ---- automatic next song
  function setAutoStatus(text) { autoStatus.textContent = text; }
  function cancelCountdown() {
    clearInterval(countdownTimer);
    countdownTimer = null;
    $("#btn-cancel-countdown").hidden = true;
    if (!autoHold) setAutoStatus("");
  }
  // After a clip: the next song when auto-play is on, or, after the last song, the end of the game (always, so
  // the game doesn't sit open). Both wait the same number of seconds and can be cancelled.
  function startCountdown() {
    const last = state.songs_played >= state.total_songs;
    if (autoHold || state.game.status !== "active" || (!last && !autoBox.checked)) return;
    const due = Date.now() + clampNumber(autoSeconds.value, 0, 120, 10) * 1000;
    clearInterval(countdownTimer);
    $("#btn-cancel-countdown").hidden = false;
    const tick = () => {
      const left = Math.ceil((due - Date.now()) / 1000);
      if (left <= 0) { cancelCountdown(); if (last) finishGame(); else advance(); }
      else setAutoStatus(last ? `That was the last song. Ending the game in ${left}s.` : `Next song in ${left}s.`);
    };
    countdownTimer = setInterval(tick, 250);
    tick();
  }
  function onClipFinished() { if (playing) startCountdown(); }

  async function advance(expect) {
    cancelCountdown();
    autoHold = false;
    setAutoStatus("");
    // From the phone, `expect` is the song count it saw: the server ignores the tap if the game has moved on.
    const fromPhone = expect !== undefined;
    const data = await post("next", fromPhone ? { expect: String(expect) } : {}, { quiet: fromPhone });
    if (data) { playSong(data.current_song); render(data); }
  }
  async function skipNext(expectNext) {
    const fromPhone = expectNext !== undefined;
    const data = await post("skip", fromPhone ? { expect_next: String(expectNext) } : {}, { quiet: fromPhone });
    if (data) render(data);
  }

  // ---- phone remote: commands arrive over the live connection and act as if the host had clicked
  const seenCommands = new Set();
  const COMMAND_NAMES = { next: "Next song", replay: "Replay", pause: "Pause/Resume", skip: "Skip next", reshuffle: "Reshuffle remaining", start: "Start game",
    next_round: "Next round", effect: "Sound effect", stop_effect: "Stop effect" };
  function handleCommand(command) {
    if (seenCommands.has(command.id)) return; // never act twice on one command
    seenCommands.add(command.id);
    // A disabled button means "not allowed right now", so clicking only works when the host could have clicked it.
    const click = (selector) => { const button = $(selector); if (button && !button.disabled) button.click(); };
    switch (command.action) {
      case "next": if (!$("#btn-next").disabled) advance(command.expect); break;
      case "skip": if (!$("#btn-skip").disabled) skipNext(command.expect_next); break;
      case "reshuffle": click("#btn-reshuffle"); break;
      case "replay": click("#btn-replay"); break;
      case "pause": click("#btn-pause"); break;
      case "start": click("#btn-start"); break;
      case "next_round": click("#btn-next-round"); break;
      case "effect": {
        const effect = (state.effects || []).find((e) => e.id === command.effect);
        if (effect) triggerEffect(effect);
        break;
      }
      case "stop_effect": stopEffect(); break;
    }
    $("#remote-last").textContent = `Last from a phone: ${COMMAND_NAMES[command.action] || command.action}`;
  }
  function renderRemote() {
    const remote = state.remote || { enabled: false };
    $("#remote-intro").hidden = remote.enabled;
    $("#remote-panel").hidden = !remote.enabled;
    if (!remote.enabled) return;
    $("#remote-url").textContent = remote.url || `${window.location.origin}/remote`;
    $("#remote-code").textContent = remote.code;
    const qr = $("#remote-qr");  // the code is in the address, so a new code means a new picture
    const qrSrc = `/games/${gameId}/run/remote-qr.svg?c=${encodeURIComponent(remote.code)}`;
    if (qr.getAttribute("src") !== qrSrc) qr.setAttribute("src", qrSrc);
    qr.hidden = false;
    $("#remote-count").textContent = `${remote.connected} phone${remote.connected === 1 ? "" : "s"} connected.`;
  }
  async function setRemote(mode) {
    const data = await post("remote", { mode });
    if (data) { $("#remote-last").textContent = ""; render(data); }
  }
  $("#remote-turn-on").addEventListener("click", () => setRemote("on"));
  $("#remote-turn-off").addEventListener("click", () => setRemote("off"));
  $("#remote-new").addEventListener("click", () => {
    if (window.confirm("Disconnect every phone and make a new code?")) setRemote("new");
  });

  // A valid bingo holds auto-play so the host can check it; "Next song" resumes it.
  function noteNewWins(next) {
    const fresh = next.claims.filter((c) => !knownClaims.has(c.id));
    knownClaims = new Set(next.claims.map((c) => c.id));
    if (fresh.some((c) => c.status === "win")) {
      autoHold = true;
      clearInterval(countdownTimer);
      countdownTimer = null;
      $("#btn-cancel-countdown").hidden = true;
      if (next.songs_played >= next.total_songs) setAutoStatus("A team called bingo on the last song, so the game stays open. Press End game when you're ready.");
      else if (autoBox.checked) setAutoStatus("Auto-play is on hold: a team called bingo. Press Next song to continue.");
    }
  }
  [autoBox, autoSeconds, fadeSeconds].forEach((input) => input.addEventListener("change", () => {
    saveSettings();
    if (!autoBox.checked) { autoHold = false; cancelCountdown(); }
    if (input === fadeSeconds && audio.paused) { fadeLevel = 1; setOutput(); }
  }));

  // ---- drawing the state
  function fillRulesForm(round) {
    rulesForm.elements.name.value = round.name;
    rulesForm.elements.mode.value = round.mode;
    rulesForm.elements.lines_required.value = round.lines_required;
    rulesForm.elements.rows.checked = round.rows;
    rulesForm.elements.columns.checked = round.columns;
    rulesForm.elements.diagonals.checked = round.diagonals;
    renderShapeChoices(round);
  }

  // The global shapes that fit this card size, ticked where this round already uses them. A round keeps its
  // own copy of a shape, so a shape is matched to the round by name and squares.
  function renderShapeChoices(round) {
    const box = $("#rule-shapes");
    const dropdown = $("#rule-shapes-box");
    const key = (s) => `${s.name}|${s.cells.join(",")}`;
    const used = new Set((round.shapes || []).map(key));
    const available = state.shapes || [];
    dropdown.hidden = !available.length;
    $("#rule-shapes-none").hidden = !!available.length;
    box.replaceChildren(...available.map((shape) => {
      const label = el("label", "", "check");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.name = "shape_ids";
      input.value = shape.id;
      input.checked = used.has(key(shape));
      input.dataset.label = shape.name;
      label.append(input, ` ${shape.name}`);
      return label;
    }));
    // The dropdown's closed label is kept up to date by app.js on "change"; prompt it after a re-render.
    dropdown.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function renderRules() {
    const rounds = state.rounds;
    ruleRound.replaceChildren(...rounds.map((r) => {
      const option = el("option", `${r.number}. ${r.name}`);
      option.value = r.id;
      return option;
    }));
    const wanted = rounds.find((r) => r.number === formRound) || state.round || rounds[0];
    if (!wanted) return;
    ruleRound.value = wanted.id;
    const signature = JSON.stringify(wanted);
    if (wanted.number !== formRound || signature !== formSignature) {
      fillRulesForm(wanted); // only when the round changed, so typing isn't overwritten
      formRound = wanted.number;
      formSignature = signature;
    }
  }

  function render(next) {
    state = next;
    noteNewWins(next);
    if (next.game.status !== "active") cancelCountdown();
    const { game, round } = state;
    const draft = game.status === "draft";
    const active = game.status === "active";
    const remaining = state.total_songs - state.songs_played;

    $("#join-code").textContent = game.code;
    $("#join-url").textContent = state.join_url;
    $("#teams-count").textContent = `${state.teams.length} team${state.teams.length === 1 ? "" : "s"} joined.`;

    $("#btn-start").disabled = !draft;
    $("#btn-next").disabled = !active || remaining < 1;
    $("#btn-next").textContent = state.songs_played === 0 ? "Start music" : "Next song"; // nothing has played yet
    $("#btn-replay").disabled = !state.current_song;
    $("#btn-skip").disabled = !active || remaining < 2;
    $("#btn-reshuffle").disabled = !active || remaining < 2;
    $("#btn-finish").disabled = !active;

    const song = state.current_song;
    $("#progress").textContent = draft ? "Game not started." : `${state.songs_played} of ${state.total_songs} songs played`;
    const upcoming = state.next_song;
    if (upcoming && upcoming.audio_url !== preloaded) { // fetch the next clip ahead of time
      preloaded = upcoming.audio_url;
      preload.src = upcoming.audio_url;
    }

    $("#round-text").textContent = round ? `${round.number}. ${round.name}: ${round.text}` : "No round selected.";
    const hasNext = round && state.rounds.some((r) => r.number === round.number + 1);
    $("#btn-next-round").disabled = !active || !hasNext;
    $("#btn-next-round").textContent = hasNext ? `Start round ${round.number + 1}` : "No further round (add one below)";
    const current = state.winners.find((w) => round && w.round === round.number);
    $("#winners-text").textContent = current ? `Winners so far: ${current.teams.join(", ")}` : "";

    const claims = state.claims.map((c) => {
      const label = c.status === "win" ? "VALID" : "not valid";
      return el("li", `${c.team} (card ${c.ticket}): ${label} after song ${c.songs_played} \u2014 ${c.detail}`, c.status);
    });
    const winningCards = state.winning_cards || [];
    $("#would-win-count").textContent = winningCards.length ? `(${winningCards.length})` : "";
    renderWinningCards($("#would-win"), winningCards, showCard);
    $("#claims").replaceChildren(...(claims.length ? claims : [el("li", "No claims yet.", "muted")]));

    const teams = state.teams.map((t) => el("li", `${t.name} (card ${t.ticket})`));
    $("#teams").replaceChildren(...(teams.length ? teams : [el("li", "Nobody has joined yet.", "muted")]));

    // While a game is running the song on the speakers heads the queue, highlighted; everything
    // before it is in the separate Played box. Once the game ends there is no "now playing".
    const showCurrent = active && Boolean(song) && state.played.length > 0;
    const finishedSongs = showCurrent ? state.played.slice(1) : state.played; // newest first
    $("#played").replaceChildren(...(finishedSongs.length
      ? finishedSongs.map((p) => {
        const li = el("li", `${p.title}${p.artist ? " \u2014 " + p.artist : ""}`);
        li.value = p.n; // keep the real song number even though newest is listed first
        return li;
      })
      : [el("li", "Nothing has been played yet.", "muted")]));

    const queue = [];
    if (showCurrent) {
      const li = el("li", `\u25b6 ${songLine(song)}`, "current");
      li.value = state.played[0].n;
      li.setAttribute("aria-label", `Now playing: ${songLine(song)}`);
      if (song.fun_fact) li.append(factLine(song.fun_fact));
      queue.push(li);
    }
    state.upcoming.forEach((s, i) => {
      const li = el("li", songLine(s), i === 0 ? "next" : "");
      li.value = s.n; // the number the song will have when it is played
      if (i === 0 && s.fun_fact) li.append(factLine(s.fun_fact)); // the next song's note, so you can plan your patter
      queue.push(li);
    });
    const emptyQueue = draft ? "The songs are shuffled when you start the game, unless you set an order on the game page." : "No songs left.";
    $("#upcoming").replaceChildren(...(queue.length ? queue : [el("li", emptyQueue, "muted")]));
    $("#upcoming-count").textContent = state.upcoming.length ? `(${state.upcoming.length} to come)` : "";
    $("#played-count").textContent = finishedSongs.length ? `(${finishedSongs.length})` : "";

    // A valid bingo is the thing the host most needs to notice, so it gets a banner.
    const wins = state.claims.filter((c) => c.status === "win").reverse(); // oldest first, so ties read in order
    const banner = $("#claim-alert");
    banner.hidden = wins.length === 0;
    banner.textContent = wins.length
      ? "Bingo called! " + wins.map((w) => `${w.team} (card ${w.ticket}) after song ${w.songs_played}: ${w.detail}`).join(" \u2022 ")
      : "";

    renderRules();
    recheckCard();
    showProgress();
    applyLevel();
    renderEffects();
    renderBackground();
    renderRemote();
  }

  // ---- buttons
  $("#btn-start").addEventListener("click", async () => {
    stopBackground(true); // the game is about to begin
    const data = await post("start");
    if (!data) return;
    render(data);
    if (startPlays.checked) advance(); // the usual first step: play song one, so the host needn't press Next song too
  });
  $("#btn-next").addEventListener("click", () => advance());
  $("#btn-replay").addEventListener("click", () => { cancelCountdown(); playSong(state.current_song); });
  pauseButton.addEventListener("click", () => { if (audio.paused) audio.play(); else audio.pause(); });
  $("#btn-skip").addEventListener("click", () => skipNext());
  $("#btn-reshuffle").addEventListener("click", async () => { const d = await post("reshuffle"); if (d) render(d); });
  async function finishGame() {
    const d = await post("finish");
    if (d) {
      audio.pause();
      stopEffect();
      render(d);
      if (bgAfter.checked) startBackground();
    }
  }
  $("#btn-finish").addEventListener("click", () => { if (window.confirm("End the game for everyone?")) finishGame(); });
  $("#btn-cancel-countdown").addEventListener("click", () => {
    const ending = state.songs_played >= state.total_songs;
    cancelCountdown();
    setAutoStatus(ending ? "The game stays open. Press End game when you're ready." : "");
  });
  $("#btn-next-round").addEventListener("click", async () => {
    const d = await post("round", { number: state.round.number + 1 });
    if (d) { formRound = null; autoHold = false; setAutoStatus(""); render(d); }
  });

  // ---- rules: change what counts as a win, now or for a later round
  ruleRound.addEventListener("change", () => {
    const chosen = state.rounds.find((r) => String(r.id) === ruleRound.value);
    if (chosen) { fillRulesForm(chosen); formRound = chosen.number; formSignature = JSON.stringify(chosen); }
  });
  const ruleFields = () => {
    const f = rulesForm.elements;
    const fields = { name: f.name.value, mode: f.mode.value, lines_required: f.lines_required.value };
    ["rows", "columns", "diagonals"].forEach((key) => { if (f[key].checked) fields[key] = "on"; });
    fields.shape_ids = [...rulesForm.querySelectorAll("input[name=shape_ids]:checked")].map((box) => box.value);
    return fields;
  };
  rulesForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const d = await post("rules", { round_id: ruleRound.value, ...ruleFields() });
    if (d) { formSignature = ""; render(d); }
  });
  $("#btn-add-round").addEventListener("click", async () => {
    const d = await post("rounds", ruleFields());
    if (d) render(d);
  });

  // ---- check a printed card
  $("#check-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    checkedCard = { number: event.target.elements.ticket_number.value, at: "" };
    recheckCard();
  });
  function showCard(number) { // from the "Cards that win this round" list
    const form = $("#check-form");
    form.elements.ticket_number.value = number;
    checkedCard = { number: String(number), at: "" };
    recheckCard();
    form.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  // The card stays on screen and is checked again as songs play, until another card is checked.
  async function recheckCard() {
    if (!checkedCard) return;
    const at = `${state.songs_played}/${state.game.status}/${state.round && state.round.number}`;
    if (checkedCard.at === at) return;
    const card = checkedCard;
    card.at = at;
    const box = $("#check-result");
    const d = await post("check", { ticket_number: card.number }, { quiet: box.hidden === false && card.shown });
    if (card !== checkedCard) return; // another card was checked meanwhile
    if (!d) { box.hidden = true; checkedCard = null; return; }
    card.shown = true;
    renderCardCheck(box, d);
  }

  // ---- live updates
  connectLive(`/games/${gameId}/run/events`, {
    onState: render,
    onStatus: (name) => {
      $("#connection").textContent = statusText(name);
      $("#connection").classList.toggle("warn", name !== "live");
    },
    events: {
      command: handleCommand,
      remote: (info) => { state.remote = { ...(state.remote || {}), connected: info.connected }; renderRemote(); },
    },
  });

  render(state);
}
