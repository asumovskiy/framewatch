// A comparison and a scrub can overlap. Cancel pending seeks before changing mode.
function waitForMedia(element, event, signal) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(fail, 20000);
    const cleanup = () => {
      clearTimeout(timer);
      element.removeEventListener(event, ready);
      element.removeEventListener("error", fail);
      signal.removeEventListener("abort", fail);
    };
    function ready() {
      cleanup();
      resolve();
    }
    function fail() {
      cleanup();
      reject(new Error("Media unavailable"));
    }
    element.addEventListener(event, ready);
    element.addEventListener("error", fail);
    signal.addEventListener("abort", fail);
  });
}

class Player {
  constructor(plot) {
    this.plot = plot;
    this.video = $("video");
    this.ready = demo;
    this.mode = "none";
    this.objectURL = null;
    this.job = new AbortController();
    this.frame = null;
    this.looping = false;
    this.starting = false;
    this.pending = null;
    const v = this.video;
    v.muted = true;
    v.onclick = () => this.play();
    v.onplay = () => this.updatePlay();
    v.onpause = () => this.updatePlay();
    v.onended = () => {
      if (this.mode !== "video") return;
      if (this.looping) this.repeat();
      else this.plot.update(analysis.duration_s);
    };
    v.ontimeupdate = () => this.updatePosition();
    v.onloadedmetadata = () => {
      if (this.pending != null && this.mode === "video") {
        v.currentTime = this.pending;
        this.pending = null;
      }
      v.playbackRate = Number($("speed").value);
    };
    v.onwaiting = () => {
      if (this.mode === "video") $("loading").hidden = false;
    };
    v.oncanplay = () => {
      if (this.mode === "video") $("loading").hidden = true;
    };
    v.onerror = () => {
      if (v.error) this.unavailable();
    };
    $("play").onclick = () => this.play();
    $("loop").onclick = () => this.loop();
    $("toggle").onclick = () => this.toggle();
    $("speed").onchange = (e) => {
      v.playbackRate = Number(e.target.value);
    };
    $("full").onclick = () => this.fullscreen();
    $("full").hidden = !document.fullscreenEnabled;
    $("split").oninput = (e) => {
      $("compare").style.setProperty("--cut", `${e.target.value}%`);
      e.target.setAttribute("aria-valuetext", `${e.target.value}%`);
    };
    if (!demo) {
      $("attach").onclick = () => $("video-file").click();
      $("video-file").onchange = (e) => {
        const file = e.target.files[0];
        e.target.value = "";
        if (file) this.attach(file);
      };
      $("detach").onclick = () => this.detach();
    }
    this.controls();
  }

  controls() {
    $("placeholder").hidden = this.ready;
    $("play").disabled = $("speed").disabled = !this.ready;
    $("loop").disabled = !this.ready || current < 0;
    $("toggle").disabled = !this.ready || !details[current]?.before;
    $("toggle").setAttribute("aria-pressed", this.mode === "compare");
    $("loop").setAttribute("aria-pressed", this.looping);
    $("detach").hidden = demo || !this.ready;
  }

  updatePlay() {
    const active = !this.video.paused;
    const label = active ? "Пауза" : "Воспроизвести";
    $("play").setAttribute("aria-label", label);
    $("play").title = label + " (Пробел)";
    $("play")
      .querySelector("use")
      .setAttribute("href", active ? "#i-pause" : "#i-play");
    cancelAnimationFrame(this.frame);
    const tick = () => {
      if (this.video.paused) return;
      this.updatePosition();
      this.frame = requestAnimationFrame(tick);
    };
    if (active) tick();
  }

  updatePosition() {
    const v = this.video;
    if (this.mode !== "video" || v.seeking || this.pending != null) return;
    if (this.looping && !v.paused && v.currentTime >= events[current].end_s + 0.65) {
      v.currentTime = this.loopStart();
      return;
    }
    if (!this.looping) follow(v.currentTime);
    this.plot.update(Math.min(analysis.duration_s, v.currentTime));
  }

  switchMode(mode) {
    this.job.abort();
    this.job = new AbortController();
    this.video.pause();
    this.starting = false;
    this.pending = null;
    this.looping = false;
    this.mode = mode;
    this.video.hidden = mode !== "video";
    $("compare").hidden = true;
    $("loading").hidden = true;
    this.controls();
    return this.job.signal;
  }

  async attach(file) {
    const signal = this.switchMode("none");
    $("notice").hidden = true;
    const url = URL.createObjectURL(file);
    const v = this.video;
    v.preload = "metadata";
    v.src = url;
    $("attach").disabled = true;
    try {
      await waitForMedia(v, "loadedmetadata", signal);
      const tolerance = Math.max(0.2, 2 / analysis.fps);
      if (
        v.videoWidth !== analysis.width ||
        v.videoHeight !== analysis.height ||
        !Number.isFinite(v.duration) ||
        Math.abs(v.duration - analysis.duration_s) > tolerance
      ) {
        notify("Размеры или длительность видео отличаются от отчёта. Выберите исходную запись.");
        return;
      }
      this.objectURL = url;
      this.ready = true;
      this.show();
    } catch {
      if (!signal.aborted)
        notify(
          "Браузер не смог прочитать запись. Попробуйте другой браузер или настольный FrameWatch. Отметки можно сохранить в меню «Отчёт».",
        );
    } finally {
      if (this.objectURL !== url) {
        URL.revokeObjectURL(url);
        if (v.src === url) {
          v.removeAttribute("src");
          v.load();
        }
      }
      $("attach").disabled = false;
    }
  }

