(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const DEFAULT_RULES = [
    { match: "courseware", zoom: 33 },
    { match: "spoccourseIndex", zoom: 100 },
    { match: "coursePreview", zoom: 100 },
    { match: "login", zoom: 100 },
    { match: "passport", zoom: 100 },
    { match: "study", zoom: 33 },
    { match: "zjy2.icve.com.cn", zoom: 100 },
  ];
  const TITLES = {
    dashboard: ["概览", "登录后启动浏览器，脚本会自动接管课件学习。"],
    account: ["账号", "账号按模块独立保存；优学院使用账号密码自动登录。"],
    theme: ["主题", "调整深色模式与界面质感。"],
    zoom: ["网址缩放", "按网址包含文字匹配对应的浏览器缩放。"],
    extensions: ["扩展", "安装、启用或移除浏览器扩展。"],
    updates: ["更新公告", "查看更新日志，并从 GitHub 检查新版本。"],
  };
  const THEME_KEY = "maomao.theme";
  const MODE_KEY = "maomao.mode";
  const MATERIAL_KEY = "maomao.material";
  const FONT_KEY = "maomao.font";
  const FONT_PRESETS = {
    yahei: '"Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", "微软雅黑", sans-serif',
    shige: '"MaoMaoShiGe", "Microsoft YaHei", sans-serif',
    song: '"SimSun", "Songti SC", "Noto Serif CJK SC", serif',
    kai: '"KaiTi", "楷体", serif',
    hei: '"SimHei", "黑体", sans-serif',
    deng: '"DengXian", "等线", sans-serif',
  };
  const FONT_LABELS = { yahei: "微软雅黑", shige: "诗歌明信片", song: "宋体", kai: "楷体", hei: "黑体", deng: "等线" };
  const MATERIAL_LEVELS = ["none", "verylow", "low", "medium", "high", "ultra"];
  const MATERIAL_LABELS = { none: "无", verylow: "极低", low: "低", medium: "中", high: "高", ultra: "完整" };
  const DISCLAIMER_KEY = "maomao.disclaimer.v1";
  const DISCLAIMER_SECONDS = 5;

  const app = {
    ready: false,
    polling: false,
    state: null,
    rules: [],
    rulesDirty: false,
    renderedRules: false,
    renderedAnnouncements: "",
    renderedExtensions: "",
    lastLoginError: "",
    logoVersion: "",
    moduleId: "",
    umoocDirty: false,
    materialLevel: "ultra",
    fontId: "yahei",
    toastTimer: 0,
    update: null,
    accepted: false,
    disclaimerLoaded: false,
    disclaimerReady: false,
    disclaimerTimer: 0,
  };

  const ROUTES = {
    get_state: "/api/state",
    start: "/api/start",
    stop: "/api/stop",
    login: "/api/login",
    save_umooc_account: "/api/save_umooc_account",
    clear_umooc_account: "/api/clear_umooc_account",
    save_config: "/api/save_config",
    save_zoom_rules: "/api/save_rules",
    switch_module: "/api/switch_module",
    toggle_extension: "/api/toggle_ext",
    remove_extension: "/api/remove_ext",
    install_extension: "/api/install_ext",
    open_data_dir: "/api/open_data",
    check_update: "/api/check_update",
    install_update: "/api/install_update",
    open_github: "/api/open_github",
    get_disclaimer: "/api/disclaimer",
    accept_disclaimer: "/api/accept_disclaimer",
    window_minimize: "/api/window/minimize",
    window_toggle_max: "/api/window/maximize",
    window_close: "/api/window/close",
    quit: "/api/quit",
  };

  async function call(method, ...args) {
    const route = ROUTES[method];
    if (!route) return { ok: false, error: "未知接口" };
    let options = { method: "GET", cache: "no-store" };
    if (method !== "get_state" && method !== "get_disclaimer") {
      let body = {};
      if (method === "save_zoom_rules") body = { rules: args[0] || [] };
      else if (method === "toggle_extension") body = { id: args[0], enabled: args[1] };
      else if (method === "remove_extension") body = { id: args[0] };
      else if (method === "install_extension") body = { filename: args[0], data: args[1] };
      else if (method === "switch_module") body = { module: args[0] };
      else if (method === "save_umooc_account") body = { username: args[0], password: args[1] };
      else if (method === "save_config") body = args[0] || {};
      options = {
        method: "POST",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      };
    }
    try {
      const response = await fetch(route, options);
      const data = await response.json();
      return data && typeof data === "object" ? data : { ok: false, error: "返回格式错误" };
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  }

  function toast(message, timeout = 2800) {
    const box = $("toast");
    $("toastText").textContent = message;
    box.classList.add("show");
    window.clearTimeout(app.toastTimer);
    app.toastTimer = window.setTimeout(() => box.classList.remove("show"), timeout);
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ---------------------------------------------------------------- 免责声明

  function lockApplication(locked) {
    const root = $("app");
    if (locked) root.setAttribute("inert", "");
    else root.removeAttribute("inert");
    document.body.classList.toggle("disclaimer-open", locked);
  }

  function updateDisclaimerButton() {
    const checked = $("disclaimerCheck").checked;
    $("disclaimerAgree").disabled = !(app.disclaimerReady && checked);
  }

  function startDisclaimerCountdown() {
    if (app.disclaimerLoaded) return;
    app.disclaimerLoaded = true;
    const deadline = Date.now() + DISCLAIMER_SECONDS * 1000;
    const tick = () => {
      const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      app.disclaimerReady = remaining === 0;
      $("disclaimerCheck").disabled = !app.disclaimerReady;
      $("disclaimerAgreeText").textContent = app.disclaimerReady
        ? "同意并进入"
        : `请阅读 ${remaining} 秒`;
      $("disclaimerHint").textContent = app.disclaimerReady
        ? "已阅读 5 秒，请勾选同意后进入。"
        : `请仔细阅读，还需 ${remaining} 秒…`;
      updateDisclaimerButton();
      if (!app.disclaimerReady) app.disclaimerTimer = window.setTimeout(tick, 180);
    };
    tick();
  }

  function renderDisclaimer(state) {
    if (app.disclaimerLoaded) return;
    if (!state.disclaimer) return;
    $("disclaimerBody").textContent = state.disclaimer;
    $("disclaimerHint").textContent = "请阅读免责声明，5 秒后可勾选同意。";
    startDisclaimerCountdown();
  }

  function finishDisclaimerAccepted() {
    app.accepted = true;
    app.disclaimerLoaded = true;
    app.disclaimerReady = true;
    lockApplication(false);
    $("disclaimerModal").classList.remove("show");
    $("disclaimerModal").setAttribute("aria-hidden", "true");
    window.setTimeout(() => checkUpdate(true), 1500);
  }

  function acceptDisclaimer() {
    if (!app.disclaimerReady || !$("disclaimerCheck").checked) return;
    try {
      localStorage.setItem(DISCLAIMER_KEY, "1");
    } catch (_) {}
    finishDisclaimerAccepted();
    call("accept_disclaimer");
    refresh();
  }

  async function declineDisclaimer() {
    $("disclaimerDecline").disabled = true;
    $("disclaimerHint").textContent = "正在退出程序…";
    await call("quit");
    window.close();
  }

  async function initDisclaimer() {
    let accepted = false;
    try {
      accepted = localStorage.getItem(DISCLAIMER_KEY) === "1";
    } catch (_) {}
    $("disclaimerCheck").addEventListener("change", updateDisclaimerButton);
    $("disclaimerAgree").addEventListener("click", acceptDisclaimer);
    $("disclaimerDecline").addEventListener("click", declineDisclaimer);
    if (!accepted) {
      const remote = await call("get_disclaimer");
      accepted = !!(remote && remote.ok && remote.accepted);
      if (accepted) {
        try {
          localStorage.setItem(DISCLAIMER_KEY, "1");
        } catch (_) {}
      }
    }
    if (accepted) {
      finishDisclaimerAccepted();
      return;
    }
    lockApplication(true);
    $("disclaimerModal").classList.add("show");
    $("disclaimerModal").setAttribute("aria-hidden", "false");
    window.setTimeout(() => {
      $("disclaimerBody").setAttribute("tabindex", "0");
      $("disclaimerBody").focus();
      $("disclaimerBody").scrollTop = 0;
    }, 100);
    window.setTimeout(() => {
      if (!app.disclaimerLoaded) {
        $("disclaimerHint").textContent = "免责声明加载超时，请检查程序文件是否完整。";
      }
    }, 9000);
  }

  // ---------------------------------------------------------------- 主题

  function applyMode(mode, persist = true) {
    const dark = mode === "dark";
    document.body.classList.toggle("dark", dark);
    $("modeToggle").title = dark ? "切换到浅色模式" : "切换到深色模式";
    $("modeToggle").setAttribute("aria-label", $("modeToggle").title);
    $("modeToggle").setAttribute("aria-pressed", dark ? "true" : "false");
    $("darkModeSwitch").classList.toggle("on", dark);
    $("darkModeSwitch").setAttribute("aria-pressed", dark ? "true" : "false");
    if (persist) localStorage.setItem(MODE_KEY, dark ? "dark" : "light");
  }

  function initMode() {
    let mode = localStorage.getItem(MODE_KEY);
    if (mode !== "light" && mode !== "dark") {
      mode = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    applyMode(mode, false);
    const toggle = () => {
      applyMode(document.body.classList.contains("dark") ? "light" : "dark");
    };
    $("modeToggle").addEventListener("click", toggle);
    $("darkModeSwitch").addEventListener("click", toggle);
  }

  function applyTheme(alpha, blur, persist = true) {
    const nextAlpha = Math.min(100, Math.max(30, Number(alpha) || 76));
    const nextBlur = Math.min(40, Math.max(0, Number(blur) || 0));
    document.documentElement.style.setProperty("--glass-alpha", String(nextAlpha / 100));
    document.documentElement.style.setProperty("--glass-blur", `${nextBlur}px`);
    $("glassAlpha").value = String(nextAlpha);
    $("glassBlur").value = String(nextBlur);
    $("glassAlphaOut").textContent = `${nextAlpha}%`;
    $("glassBlurOut").textContent = `${nextBlur}px`;
    if (persist) {
      localStorage.setItem(THEME_KEY, JSON.stringify({ alpha: nextAlpha, blur: nextBlur }));
    }
  }

  function applyMaterial(level, persist = true) {
    const next = MATERIAL_LEVELS.includes(level) ? level : "ultra";
    app.materialLevel = next;
    MATERIAL_LEVELS.forEach((item) => {
      document.body.classList.toggle(`material-${item}`, item === next);
    });
    document.querySelectorAll(".material-option").forEach((button) => {
      button.classList.toggle("active", button.dataset.material === next);
    });
    const chip = $("materialChip");
    if (chip) chip.textContent = MATERIAL_LABELS[next];
    if (persist) {
      try {
        localStorage.setItem(MATERIAL_KEY, next);
      } catch (_) {}
    }
  }

  function initMaterial() {
    let level = "ultra";
    try {
      const stored = localStorage.getItem(MATERIAL_KEY);
      if (MATERIAL_LEVELS.includes(stored)) level = stored;
    } catch (_) {}
    applyMaterial(level, false);
    document.querySelectorAll(".material-option").forEach((button) => {
      button.addEventListener("click", () => {
        applyMaterial(button.dataset.material);
        toast(`材质动效：${MATERIAL_LABELS[app.materialLevel]}`);
      });
    });
  }

  function applyFont(fontId, persist = true) {
    const key = fontId === "default" ? "yahei" : fontId;
    const next = FONT_PRESETS[key] ? key : "yahei";
    app.fontId = next;
    document.documentElement.style.setProperty("--font", FONT_PRESETS[next]);
    document.querySelectorAll(".font-option").forEach((button) => {
      button.classList.toggle("active", button.dataset.font === next);
    });
    const chip = $("fontChip");
    if (chip) chip.textContent = FONT_LABELS[next];
    if (next === "shige" && document.fonts && document.fonts.load) {
      document.fonts.load('16px "MaoMaoShiGe"').catch(() => {});
    }
    if (persist) {
      try {
        localStorage.setItem(FONT_KEY, next);
      } catch (_) {}
    }
  }

  function initFont() {
    let fontId = "yahei";
    try {
      const stored = localStorage.getItem(FONT_KEY);
      if (stored === "default") fontId = "yahei";
      else if (FONT_PRESETS[stored]) fontId = stored;
    } catch (_) {}
    applyFont(fontId, false);
    document.querySelectorAll(".font-option").forEach((button) => {
      button.addEventListener("click", () => {
        applyFont(button.dataset.font);
        toast(`界面字体：${FONT_LABELS[app.fontId]}`);
      });
    });
  }

  function initTheme() {
    let stored = {};
    try {
      stored = JSON.parse(localStorage.getItem(THEME_KEY) || "{}");
    } catch (_) {
      stored = {};
    }
    applyTheme(stored.alpha ?? 76, stored.blur ?? 22, false);
    $("glassAlpha").addEventListener("input", (event) => {
      applyTheme(event.target.value, $("glassBlur").value);
    });
    $("glassBlur").addEventListener("input", (event) => {
      applyTheme($("glassAlpha").value, event.target.value);
    });
    document.querySelectorAll(".theme-preset").forEach((button) => {
      button.addEventListener("click", () => {
        applyTheme(button.dataset.alpha, button.dataset.blur);
        toast("主题已应用");
      });
    });
    $("resetThemeBtn").addEventListener("click", () => {
      applyTheme(76, 22);
      applyMaterial("ultra");
      applyFont("yahei");
      toast("已恢复默认主题");
    });
  }

  // ---------------------------------------------------------------- ReactBits 风格动效

  function initCardSpotlight() {
    const cards = Array.from(document.querySelectorAll(".card"));
    if (!cards.length) return;
    const proximity = 90;
    const smoothing = 0.3;
    const pointer = { x: -9999, y: -9999 };
    const states = cards.map((card) => ({ card, x: 0, y: 0, ready: false, strength: 0 }));

    document.addEventListener("pointermove", (event) => {
      pointer.x = event.clientX;
      pointer.y = event.clientY;
    }, { passive: true });
    document.addEventListener("pointerleave", () => {
      pointer.x = -9999;
      pointer.y = -9999;
    });
    window.addEventListener("blur", () => {
      pointer.x = -9999;
      pointer.y = -9999;
    });

    const frame = () => {
      for (const state of states) {
        const rect = state.card.getBoundingClientRect();
        if (!state.ready && rect.width > 0) {
          state.x = rect.width * 0.5;
          state.y = 0;
          state.ready = true;
        }
        if (!state.card.offsetParent || rect.width <= 0 || rect.height <= 0) {
          state.strength += (0 - state.strength) * smoothing;
        } else {
          const outsideX = Math.max(rect.left - pointer.x, 0, pointer.x - rect.right);
          const outsideY = Math.max(rect.top - pointer.y, 0, pointer.y - rect.bottom);
          const distance = Math.hypot(outsideX, outsideY);
          const target = distance <= proximity ? (1 - distance / proximity) : 0;
          if (target > 0) {
            const targetX = Math.min(rect.width, Math.max(0, pointer.x - rect.left));
            const targetY = Math.min(rect.height, Math.max(0, pointer.y - rect.top));
            state.x += (targetX - state.x) * smoothing;
            state.y += (targetY - state.y) * smoothing;
            state.strength += (target - state.strength) * smoothing;
          } else {
            // 鼠标移出感应范围后直接熄灭，不再把光晕移回顶部。
            state.strength = 0;
          }
        }
        state.card.style.setProperty("--spot-x", `${state.x.toFixed(1)}px`);
        state.card.style.setProperty("--spot-y", `${state.y.toFixed(1)}px`);
        state.card.style.setProperty("--spot-strength", state.strength.toFixed(3));
      }
      window.requestAnimationFrame(frame);
    };
    window.requestAnimationFrame(frame);
  }

  function initCardSpotlight() {
    const cards = Array.from(document.querySelectorAll(".card"));
    if (!cards.length) return;
    const proximity = 90;
    const smoothing = 0.3;
    const pointer = { x: -9999, y: -9999 };
    const states = cards.map((card) => ({ card, x: 0, y: 0, ready: false, strength: 0 }));

    document.addEventListener("pointermove", (event) => {
      pointer.x = event.clientX;
      pointer.y = event.clientY;
    }, { passive: true });
    document.addEventListener("pointerleave", () => {
      pointer.x = -9999;
      pointer.y = -9999;
    });
    window.addEventListener("blur", () => {
      pointer.x = -9999;
      pointer.y = -9999;
    });

    const frame = () => {
      for (const state of states) {
        const rect = state.card.getBoundingClientRect();
        if (!state.ready && rect.width > 0) {
          state.x = rect.width * 0.5;
          state.y = 0;
          state.ready = true;
        }
        if (!state.card.offsetParent || rect.width <= 0 || rect.height <= 0) {
          state.strength += (0 - state.strength) * smoothing;
        } else {
          const outsideX = Math.max(rect.left - pointer.x, 0, pointer.x - rect.right);
          const outsideY = Math.max(rect.top - pointer.y, 0, pointer.y - rect.bottom);
          const distance = Math.hypot(outsideX, outsideY);
          const target = distance <= proximity ? (1 - distance / proximity) : 0;
          if (target > 0) {
            const targetX = Math.min(rect.width, Math.max(0, pointer.x - rect.left));
            const targetY = Math.min(rect.height, Math.max(0, pointer.y - rect.top));
            state.x += (targetX - state.x) * smoothing;
            state.y += (targetY - state.y) * smoothing;
            state.strength += (target - state.strength) * smoothing;
          } else {
            // 鼠标移出感应范围后直接熄灭，不再把光晕移回顶部。
            state.strength = 0;
          }
        }
        state.card.style.setProperty("--spot-x", `${state.x.toFixed(1)}px`);
        state.card.style.setProperty("--spot-y", `${state.y.toFixed(1)}px`);
        state.card.style.setProperty("--spot-strength", state.strength.toFixed(3));
      }
      window.requestAnimationFrame(frame);
    };
    window.requestAnimationFrame(frame);
  }

  function initEffects() {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    const dock = $("dock");
    const items = Array.from(dock.querySelectorAll(".dock-item"));
    const dockStrength = () => ({
      none: [0, 0],
      verylow: [0.04, 0.5],
      low: [0.10, 1.5],
      medium: [0.18, 3],
      high: [0.27, 5],
      ultra: [0.36, 7],
    }[app.materialLevel] || [0.36, 7]);
    const resetDock = () => {
      items.forEach((item) => {
        item.style.setProperty("--scale", "1");
        item.style.setProperty("--lift", "0px");
      });
    };
    dock.addEventListener("pointermove", (event) => {
      const dockRect = dock.getBoundingClientRect();
      const strength = dockStrength();
      items.forEach((item) => {
        const center = dockRect.left + item.offsetLeft + item.offsetWidth / 2;
        const influence = Math.max(0, 1 - Math.abs(event.clientX - center) / 150);
        item.style.setProperty("--scale", (1 + influence * strength[0]).toFixed(3));
        item.style.setProperty("--lift", `${(influence * strength[1]).toFixed(1)}px`);
      });
    });
    dock.addEventListener("pointerleave", resetDock);
  }

  // ---------------------------------------------------------------- 模块切换

  function moveGooey(moduleId) {
    const nav = $("gooeyNav");
    if (nav) nav.dataset.active = moduleId;
  }

  function renderModule(state) {
    const moduleId = state.active_module || "zjy";
    const moduleName = state.module_name || (moduleId === "ulearning" ? "优学院" : "智慧职教");
    const changed = moduleId !== app.moduleId;
    app.moduleId = moduleId;
    document.body.classList.toggle("module-ulearning", moduleId === "ulearning");
    const nav = $("gooeyNav");
    nav.dataset.active = moduleId;
    nav.querySelectorAll(".module-btn").forEach((button) => {
      button.classList.toggle("active", button.dataset.module === moduleId);
      button.disabled = !!state.running || !!state.login_running;
    });
    $("moduleNote").textContent = `${moduleName} · 倍速 / 网页 / 账号 / 公告独立保存`;
    $("titlebarModule").textContent = moduleName;
    if ($("panel-updates").classList.contains("active")) {
      $("pageSub").textContent = `${moduleName} · 更新日志独立保存。`;
    }
    if ($("panel-account").classList.contains("active")) {
      $("pageSub").textContent = moduleId === "ulearning"
        ? "优学院账号密码保存在本机，启动时自动登录。"
        : "智慧职教 SSO 登录会话保存在本机，不保存密码。";
    }
    $("startUrlCode").textContent = String(state.start_url || "")
      .replace(/^https?:\/\//, "").replace(/\/$/, "");
    const source = String(state.announcement_source || state.announcement_file || "");
    const marker = source.split(/[\\/]webui[\\/]/);
    $("announcementSource").textContent = marker.length > 1
      ? `_internal/webui/${marker[1]}`
      : source || "_internal/webui/announcements.json";
    if (changed) moveGooey(moduleId, true);
  }

  async function switchModule(moduleId) {
    if (!app.accepted || !moduleId || moduleId === app.moduleId) return;
    if (app.state?.running || app.state?.login_running) {
      toast("请先停止浏览器或关闭登录窗口");
      return;
    }
    const buttons = document.querySelectorAll(".module-btn");
    buttons.forEach((button) => { button.disabled = true; });
    const result = await call("switch_module", moduleId);
    if (!result.ok) {
      toast(result.error || "切换模块失败");
      buttons.forEach((button) => { button.disabled = false; });
      return;
    }
    app.renderedRules = false;
    app.rulesDirty = false;
    app.rules = [];
    app.renderedAnnouncements = "";
    app.lastLoginError = "";
    app.umoocDirty = false;
    $("umoocPass").value = "";
    await refresh();
    toast(moduleId === "ulearning" ? "已切换到优学院" : "已切换到智慧职教");
  }

  function initModuleNav() {
    document.querySelectorAll(".module-btn").forEach((button) => {
      button.addEventListener("click", () => switchModule(button.dataset.module));
    });
    moveGooey("zjy", false);
  }

  // ---------------------------------------------------------------- 面板 / 状态

  function showPanel(name) {
    if (!app.accepted) return;
    closeSettingsMenu();
    document.querySelectorAll(".dock-item").forEach((button) => {
      button.classList.toggle("active", button.dataset.panel === name);
    });
    document.querySelectorAll(".panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `panel-${name}`);
    });
    const [title, defaultSub] = TITLES[name] || TITLES.dashboard;
    const sub = name === "account" && app.state?.active_module === "ulearning"
      ? "优学院账号密码保存在本机，启动时自动登录。"
      : defaultSub;
    $("pageTitle").textContent = title;
    $("pageSub").textContent = sub;
    const heading = $("pageTitle");
    heading.classList.remove("rb-blur-in");
    void heading.offsetWidth;
    heading.classList.add("rb-blur-in");
    if (name === "account") $("accountBadge").classList.remove("show");
    if (name === "updates") {
      localStorage.setItem(
        "seen_version",
        app.state?.announcements?.[0]?.version || app.state?.version || ""
      );
      $("updateDot").classList.remove("show");
    }
  }

  function setStatus(state) {
    const pill = $("statusPill");
    const text = $("statusText");
    pill.classList.remove("ok", "run", "warn");
    if (state.running) {
      pill.classList.add("run");
      text.textContent = state.stop_requested ? "正在停止…" : "运行中";
    } else if (state.active_module === "ulearning") {
      if (state.credentials_saved) {
        pill.classList.add("ok");
        text.textContent = "账号已保存";
      } else {
        pill.classList.add("warn");
        text.textContent = "未保存账号";
      }
    } else if (state.login_running) {
      pill.classList.add("warn");
      text.textContent = "登录中…";
    } else if (state.logged_in) {
      pill.classList.add("ok");
      text.textContent = "已就绪";
    } else {
      pill.classList.add("warn");
      text.textContent = "未登录";
    }
  }

  function renderAccount(state) {
    const isUmooc = state.active_module === "ulearning";
    const login = state.login || {};
    const ok = !!state.logged_in;
    const moduleName = state.module_name || "智慧职教";
    $("accountCard").hidden = isUmooc;
    $("loginLogCard").hidden = isUmooc;
    $("umoocCard").hidden = !isUmooc;

    if (isUmooc) {
      const saved = !!state.credentials_saved;
      $("umoocChip").textContent = saved ? "已保存" : "未保存";
      $("umoocChip").classList.toggle("ok", saved);
      $("umoocAvatar").classList.toggle("ok", saved);
      if (!app.umoocDirty && document.activeElement !== $("umoocUser")) {
        $("umoocUser").value = state.umooc_username || "";
      }
      $("umoocPass").placeholder = saved ? "已保存，留空则不修改" : "请输入优学院密码";
      $("umoocHint").textContent = saved
        ? "账号已保存。启动浏览器会打开优学院登录页并自动填写账号密码。"
        : "输入优学院账号和密码并保存，保存后即可启动浏览器。";
      $("statLogin").textContent = saved ? "已保存" : "未保存";
      $("accountBadge").classList.toggle("show", !saved);
      if ($("panel-account").classList.contains("active")) {
        $("pageSub").textContent = "优学院账号密码保存在本机，启动时自动登录。";
      }
      $("saveUmoocBtn").disabled = !!state.running;
      $("clearUmoocBtn").disabled = !!state.running;
      return;
    }

    $("accountBadge").classList.toggle("show", !ok);
    $("avatar").classList.toggle("ok", ok);
    $("avatar").textContent = ok ? "已" : "未";
    $("accountTitle").textContent = ok ? `已登录${moduleName}` : `尚未登录${moduleName}`;
    $("accountDesc").textContent = ok
      ? `${moduleName}账号会话已保存在本机浏览器配置里，启动时直接进入课程选择。`
      : `登录${moduleName}后会把账号会话保存在本机浏览器配置里，不保存密码。`;
    $("accountChip").textContent = ok ? "已登录" : "未登录";
    $("accountChip").classList.toggle("ok", ok);
    $("loginTime").textContent = login.time_text || "—";
    $("loginUrl").textContent = login.url || "—";
    $("loginCookies").textContent = login.cookies != null ? String(login.cookies) : "—";
    $("statLogin").textContent = ok ? "已登录" : "未登录";
    $("loginBtn").disabled = !!state.login_running || !!state.running;
    $("reloginBtn").disabled = !!state.login_running || !!state.running;
    $("loginChip").textContent = state.login_running ? "登录中" : ok ? "已登录" : "未登录";
    $("loginChip").classList.toggle("on", ok);
    if (state.login_running) {
      $("loginBtn").textContent = "等待登录…";
    } else {
      $("loginBtn").textContent = `打开${moduleName}登录`;
    }
    if (state.login_error && state.login_error !== app.lastLoginError) {
      app.lastLoginError = state.login_error;
      toast(state.login_error, 4200);
    }
  }

  function renderDashboard(state) {
    const running = !!state.running;
    const isUmooc = state.active_module === "ulearning";
    const ready = isUmooc ? !!state.credentials_saved : !!state.logged_in;
    $("startBtn").disabled = !ready || running || (!isUmooc && !!state.login_running);
    $("stopBtn").disabled = !running;
    $("statZoom").textContent = `${state.config?.default_zoom ?? 33}%`;
    $("statRate").textContent = `${Number(state.config?.rate ?? 3.65).toFixed(2)}×`;
    $("heroRate").textContent = `${Number(state.config?.rate ?? 3.65).toFixed(2)}×`;
    $("heroZoom").textContent = `${state.config?.default_zoom ?? 33}%`;
    $("statExt").textContent = String((state.extensions || []).filter((ext) => ext.enabled).length);
    $("runStateChip").textContent = running ? "运行中" : "待命";
    $("runStateChip").classList.toggle("on", running);
    if (!ready) {
      $("heroHint").textContent = isUmooc
        ? "请先到「账号」输入并保存优学院账号密码，保存后即可启动浏览器。"
        : `请先到「账号」完成${state.module_name || "智慧职教"}登录，登录成功后即可启动浏览器。`;
    } else if (!isUmooc && state.login_running) {
      $("heroHint").textContent = "登录窗口已打开，请完成登录；成功后启动按钮会启用。";
    } else if (running) {
      $("heroHint").textContent = "自动化浏览器正在运行；需要停止时点右侧「停止」。";
    } else if (isUmooc) {
      $("heroHint").textContent = "账号已保存。启动后自动登录优学院，然后按提示选择课程和专题。";
    } else {
      $("heroHint").textContent = "已登录，可以启动浏览器。请在弹出的浏览器里选择课程。";
    }
  }

  function renderLogs(state) {
    const log = $("runLog");
    const nearBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 40;
    const text = (state.logs || []).join("\n") || "等待启动…";
    if (log.textContent !== text) log.textContent = text;
    if (nearBottom) log.scrollTop = log.scrollHeight;

    const loginLog = $("loginLog");
    const loginNearBottom = loginLog.scrollTop + loginLog.clientHeight >= loginLog.scrollHeight - 40;
    const loginText = (state.login_logs || []).join("\n") || "尚未打开登录窗口。";
    if (loginLog.textContent !== loginText) loginLog.textContent = loginText;
    if (loginNearBottom) loginLog.scrollTop = loginLog.scrollHeight;
  }

  function renderConfig(state) {
    const config = state.config || {};
    const map = [
      ["cfgRate", Number(config.rate ?? 3.65).toFixed(2)],
      ["cfgZoom", String(config.default_zoom ?? 33)],
      ["cfgNonVideo", String(config.non_video_wait ?? 5)],
      ["cfgPostDelay", String(config.post_video_delay ?? 2)],
      ["cfgStartUrl", String(config.start_url || state.start_url || "")],
      ["cfgLoginUrl", String(config.login_url || state.login_url || "")],
    ];
    for (const [id, value] of map) {
      const input = $(id);
      if (document.activeElement !== input && input.value !== value) input.value = value;
    }
  }

  function rulesSignature(rules) {
    return JSON.stringify(rules);
  }

  function renderRules(rules, force = false) {
    if (!force && app.rulesDirty) return;
    if (!force && app.renderedRules && rulesSignature(app.rules) === rulesSignature(rules)) return;
    app.rules = rules.map((rule) => ({
      match: rule.match || "",
      zoom: Number(rule.zoom ?? 100),
    }));
    const list = $("ruleList");
    list.innerHTML = "";
    app.rules.forEach((rule, index) => {
      const row = document.createElement("div");
      row.className = "rule-row";
      row.innerHTML = `
        <input class="match-input" value="${escapeHtml(rule.match)}" placeholder="例如 login / spoccourseIndex / study">
        <input class="round-input zoom-input" type="number" min="10" max="200" step="5" value="${rule.zoom}">
        <div class="rule-actions">
          <button class="icon-btn up" title="上移" aria-label="上移"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 14 6-6 6 6"/></svg></button>
          <button class="icon-btn down" title="下移" aria-label="下移"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 10 6 6 6-6"/></svg></button>
          <button class="icon-btn danger del" title="删除" aria-label="删除"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
        </div>`;
      row.querySelector(".match-input").addEventListener("input", (event) => {
        app.rules[index].match = event.target.value;
        app.rulesDirty = true;
      });
      row.querySelector(".zoom-input").addEventListener("input", (event) => {
        app.rules[index].zoom = Number(event.target.value);
        app.rulesDirty = true;
      });
      row.querySelector(".up").addEventListener("click", () => moveRule(index, -1));
      row.querySelector(".down").addEventListener("click", () => moveRule(index, 1));
      row.querySelector(".del").addEventListener("click", () => removeRule(index));
      list.appendChild(row);
    });
    app.renderedRules = true;
  }

  function moveRule(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= app.rules.length) return;
    [app.rules[index], app.rules[target]] = [app.rules[target], app.rules[index]];
    app.rulesDirty = true;
    renderRules(app.rules, true);
  }

  function removeRule(index) {
    app.rules.splice(index, 1);
    app.rulesDirty = true;
    renderRules(app.rules, true);
  }

  function renderExtensions(list) {
    const signature = rulesSignature(list || []);
    if (signature === app.renderedExtensions) return;
    app.renderedExtensions = signature;
    const box = $("extList");
    box.innerHTML = "";
    if (!list || !list.length) {
      box.innerHTML = '<p class="hint">还没有加载任何扩展。</p>';
      return;
    }
    for (const ext of list) {
      const item = document.createElement("div");
      item.className = "ext-item";
      item.innerHTML = `
        <div class="ext-icon"></div>
        <div class="ext-main">
          <strong>${escapeHtml(ext.name)}${ext.bundled ? '<span class="ext-tag">内置</span>' : ""}</strong>
          <span>v${escapeHtml(ext.version || "—")} · ${ext.bundled ? "SpeedPilot 内置扩展" : "本地安装"}</span>
        </div>
        <div class="switch ${ext.enabled ? "on" : ""}" title="启用 / 禁用"></div>
        ${ext.bundled ? "" : '<button class="icon-btn danger ext-del" title="删除" aria-label="删除"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>'}`;
      const iconBox = item.querySelector(".ext-icon");
      if (ext.icon_url) {
        const img = document.createElement("img");
        img.src = ext.icon_url;
        img.alt = "";
        img.loading = "lazy";
        img.onerror = () => {
          iconBox.classList.remove("has-icon");
          iconBox.textContent = ext.bundled ? "S" : "E";
        };
        iconBox.classList.add("has-icon");
        iconBox.appendChild(img);
      } else {
        iconBox.textContent = ext.bundled ? "S" : "E";
      }
      item.querySelector(".switch").addEventListener("click", async () => {
        const result = await call("toggle_extension", ext.id, !ext.enabled);
        if (!result.ok) toast(result.error || "操作失败");
        await refresh();
      });
      const deleteButton = item.querySelector(".ext-del");
      if (deleteButton) {
        deleteButton.addEventListener("click", async () => {
          if (!confirm(`删除扩展「${ext.name}」？`)) return;
          const result = await call("remove_extension", ext.id);
          if (!result.ok) toast(result.error || "删除失败");
          await refresh();
        });
      }
      box.appendChild(item);
    }
  }

  function renderLogo(state) {
    const version = String(state.logo_version || "");
    if (version === app.logoVersion && version !== "") return;
    app.logoVersion = version;
    $("brandLogo").src = `/api/logo?v=${encodeURIComponent(version || Date.now())}`;
  }

  function renderAnnouncements(list) {
    const error = app.state?.announcement_error || "";
    $("announcementError").textContent = error;
    const signature = JSON.stringify(list || []);
    if (signature === app.renderedAnnouncements) return;
    app.renderedAnnouncements = signature;
    const box = $("announcements");
    box.innerHTML = "";
    if (!list || !list.length) {
      box.innerHTML = '<p class="hint">公告文件没有内容。</p>';
      return;
    }
    for (const item of list) {
      const block = document.createElement("div");
      block.className = "announce";
      block.innerHTML = `<h4>v${escapeHtml(item.version)}<span>${escapeHtml(item.date || "")}</span></h4>
        <ul>${(item.notes || []).map((note) => `<li>${escapeHtml(note)}</li>`).join("")}</ul>`;
      box.appendChild(block);
    }
    const seen = localStorage.getItem("seen_version") || "";
    const latest = list[0]?.version || "";
    $("updateDot").classList.toggle("show", latest !== "" && seen !== latest);
  }

  async function refresh() {
    if (!app.ready) return;
    if (app.polling) return;
    app.polling = true;
    try {
      const state = await call("get_state");
      if (!state || state.ok === false) {
        const node = $("statusText");
        if (node) node.textContent = state && state.error ? state.error : "后台未返回状态";
        return;
      }
      app.state = state;
      $("version").textContent = state.version || "2.3.1";
      $("settingsVersion").textContent = `v${state.version || "2.3.1"}`;
      $("aboutVersion").textContent = `v${state.version || "2.3.1"}`;
      $("aboutProgramVersion").textContent = state.version || "2.3.1";
      if (!app.accepted) renderDisclaimer(state);
      renderModule(state);
      setStatus(state);
      renderDashboard(state);
      renderAccount(state);
      renderLogs(state);
      renderConfig(state);
      renderLogo(state);
      if (!app.renderedRules) renderRules(state.zoom_rules || DEFAULT_RULES);
      renderExtensions(state.extensions || []);
      renderAnnouncements(state.announcements || []);
    } finally {
      app.polling = false;
    }
  }

  async function start() {
    if (!app.accepted) return;
    const result = await call("start");
    if (!result.ok) {
      toast(result.error || "启动失败");
      return;
    }
    toast(app.state?.active_module === "ulearning"
      ? "浏览器已启动，正在自动登录优学院…"
      : "浏览器已启动，请选择课程");
    await refresh();
  }

  async function stop() {
    const result = await call("stop");
    if (!result.ok) {
      toast(result.error || "当前没有运行");
      return;
    }
    toast("正在停止…");
    await refresh();
  }

  async function saveUmoocAccount() {
    const username = String($("umoocUser").value || "").trim();
    const password = String($("umoocPass").value || "");
    if (!username) {
      toast("请输入优学院账号");
      return;
    }
    const result = await call("save_umooc_account", username, password);
    if (!result.ok) {
      toast(result.error || "保存失败");
      return;
    }
    $("umoocPass").value = "";
    app.umoocDirty = false;
    toast("优学院账号已保存，可以启动浏览器");
    await refresh();
  }

  async function clearUmoocAccount() {
    const result = await call("clear_umooc_account");
    if (!result.ok) {
      toast(result.error || "清除失败");
      return;
    }
    app.umoocDirty = false;
    $("umoocUser").value = "";
    $("umoocPass").value = "";
    toast("已清除优学院账号");
    await refresh();
  }

  async function login() {
    if (!app.accepted) return;
    const result = await call("login");
    if (!result.ok) {
      toast(result.error || "无法打开登录窗口");
      return;
    }
    showPanel("account");
    toast("登录窗口已打开，请完成登录");
    await refresh();
  }

  async function saveConfig() {
    const result = await call("save_config", {
      rate: Number($("cfgRate").value),
      default_zoom: Number($("cfgZoom").value),
      non_video_wait: Number($("cfgNonVideo").value),
      post_video_delay: Number($("cfgPostDelay").value),
      start_url: String($("cfgStartUrl").value || "").trim(),
      login_url: String($("cfgLoginUrl").value || "").trim(),
    });
    if (!result.ok) {
      toast(result.error || "保存失败");
      return;
    }
    toast("运行参数已保存");
    await refresh();
  }

  async function saveRules() {
    const rules = app.rules
      .map((rule) => ({
        match: String(rule.match || "").trim(),
        zoom: Number(rule.zoom || 100),
      }))
      .filter((rule) => rule.match);
    const result = await call("save_zoom_rules", rules);
    if (!result.ok) {
      toast(result.error || "保存失败");
      return;
    }
    app.rulesDirty = false;
    toast("网址缩放规则已保存");
    await refresh();
  }

  function resetRules() {
    app.rules = DEFAULT_RULES.map((rule) => ({ ...rule }));
    app.rulesDirty = true;
    renderRules(app.rules, true);
    toast("已恢复默认规则，记得保存");
  }

  async function installExtension(event) {
    const file = event.target.files && event.target.files[0];
    event.target.value = "";
    if (!file) return;
    toast("正在读取扩展包…");
    const reader = new FileReader();
    reader.onload = async () => {
      const result = await call("install_extension", file.name, String(reader.result || ""));
      if (!result.ok) {
        toast(result.error || "安装失败");
        return;
      }
      toast(`已安装扩展：${result.name || file.name}`);
      app.renderedExtensions = "";
      await refresh();
    };
    reader.onerror = () => toast("读取文件失败");
    reader.readAsDataURL(file);
  }

  function renderUpdate(result) {
    const banner = $("updateBanner");
    if (!banner) return;
    if (!result || !result.has_update) {
      app.update = null;
      banner.hidden = true;
      return;
    }
    app.update = result;
    $("updateTitle").textContent = `发现新版本 v${result.latest}`;
    $("updateDesc").textContent = result.frozen === false
      ? "源码运行模式不支持自动更新，请使用发布包。"
      : `当前 v${result.current}。更新包来自 GitHub Releases，安装后自动重启，data 目录会保留。`;
    $("installUpdateBtn").disabled = result.frozen === false;
    banner.hidden = false;
  }

  async function checkUpdate(silent = false) {
    const result = await call("check_update");
    if (!result || !result.ok) {
      if (!silent) showGithubFallback(result?.error || "无法连接 GitHub");
      return;
    }
    renderUpdate(result);
    if (result.has_update) {
      toast(`发现新版本 v${result.latest}，可在更新公告中安装`);
      $("updateDot").classList.add("show");
    } else if (!silent) {
      toast(result.message || "当前已是最新版本");
    }
  }

  function showGithubFallback(detail = "") {
    $("githubDetail").textContent = detail ? `错误信息：${detail}` : "";
    $("githubModal").classList.add("show");
    $("githubModal").setAttribute("aria-hidden", "false");
  }

  function hideGithubFallback() {
    $("githubModal").classList.remove("show");
    $("githubModal").setAttribute("aria-hidden", "true");
  }

  async function openGithub() {
    const result = await call("open_github");
    if (!result || !result.ok) toast(result?.error || "无法打开浏览器");
  }

  async function installUpdate() {
    if (!app.update) {
      toast("请先检查更新");
      return;
    }
    const button = $("installUpdateBtn");
    button.disabled = true;
    button.textContent = "正在下载…";
    toast("正在从 GitHub 下载更新，请勿关闭程序");
    const result = await call("install_update");
    if (!result || !result.ok) {
      button.disabled = false;
      button.textContent = "下载并安装";
      if (result && result.fallback === false) {
        toast(result.error || "更新失败");
      } else {
        showGithubFallback(result?.error || "无法连接 GitHub");
      }
      return;
    }
    button.textContent = "即将重启…";
    toast("更新已就绪，程序即将重启");
    window.setTimeout(() => call("quit"), 1200);
  }

  function showAbout() {
    closeSettingsMenu();
    $("aboutModal").classList.add("show");
    $("aboutModal").setAttribute("aria-hidden", "false");
  }

  function hideAbout() {
    $("aboutModal").classList.remove("show");
    $("aboutModal").setAttribute("aria-hidden", "true");
  }

  function initWindowChrome() {
    const min = $("winMin");
    const max = $("winMax");
    const close = $("winClose");
    const drag = document.querySelector(".titlebar-drag");
    const toggleMax = async () => {
      const result = await call("window_toggle_max");
      if (!result || !result.ok) return;
      document.body.classList.toggle("is-maximized", !!result.maximized);
      if (max) {
        const label = result.maximized ? "还原" : "最大化";
        max.title = label;
        max.setAttribute("aria-label", label);
      }
    };
    if (min) min.addEventListener("click", () => call("window_minimize"));
    if (max) max.addEventListener("click", toggleMax);
    if (close) close.addEventListener("click", () => call("window_close"));
    if (drag) drag.addEventListener("dblclick", toggleMax);
  }

  function bind() {
    document.querySelectorAll(".dock-item").forEach((button) => {
      button.addEventListener("click", () => showPanel(button.dataset.panel));
    });
    $("aboutBtn").addEventListener("click", showAbout);
    $("aboutClose").addEventListener("click", hideAbout);
    $("aboutOk").addEventListener("click", hideAbout);
    $("aboutModal").addEventListener("click", (event) => {
      if (event.target === $("aboutModal")) hideAbout();
    });
    $("settingsBtn").addEventListener("click", (event) => {
      event.stopPropagation();
      const menu = $("settingsMenu");
      const show = !menu.classList.contains("show");
      menu.classList.toggle("show", show);
      $("settingsBtn").setAttribute("aria-expanded", show ? "true" : "false");
    });
    $("settingsMenu").addEventListener("click", (event) => event.stopPropagation());
    document.querySelectorAll("[data-settings-panel]").forEach((button) => {
      button.addEventListener("click", () => {
        closeSettingsMenu();
        showPanel(button.dataset.settingsPanel);
      });
    });
    document.addEventListener("click", (event) => {
      if (!$("settingsWrap").contains(event.target)) closeSettingsMenu();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeSettingsMenu();
        hideAbout();
        hideGithubFallback();
      }
    });
    $("startBtn").addEventListener("click", start);
    $("stopBtn").addEventListener("click", stop);
    $("loginBtn").addEventListener("click", login);
    $("reloginBtn").addEventListener("click", login);
    $("saveUmoocBtn").addEventListener("click", saveUmoocAccount);
    $("clearUmoocBtn").addEventListener("click", clearUmoocAccount);
    $("umoocUser").addEventListener("input", () => { app.umoocDirty = true; });
    $("umoocPass").addEventListener("input", () => { app.umoocDirty = true; });
    $("goLoginBtn").addEventListener("click", () => showPanel("account"));
    $("saveConfigBtn").addEventListener("click", saveConfig);
    $("addRuleBtn").addEventListener("click", () => {
      app.rules.push({ match: "", zoom: 100 });
      app.rulesDirty = true;
      renderRules(app.rules, true);
    });
    $("saveRulesBtn").addEventListener("click", saveRules);
    $("resetRulesBtn").addEventListener("click", resetRules);
    $("installExtBtn").addEventListener("click", () => $("extFile").click());
    $("extFile").addEventListener("change", installExtension);
    $("checkUpdateBtn").addEventListener("click", () => checkUpdate());
    $("installUpdateBtn").addEventListener("click", installUpdate);
    $("githubOpenBtn").addEventListener("click", openGithub);
    $("githubCloseBtn").addEventListener("click", hideGithubFallback);
    $("githubModal").addEventListener("click", (event) => {
      if (event.target === $("githubModal")) hideGithubFallback();
    });
    $("openDataBtn").addEventListener("click", async () => {
      closeSettingsMenu();
      const result = await call("open_data_dir");
      if (!result.ok) toast(result.error || "无法打开目录");
    });
  }

  function closeSettingsMenu() {
    const menu = $("settingsMenu");
    if (!menu) return;
    menu.classList.remove("show");
    $("settingsBtn").setAttribute("aria-expanded", "false");
  }

  function startPolling() {
    if (app.ready) return;
    app.ready = true;
    refresh();
    window.setInterval(refresh, 1000);
  }

  window.addEventListener("error", (event) => {
    const node = $("statusText");
    if (node) node.textContent = "JS错误：" + (event.message || event.error || "");
  });
  window.addEventListener("DOMContentLoaded", () => {
    bind();
    initTheme();
    initMaterial();
    initFont();
    initModuleNav();
    initMode();
    initDisclaimer();
    initWindowChrome();
    startPolling();
  });
})();




