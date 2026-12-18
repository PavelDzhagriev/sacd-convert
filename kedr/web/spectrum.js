/* Спектр по готовому файлу. Счёт идёт во втором потоке, картинка на диск не пишется. */
(function () {
  const cache = new Map();
  const waiters = [];
  const replies = new Map();
  let busy = false;
  let worker = null;
  let sequence = 0;

  function load(src) {
    const found = cache.get(src);
    if (found) return found;
    const pending = enqueue(() => decode(src));
    cache.set(src, pending);
    pending.catch(() => cache.delete(src));
    return pending;
  }

  function enqueue(task) {
    return new Promise((resolve, reject) => {
      waiters.push({ task, resolve, reject });
      pump();
    });
  }

  function pump() {
    if (busy || !waiters.length) return;
    busy = true;
    const next = waiters.shift();
    next.task().then(next.resolve, next.reject).finally(() => {
      busy = false;
      pump();
    });
  }

  async function decode(src) {
    const response = await fetch(src);
    if (!response.ok) throw new Error("spectrum");
    const header = Number(response.headers.get("X-Sample-Rate"));
    const bytes = await response.arrayBuffer();
    const context = openContext(header);
    try {
      const audio = await context.decodeAudioData(bytes);
      const channels = [];
      for (let index = 0; index < audio.numberOfChannels; index += 1) {
        channels.push(new Float32Array(audio.getChannelData(index)));
      }
      return ask(channels, audio.sampleRate);
    } finally {
      if (typeof context.close === "function") {
        const closed = context.close();
        if (closed && typeof closed.catch === "function") closed.catch(() => {});
      }
    }
  }

  function openContext(rate) {
    if (rate >= 8000 && rate <= 384000) {
      try {
        return new OfflineAudioContext(1, 1, rate);
      } catch {
        /* браузер не принял частоту файла */
      }
    }
    return new AudioContext();
  }

  function ask(channels, rate) {
    const thread = shared();
    const id = sequence + 1;
    sequence = id;
    return new Promise((resolve, reject) => {
      replies.set(id, { resolve, reject });
      thread.postMessage({ id, channels, rate }, channels.map((channel) => channel.buffer));
    });
  }

  function shared() {
    if (worker) return worker;
    worker = new Worker("/spectrum-worker.js");
    worker.onmessage = (event) => {
      const reply = replies.get(event.data && event.data.id);
      if (!reply) return;
      replies.delete(event.data.id);
      if (event.data.error) reply.reject(new Error("spectrum"));
      else reply.resolve(event.data.result);
    };
    worker.onerror = () => {
      const waiting = [...replies.values()];
      replies.clear();
      worker = null;
      waiting.forEach((reply) => reply.reject(new Error("spectrum")));
    };
    return worker;
  }

  function paint(canvas, data, width, height) {
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.round(width * ratio));
    canvas.height = Math.max(1, Math.round(height * ratio));
    const context = canvas.getContext("2d");
    const image = context.createImageData(canvas.width, canvas.height);
    const pixels = image.data;
    const maxFreq = data.rate / 2;
    for (let y = 0; y < canvas.height; y += 1) {
      const freq = (1 - y / (canvas.height - 1 || 1)) * maxFreq;
      const bin = (freq * data.fft) / data.rate;
      for (let x = 0; x < canvas.width; x += 1) {
        const column = Math.min(data.columns - 1, Math.floor((x / canvas.width) * data.columns));
        const level = sample(data, column, bin);
        const [red, green, blue] = color(level);
        const offset = (y * canvas.width + x) * 4;
        pixels[offset] = red;
        pixels[offset + 1] = green;
        pixels[offset + 2] = blue;
        pixels[offset + 3] = 255;
      }
    }
    context.putImageData(image, 0, 0);
    canvas._spec = { data, width, height, ratio, lowpass: canvas._lowpass || 0 };
    drawGuides(context, canvas._spec);
    canvas._spec.image = context.getImageData(0, 0, canvas.width, canvas.height);
  }

  function guides(data, lowpass) {
    const nyquist = data.rate / 2;
    const marks = [];
    for (const freq of [20000, 40000]) {
      if (freq > 0 && freq < nyquist - 50) marks.push({ freq, cutoff: false });
    }
    if (lowpass > 0 && lowpass < nyquist - 50) {
      const same = marks.find((mark) => Math.abs(mark.freq - lowpass) < 400);
      if (same) same.cutoff = true;
      else marks.push({ freq: lowpass, cutoff: true });
    }
    return marks;
  }

  function drawGuides(context, spec) {
    const { data, width, height, ratio, lowpass } = spec;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    for (const mark of guides(data, lowpass)) {
      const y = (1 - mark.freq / (data.rate / 2)) * (height - 1);
      context.strokeStyle = mark.cutoff ? "rgba(246, 240, 231, 0.92)" : "rgba(246, 240, 231, 0.22)";
      context.lineWidth = mark.cutoff ? 1.25 : 1;
      context.setLineDash(mark.cutoff ? [] : [3, 4]);
      context.beginPath();
      context.moveTo(0, y + 0.5);
      context.lineTo(width, y + 0.5);
      context.stroke();
      context.setLineDash([]);
    }
    context.setTransform(1, 0, 0, 1, 0, 0);
    mountScale(context.canvas, spec);
  }

  function mountScale(canvas, spec) {
    const block = canvas.parentElement;
    if (!block || !block.classList.contains("spectrum-block")) return;
    const scale = block.querySelector(".spectrum-scale");
    if (!scale) return;
    scale.replaceChildren();
    const nyquist = spec.data.rate / 2;
    for (const mark of guides(spec.data, spec.lowpass)) {
      const label = document.createElement("span");
      label.textContent = hertz(mark.freq);
      label.style.top = `${(1 - mark.freq / nyquist) * 100}%`;
      if (mark.cutoff) label.className = "cutoff";
      scale.append(label);
    }
  }

  function sample(data, column, bin) {
    const low = Math.max(0, Math.min(data.bins - 1, Math.floor(bin)));
    const high = Math.min(data.bins - 1, low + 1);
    const mix = bin - low;
    const left = data.db[column * data.bins + low];
    const right = data.db[column * data.bins + high];
    return left + (right - left) * mix;
  }

  function color(level) {
    const stops = [
      [-110, [12, 11, 10]],
      [-84, [42, 30, 20]],
      [-58, [122, 64, 28]],
      [-36, [196, 112, 48]],
      [-18, [236, 186, 120]],
      [-6, [246, 240, 231]],
    ];
    if (level <= stops[0][0]) return stops[0][1];
    const last = stops[stops.length - 1];
    if (level >= last[0]) return last[1];
    let index = 0;
    while (stops[index + 1][0] < level) index += 1;
    const [leftLevel, left] = stops[index];
    const [rightLevel, right] = stops[index + 1];
    const mix = (level - leftLevel) / (rightLevel - leftLevel);
    return [0, 1, 2].map((channel) => Math.round(left[channel] + (right[channel] - left[channel]) * mix));
  }

  function whenReady(canvas, src, width, height, options) {
    canvas._lowpass = options && options.lowpass ? options.lowpass : 0;
    const draw = (data) => {
      requestAnimationFrame(() => {
        if (!canvas.isConnected) return;
        ensureScale(canvas);
        const target = width || canvas.clientWidth || 640;
        paint(canvas, data, target, height);
      });
    };
    load(src).then(draw).catch(() => canvas.dispatchEvent(new Event("spectrum-error")));
  }

  function ensureScale(canvas) {
    const block = canvas.parentElement;
    if (!block || !block.classList.contains("spectrum-block")) return;
    if (block.querySelector(".spectrum-scale")) return;
    const scale = document.createElement("div");
    scale.className = "spectrum-scale";
    block.append(scale);
  }

  function thumb(src, options) {
    const canvas = document.createElement("canvas");
    whenReady(canvas, src, 56, 32, options);
    return canvas;
  }

  function bind(canvas, readout, idle, fail) {
    readout.textContent = idle;
    canvas.addEventListener("spectrum-error", () => {
      readout.textContent = fail;
    });
    canvas.addEventListener("mousemove", (event) => {
      const spec = canvas._spec;
      if (!spec) return;
      const rect = canvas.getBoundingClientRect();
      const x = Math.max(0, Math.min(spec.width - 1, event.clientX - rect.left));
      const y = Math.max(0, Math.min(spec.height - 1, event.clientY - rect.top));
      spec.hover = { x, y };
      restore(canvas);
      readout.textContent = reading(spec.data, x / spec.width, 1 - y / (spec.height - 1 || 1));
    });
    canvas.addEventListener("mouseleave", () => {
      if (canvas._spec) canvas._spec.hover = null;
      restore(canvas);
      readout.textContent = idle;
    });
    canvas.addEventListener("click", (event) => seek(canvas, event));
  }

  const player = {
    audio: null,
    src: "",
    canvas: null,
    volume: 1,
    loop: 0,
    listener: null,
    ended: null,
  };

  function play(src, volume) {
    if (typeof volume === "number") setVolume(volume);
    ensureAudio(src);
    const started = player.audio.play();
    if (started && typeof started.catch === "function") started.catch(() => notify());
    arm();
  }

  function toggle() {
    const audio = player.audio;
    if (!audio) return false;
    if (audio.paused || audio.ended) resume();
    else audio.pause();
    return true;
  }

  function resume() {
    const audio = player.audio;
    if (!audio) return;
    if (audio.ended) audio.currentTime = 0;
    if (audio.paused || audio.ended) {
      const started = audio.play();
      if (started && typeof started.catch === "function") started.catch(() => notify());
    }
    arm();
  }

  function stop() {
    if (player.loop) cancelAnimationFrame(player.loop);
    player.loop = 0;
    halt();
    player.canvas = null;
    notify();
  }

  function setVolume(value) {
    player.volume = Math.max(0, Math.min(1, value));
    if (player.audio) player.audio.volume = player.volume;
  }

  function seekTo(ratio) {
    const audio = player.audio;
    if (!audio || !audio.duration) return;
    audio.currentTime = Math.max(0, Math.min(audio.duration, ratio * audio.duration));
    paintHead();
    notify();
  }

  function currentTime() {
    return player.audio ? player.audio.currentTime || 0 : 0;
  }

  function watch(canvas, src) {
    canvas._src = src;
    player.canvas = canvas;
    paintHead();
  }

  function subscribe(fn) {
    player.listener = fn;
  }

  function onEnded(fn) {
    player.ended = fn;
  }

  function ensureAudio(src) {
    if (player.audio && player.src === src) return;
    halt();
    const audio = new Audio();
    audio.preload = "metadata";
    audio.volume = player.volume;
    audio.src = src;
    audio.addEventListener("play", notify);
    audio.addEventListener("pause", notify);
    audio.addEventListener("loadedmetadata", notify);
    audio.addEventListener("ended", () => {
      notify();
      if (player.ended) player.ended();
    });
    player.audio = audio;
    player.src = src;
  }

  function halt() {
    const audio = player.audio;
    if (!audio) return;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    player.audio = null;
    player.src = "";
  }

  function arm() {
    if (player.loop) return;
    const tick = () => {
      const audio = player.audio;
      if (!audio || audio.paused || audio.ended) {
        player.loop = 0;
        return;
      }
      paintHead();
      notify();
      player.loop = requestAnimationFrame(tick);
    };
    player.loop = requestAnimationFrame(tick);
  }

  function paintHead() {
    const canvas = player.canvas;
    if (!canvas || !canvas.isConnected || canvas._src !== player.src) return;
    restore(canvas);
  }

  function notify() {
    if (!player.listener) return;
    const audio = player.audio;
    player.listener({
      src: player.src,
      playing: Boolean(audio && !audio.paused && !audio.ended),
      current: audio ? audio.currentTime || 0 : 0,
      duration: audio && Number.isFinite(audio.duration) ? audio.duration : 0,
    });
  }

  function seek(canvas, event) {
    const spec = canvas._spec;
    const audio = player.audio;
    if (!spec || !audio || canvas._src !== player.src) return;
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / (rect.width || 1)));
    const place = () => seekTo(ratio);
    if (audio.readyState >= 1) place();
    else audio.addEventListener("loadedmetadata", place, { once: true });
    if (audio.paused) audio.play().catch(() => notify());
    arm();
  }

  function restore(canvas) {
    const spec = canvas._spec;
    if (!spec || !spec.image) return;
    const context = canvas.getContext("2d");
    context.putImageData(spec.image, 0, 0);
    if (spec.hover) {
      context.setTransform(spec.ratio, 0, 0, spec.ratio, 0, 0);
      context.strokeStyle = "rgba(244, 241, 236, 0.55)";
      context.lineWidth = 1;
      context.beginPath();
      context.moveTo(spec.hover.x + 0.5, 0);
      context.lineTo(spec.hover.x + 0.5, spec.height);
      context.moveTo(0, spec.hover.y + 0.5);
      context.lineTo(spec.width, spec.hover.y + 0.5);
      context.stroke();
      context.setTransform(1, 0, 0, 1, 0, 0);
    }
    drawPlayhead(context, spec);
  }

  function drawPlayhead(context, spec) {
    const audio = player.audio;
    if (!audio || context.canvas._src !== player.src || !audio.duration) return;
    if (audio.paused && audio.currentTime <= 0) return;
    const x = Math.max(0, Math.min(spec.width - 1, (audio.currentTime / audio.duration) * spec.width));
    context.setTransform(spec.ratio, 0, 0, spec.ratio, 0, 0);
    context.beginPath();
    context.moveTo(x + 0.5, 0);
    context.lineTo(x + 0.5, spec.height);
    context.strokeStyle = "rgba(12, 11, 10, 0.85)";
    context.lineWidth = 3;
    context.stroke();
    context.strokeStyle = "rgba(244, 241, 236, 0.95)";
    context.lineWidth = 1.25;
    context.stroke();
    context.fillStyle = "rgba(244, 241, 236, 0.95)";
    context.beginPath();
    context.moveTo(x - 4, 0);
    context.lineTo(x + 4, 0);
    context.lineTo(x, 6);
    context.fill();
    context.setTransform(1, 0, 0, 1, 0, 0);
  }

  function reading(data, xRatio, yRatio) {
    const column = Math.min(data.columns - 1, Math.floor(xRatio * data.columns));
    const freq = Math.max(0, yRatio) * (data.rate / 2);
    const level = sample(data, column, (freq * data.fft) / data.rate);
    const time = (column * data.hop) / data.rate;
    return `${clock(time)} · ${hertz(freq)} · ${decibel(level)}`;
  }

  function clock(seconds) {
    const whole = Math.max(0, Math.round(seconds));
    return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
  }

  function hertz(freq) {
    const russian = document.documentElement.lang !== "en";
    if (freq < 1000) return `${Math.round(freq)} ${russian ? "Гц" : "Hz"}`;
    const khz = freq / 1000;
    const raw = Number.isInteger(khz) ? String(khz) : khz.toFixed(1);
    const text = raw.replace(".", russian ? "," : ".");
    return `${text} ${russian ? "кГц" : "kHz"}`;
  }

  function decibel(level) {
    const rounded = Math.round(level);
    const sign = rounded > 0 ? "+" : "";
    const unit = document.documentElement.lang === "en" ? "dB" : "дБ";
    return `${sign}${rounded} ${unit}`;
  }

  window.KedrSpectrum = {
    thumb, whenReady, bind, play, toggle, resume, stop, setVolume, seekTo, currentTime, watch, subscribe, onEnded,
  };
})();