  detach() {
    this.ready = false;
    this.switchMode("none");
    this.video.removeAttribute("src");
    this.video.load();
    if (this.objectURL) URL.revokeObjectURL(this.objectURL);
    this.objectURL = null;
    for (const id of ["during", "before"]) $(id).width = 1;
  }

  unavailable() {
    if (this.mode !== "video") return;
    const v = this.video;
    // Some browsers advertise H.264 even when the system decoder is missing.
    // Retry with the smaller VP9 copy, preserving the seek and playback intent.
    if (
      demo &&
      v.error &&
      v.getAttribute("src") === "video.mp4" &&
      v.canPlayType('video/webm; codecs="vp9"')
    ) {
      const resume = !v.paused || this.starting;
      this.job.abort();
      this.job = new AbortController();
      this.pending = this.plot.position;
      $("loading").hidden = false;
      v.src = "preview.webm";
      if (resume) this.start();
      return;
    }
    if (demo) {
      v.removeAttribute("src");
      v.load();
    }
    if (demo && details[current]?.before) this.compare();
    else if (!demo) this.detach();
    notify("Не удалось воспроизвести видео. Проверьте файл и поддержку кодека.");
  }

  async capture(side, moment, signal) {
    const canvas = $(side);
    let source;
    if (demo) {
      source = new Image();
      source.src = `${current + 1}-${side}.webp`;
      await source.decode();
    } else {
      source = this.video;
      const ready = waitForMedia(source, "seeked", signal);
      source.currentTime = moment.seek;
      await ready;
    }
    if (signal.aborted) return;
    const scale = Math.min(1, 1600 / Math.max(analysis.width, analysis.height));
    canvas.width = Math.max(1, Math.round(analysis.width * scale));
    canvas.height = Math.max(1, Math.round(analysis.height * scale));
    canvas.getContext("2d").drawImage(source, 0, 0, canvas.width, canvas.height);
  }

  async compare() {
    const detail = details[current];
    if (!this.ready || !detail?.before) return;
    const signal = this.switchMode("compare");
    $("left-time").textContent = stamp(detail.before.time);
    $("right-time").textContent = stamp(detail.during.time);
    $("kind").textContent = labels[events[current].kind];
    this.plot.update(detail.during.time);
    $("loading").hidden = false;
    try {
      // A local clip uses one decoder, so the seeks must be sequential.
      if (demo) {
        await Promise.all([
          this.capture("before", detail.before, signal),
          this.capture("during", detail.during, signal),
        ]);
      } else {
        await this.capture("before", detail.before, signal);
        if (!signal.aborted) await this.capture("during", detail.during, signal);
      }
      if (signal.aborted) return;
      $("compare").hidden = false;
      $("loading").hidden = true;
    } catch {
      if (signal.aborted) return;
      this.switchMode("none");
      notify("Не удалось открыть оба кадра. Можно перейти к воспроизведению.");
    }
  }

  show() {
    const detail = details[current];
    if (this.ready && detail?.before) this.compare();
    else this.seek(detail?.during.time ?? 0);
  }

  seek(time, track = true) {
    const target = Math.min(analysis.duration_s, Math.max(0, time));
    if (track) follow(target);
    this.plot.update(target);
    if (!this.ready) {
      this.controls();
      return;
    }
    this.switchMode("video");
    const v = this.video;
    if (demo && !v.hasAttribute("src")) {
      v.preload = "auto";
      v.src = v.canPlayType('video/mp4; codecs="avc1.64001f"') ? "video.mp4" : "preview.webm";
    }
    if (v.readyState < 1) {
      this.pending = target;
      $("loading").hidden = false;
    } else v.currentTime = target;
  }

  toggle() {
    if ($("toggle").disabled) return;
    if (this.mode === "compare") this.seek(this.plot.position);
    else this.compare();
  }

  start() {
    const signal = this.job.signal;
    this.starting = true;
    this.video
      .play()
      .catch((error) => {
        if (signal.aborted || error.name === "AbortError") return;
        if (error.name === "NotAllowedError") {
          notify("Браузер остановил воспроизведение. Нажмите на видео, чтобы продолжить.");
        } else this.unavailable();
      })
      .finally(() => {
        if (!signal.aborted) this.starting = false;
      });
  }

  play() {
    if (!this.ready) return;
    if (!this.video.paused) {
      this.video.pause();
      return;
    }
    if (this.mode === "compare") this.seek(this.loopStart(), false);
    else if (this.mode !== "video" || this.video.ended) this.seek(0);
    this.start();
  }

  loopStart() {
    return Math.max(0, events[current].start_s - 0.65);
  }

  repeat() {
    this.seek(this.loopStart(), false);
    this.looping = true;
    this.controls();
    this.start();
  }

  loop() {
    if ($("loop").disabled) return;
    if (!this.looping) this.repeat();
    else {
      this.looping = false;
      this.video.pause();
      this.controls();
    }
  }

  async fullscreen() {
    if (!document.fullscreenEnabled) return;
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.querySelector(".monitor").requestFullscreen();
    } catch {
      notify("Полноэкранный режим недоступен.");
    }
  }
}
