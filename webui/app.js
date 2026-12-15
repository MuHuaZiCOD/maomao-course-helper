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
    dashboard: ["概览", "登录后启动浏览器。"],
    account: ["账号", "账号按模块独立保存；优学院使用账号密码自动登录。"],
    theme: ["主题", "调整深色模式与界面质感。"],
    zoom: ["网址缩放", "按网址包含文字匹配对应的浏览器缩放。"],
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
  // 组件动效 5 档：无 / 低 / 中 / 高 / 完整
  const MATERIAL_LEVELS = ["none", "low", "medium", "high", "full"];
  const MATERIAL_LABELS = { none: "无", low: "低", medium: "中", high: "高", full: "完整" };
  // 旧存储值迁移：verylow -> low，ultra -> full
  const MATERIAL_ALIASES = { verylow: "low", ultra: "full" };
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
    materialLevel: "full",
    fontId: "yahei",
    toastTimer: 0,
    update: null,
    modeTransition: null,
    accepted: false,
    disclaimerLoaded: false,
    disclaimerReady: false,
    disclaimerTimer: 0,
    updateNoticeShown: false,
    updateNoticeOpen: false,
    pendingUpdateCheck: false,
    silentCheckTimer: 0,
    forceUpdateDot: false,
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
    ai_ext_activate: "/api/ai_ext_activate",
    ai_ext_add: "/api/ai_ext_add",
    ai_ext_save: "/api/ai_ext_save",
    ai_ext_remove: "/api/ai_ext_remove",
    ai_ext_status: "/api/ai_ext_status",
    ai_ext_open: "/api/ai_ext_open",
    remove_extension: "/api/remove_ext",
    install_extension: "/api/install_ext",
    open_data_dir: "/api/open_data",
    check_update: "/api/check_update",
    install_update: "/api/install_update",
    open_github: "/api/open_github",
    get_disclaimer: "/api/disclaimer",
    accept_disclaimer: "/api/accept_disclaimer",
    accept_update_notice: "/api/accept_update_notice",
    accept_announcements: "/api/accept_announcements",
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
      else if (method === "toggle_extension") body = { id: args[0], module: args[1], enabled: args[2] };
      else if (method === "ai_ext_activate") body = { key: args[0] };
      else if (method === "ai_ext_save") body = args[0] || {};
      else if (method === "ai_ext_remove") body = { id: args[0] };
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

  function swapText(node, value) {
    if (!node) return;
    const text = String(value ?? "");
    if (node.textContent === text) return;
    node.textContent = text;
    if (app.materialLevel === "none" || reducedMotion()) return;
    node.classList.remove("text-swap");
    void node.offsetWidth;
    node.classList.add("text-swap");
  }

  function toast(message, timeout = 2800) {
    const box = $("toast");
    const shown = box.classList.contains("show");
    $("toastText").textContent = message;
    if (!shown) {
      void box.offsetWidth;
      box.classList.add("show");
    } else if (app.materialLevel !== "none" && !reducedMotion() && typeof box.animate === "function") {
      // 已显示时用 WAAPI 重播一次上滑淡入：连续切换/同文案也能看到过渡
      box.getAnimations().forEach((anim) => anim.cancel());
      box.animate(
        [
          { opacity: 0, transform: "translate(-50%, 6px)" },
          { opacity: 1, transform: "translate(-50%, 0)" },
        ],
        { duration: 200, easing: "cubic-bezier(.22, .61, .36, 1)" }
      );
    }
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
    window.setTimeout(() => {
      if (maybeShowUpdateNotice()) {
        app.pendingUpdateCheck = true;
      } else {
        scheduleSilentUpdateCheck();
      }
    }, 220);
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

  // ---------------------------------------------------------------- 更新公告弹窗

  function updateNoticeItem(state) {
    if (state && state.current_announcement) return state.current_announcement;
    const list = (state && state.announcements) || [];
    const version = String(state?.version || "").trim().toLowerCase().replace(/^v/, "");
    return list.find((item) =>
      String(item.version || "").trim().toLowerCase().replace(/^v/, "") === version
    ) || list[0] || null;
  }

  function renderUpdateNotice(item, versionText) {
    const version = String(item?.version || versionText || "2.4.0");
    $("updateNoticeVersion").textContent = `猫猫网课助手 v${version}`;
    $("updateNoticeTitle").textContent = `已更新到 v${version}`;
    const date = String(item?.date || "").trim();
    $("updateNoticeMeta").textContent = date ? `本次更新内容 · ${date}` : "本次更新内容";
    const body = $("updateNoticeBody");
    body.innerHTML = "";
    const notes = Array.isArray(item?.notes) ? item.notes : [];
    if (!notes.length) {
      const empty = document.createElement("p");
      empty.className = "hint";
      empty.textContent = "本次更新暂无详细说明。";
      body.appendChild(empty);
      return;
    }
    const list = document.createElement("ul");
    for (const note of notes) {
      const li = document.createElement("li");
      li.textContent = String(note);
      list.appendChild(li);
    }
    body.appendChild(list);
  }

  function showUpdateNotice(item, versionText) {
    if (app.updateNoticeOpen) return true;
    app.updateNoticeOpen = true;
    app.updateNoticeShown = true;
    renderUpdateNotice(item, versionText);
    lockApplication(true);
    $("updateNoticeModal").classList.add("show");
    $("updateNoticeModal").setAttribute("aria-hidden", "false");
    window.setTimeout(() => {
      if (app.updateNoticeOpen) $("updateNoticeOk").focus();
    }, 120);
    return true;
  }

  function maybeShowUpdateNotice() {
    if (!app.accepted || app.updateNoticeShown || app.updateNoticeOpen) return false;
    const state = app.state;
    if (!state || !state.show_update_notice) return false;
    if ($("disclaimerModal").classList.contains("show")) return false;
    const item = updateNoticeItem(state);
    if (!item) return false;
    return showUpdateNotice(item, state.version);
  }

  function dismissUpdateNotice() {
    if (!app.updateNoticeOpen) return;
    app.updateNoticeOpen = false;
    $("updateNoticeModal").classList.remove("show");
    $("updateNoticeModal").setAttribute("aria-hidden", "true");
    lockApplication(false);
    if (app.state) {
      app.state.show_update_notice = false;
      if (app.state.update_state) app.state.update_state.last_seen_version = app.state.version || "";
    }
    call("accept_update_notice").then((result) => {
      if (!result || !result.ok) return;
      if (app.state && typeof result.update_dot === "boolean") app.state.update_dot = result.update_dot;
      refresh();
    });
    if (app.pendingUpdateCheck) {
      app.pendingUpdateCheck = false;
      scheduleSilentUpdateCheck();
    }
  }

  function scheduleSilentUpdateCheck() {
    window.clearTimeout(app.silentCheckTimer);
    app.silentCheckTimer = window.setTimeout(() => checkUpdate(true), 1200);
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

  /* 颜色以触发按钮为中心扩散到整页；不支持 View Transitions 时退回直接切换 */
  function applyModeWithReveal(dark, origin) {
    const target = dark ? "dark" : "light";
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (app.materialLevel === "none" || reduced
        || typeof document.startViewTransition !== "function" || app.modeTransition) {
      applyMode(target);
      return;
    }
    const rect = origin && origin.getBoundingClientRect ? origin.getBoundingClientRect() : null;
    const x = rect ? rect.left + rect.width / 2 : window.innerWidth / 2;
    const y = rect ? rect.top + rect.height / 2 : window.innerHeight / 2;
    const radius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y)
    );
    const duration = { low: 280, medium: 380, high: 470, full: 560 }[app.materialLevel] || 470;
    try {
      const transition = document.startViewTransition(() => applyMode(target));
      app.modeTransition = transition;
      transition.ready.then(() => {
        document.documentElement.animate(
          { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
          { duration, easing: "cubic-bezier(.22, .61, .36, 1)", pseudoElement: "::view-transition-new(root)" }
        );
      }).catch(() => {});
      transition.finished.finally(() => { app.modeTransition = null; });
    } catch (_) {
      app.modeTransition = null;
      applyMode(target);
    }
  }

  function initMode() {
    let mode = localStorage.getItem(MODE_KEY);
    if (mode !== "light" && mode !== "dark") {
      mode = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    applyMode(mode, false);
    const toggle = (event) => {
      const origin = event && event.currentTarget ? event.currentTarget : $("modeToggle");
      applyModeWithReveal(!document.body.classList.contains("dark"), origin);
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

  function normalizeMaterial(level) {
    const key = MATERIAL_ALIASES[level] || level;
    return MATERIAL_LEVELS.includes(key) ? key : "full";
  }

  function applyMaterial(level, persist = true) {
    const next = normalizeMaterial(level);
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
    let level = "full";
    try {
      level = normalizeMaterial(localStorage.getItem(MATERIAL_KEY));
    } catch (_) {}
    applyMaterial(level, false);
    document.querySelectorAll(".material-option").forEach((button) => {
      button.addEventListener("click", () => {
        applyMaterial(button.dataset.material);
        toast(`组件动效：${MATERIAL_LABELS[app.materialLevel]}`);
      });
    });
  }

  function applyFont(fontId, persist = true) {
    const key = fontId === "default" ? "yahei" : fontId;
    const next = FONT_PRESETS[key] ? key : "yahei";
    app.fontId = next;
    document.documentElement.style.setProperty("--font", FONT_PRESETS[next]);
    window.requestAnimationFrame(refreshSelectionIndicators);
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
      applyMaterial("full");
      applyFont("yahei");
      toast("已恢复默认主题");
    });
  }

  // ---------------------------------------------------------------- 模块切换

  function placeIndicator(indicator, target) {
    if (!indicator || !target) return;
    indicator.style.width = `${target.offsetWidth}px`;
    indicator.style.height = `${target.offsetHeight}px`;
    indicator.style.transform = `translate(${target.offsetLeft}px, ${target.offsetTop}px)`;
  }

  /* Dock 与模块切换的选中块都对齐到当前选中项，切换时靠 CSS 过渡滑过去 */
  function refreshSelectionIndicators() {
    const dock = $("dock");
    const dockIndicator = $("dockIndicator");
    if (dockIndicator) {
      const active = dock ? dock.querySelector(".dock-item.active") : null;
      if (active) {
        placeIndicator(dockIndicator, active);
        dockIndicator.style.opacity = "1";
      } else {
        dockIndicator.style.opacity = "0";
      }
    }
    const nav = $("gooeyNav");
    const moduleIndicator = $("moduleIndicator");
    if (moduleIndicator) {
      const active = nav ? nav.querySelector(".module-btn.active") : null;
      if (active) placeIndicator(moduleIndicator, active);
    }
  }

  /* 首帧先无动画就位，避免出现“从 0 宽度长出来”的抖动 */
  function primeSelectionIndicators() {
    const nodes = [$("dockIndicator"), $("moduleIndicator")].filter(Boolean);
    nodes.forEach((node) => { node.style.transition = "none"; });
    refreshSelectionIndicators();
    void document.body.offsetWidth;
    nodes.forEach((node) => { node.style.transition = ""; });
  }

  function moveGooey(moduleId) {
    const nav = $("gooeyNav");
    if (nav) nav.dataset.active = moduleId;
    refreshSelectionIndicators();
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
    swapText($("titlebarModule"), moduleName);
    if ($("panel-account").classList.contains("active")) {
      $("pageSub").textContent = moduleId === "ulearning"
        ? "优学院账号密码保存在本机，启动时自动登录。"
        : "智慧职教 SSO 登录会话保存在本机，不保存密码。";
    }
    $("startUrlCode").textContent = String(state.start_url || "")
      .replace(/^https?:\/\//, "").replace(/\/$/, "");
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
    refreshSelectionIndicators();
    const [title, defaultSub] = TITLES[name] || TITLES.dashboard;
    const sub = name === "account" && app.state?.active_module === "ulearning"
      ? "优学院账号密码保存在本机，启动时自动登录。"
      : defaultSub;
    $("pageTitle").textContent = title;
    $("pageSub").textContent = sub;
    const heading = $("pageTitle");
    heading.classList.remove("heading-in");
    void heading.offsetWidth;
    heading.classList.add("heading-in");
    document.querySelectorAll("[data-settings-panel]").forEach((button) => {
      button.classList.toggle("is-current", button.dataset.settingsPanel === name);
    });
    if (name === "account") $("accountBadge").classList.remove("show");
    if (name === "updates") {
      app.forceUpdateDot = false;
      $("updateDot").classList.remove("show");
      if (app.state) app.state.update_dot = false;
      call("accept_announcements").then((result) => {
        if (result && result.ok && app.state) app.state.update_dot = false;
      });
    }
  }

  function setStatus(state) {
    const pill = $("statusPill");
    const text = $("statusText");
    pill.classList.remove("ok", "run", "warn");
    if (state.running) {
      pill.classList.add("run");
      swapText(text, state.stop_requested ? "正在停止…" : "运行中");
    } else if (state.active_module === "ulearning") {
      if (state.credentials_saved) {
        pill.classList.add("ok");
        swapText(text, "账号已保存");
      } else {
        pill.classList.add("warn");
        swapText(text, "未保存账号");
      }
    } else if (state.login_running) {
      pill.classList.add("warn");
      swapText(text, "登录中…");
    } else if (state.logged_in) {
      pill.classList.add("ok");
      swapText(text, "已就绪");
    } else {
      pill.classList.add("warn");
      swapText(text, "未登录");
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
    const activeModule = state.active_module || "zjy";
    $("statExt").textContent = String((state.extensions || [])
      .filter((ext) => ext.enabled && ext.enabled[activeModule]).length);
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
      ["cfgNonVideo", String(config.non_video_wait ?? 3)],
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
        <input class="match-input" type="text" value="${escapeHtml(rule.match)}" placeholder="例如 login / spoccourseIndex / study">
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

  // ---------------------------------------------------------------- 扩展窗口

  const EXT_TITLES = { home: "扩展", browser: "浏览器扩展", ai: "AI 扩展", aiEditor: "自定义模型" };
  const EXT_PARENT = { browser: "home", ai: "home", aiEditor: "ai" };
  let extViewName = "home";
  let extRevealSeq = 0;
  let keyModalMode = "unlock";

  function reducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  /* 不规则波浪圆的 SVG path：半径随角度被三组正弦扰动，随时间缓慢旋转 */
  function blobPath(cx, cy, radius, seed, wobble, points = 96) {
    const parts = [];
    for (let i = 0; i <= points; i++) {
      const angle = (i / points) * Math.PI * 2;
      const wob = 1 + wobble * (
        Math.sin(angle * 3 + seed * 1.7) * 0.42 +
        Math.sin(angle * 5 - seed * 0.9) * 0.28 +
        Math.sin(angle * 7 + seed * 2.3) * 0.16 +
        Math.sin(angle * 2 + seed * 3.1) * 0.14
      );
      const r = Math.max(0, radius * wob);
      const x = cx + Math.cos(angle) * r;
      const y = cy + Math.sin(angle) * r;
      parts.push(`${i === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`);
    }
    parts.push("Z");
    return parts.join(" ");
  }

  /* 波浪不规则圆从按钮扩散覆盖整个窗口 → 窗口放大/缩小并切换视图 → 淡出遮罩，露出下一级组件 */
  function waveReveal(container, origin, swap, onReveal) {
    const layer = $("extReveal");
    const seq = ++extRevealSeq;
    if (!layer || !container || app.materialLevel === "none" || reducedMotion()) {
      swap();
      if (onReveal) onReveal();
      return;
    }
    const rect = container.getBoundingClientRect();
    const cx = origin ? origin.x - rect.left : rect.width / 2;
    const cy = origin ? origin.y - rect.top : rect.height / 2;
    const maxRadius = Math.hypot(Math.max(cx, rect.width - cx), Math.max(cy, rect.height - cy)) + 28;
    const duration = { low: 240, medium: 320, high: 380, full: 440 }[app.materialLevel] || 380;
    const resizeWait = ({ low: 110, medium: 160, high: 200, full: 240 }[app.materialLevel] ?? 200) + 30;
    const seed = Math.random() * 10;
    let started = 0;
    layer.style.transition = "none";
    layer.style.opacity = "1";
    layer.style.clipPath = `path("${blobPath(cx, cy, 0, seed, 0)}")`;

    const frame = (now) => {
      if (seq !== extRevealSeq) return;
      if (!started) started = now;
      const t = Math.min(1, (now - started) / duration);
      const eased = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      const radius = maxRadius * Math.min(1.07, eased);
      const wobble = 0.2 * (1 - t * 0.45);
      layer.style.clipPath = `path("${blobPath(cx, cy, radius, seed + t * 4.2, wobble)}")`;
      if (t < 1) {
        window.requestAnimationFrame(frame);
        return;
      }
      // 完全遮住后取消裁剪（整层覆盖），再切换视图让窗口做尺寸过渡
      layer.style.clipPath = "none";
      swap();
      window.setTimeout(() => {
        if (seq !== extRevealSeq) return;
        if (onReveal) onReveal();
        layer.style.transition = "opacity 170ms cubic-bezier(.22, .61, .36, 1)";
        layer.style.opacity = "0";
        window.setTimeout(() => {
          if (seq !== extRevealSeq) return;
          layer.style.transition = "none";
          layer.style.clipPath = 'path("M 0 0")';
        }, 200);
      }, resizeWait);
    };
    window.requestAnimationFrame(frame);
  }

  function prepareStagger(view) {
    if (!view) return;
    view.querySelectorAll(".ext-stagger").forEach((el, index) => {
      el.style.setProperty("--i", String(index));
    });
  }

  function setExtView(name, origin, instant = false) {
    const targetId = {
      home: "extViewHome", browser: "extViewBrowser", ai: "extViewAi", aiEditor: "extViewAiEditor",
    }[name];
    if (!targetId) return;
    const next = $(targetId);
    if (!next) return;
    const current = document.querySelector(".ext-view.active");
    const markEntering = () => {
      next.classList.remove("is-entering");
      void next.offsetWidth;
      next.classList.add("is-entering");
    };
    const apply = () => {
      const focused = document.activeElement;
      if (focused && focused !== document.body && $("extWindow").contains(focused)) {
        focused.blur();
      }
      document.querySelectorAll(".ext-view").forEach((view) => {
        view.classList.toggle("active", view === next);
        view.classList.remove("is-entering");
      });
      prepareStagger(next);
      extViewName = name;
      const title = $("extTitle");
      title.textContent = name === "aiEditor"
        ? aiEditorDisplayName()
        : (EXT_TITLES[name] || "扩展");
      title.classList.toggle("is-strong", name === "ai");
      const meta = $("extTitleMeta");
      if (meta) {
        const label = name === "ai" ? aiUnlockLabel(app.state?.ai_extension || {}) : "";
        meta.textContent = label;
        meta.hidden = !label;
      }
      $("extBack").hidden = name === "home";
      $("extWindow").dataset.view = name;
    };
    if (!current || current === next || instant) {
      apply();
      markEntering();
      return;
    }
    waveReveal($("extWindow"), origin, apply, markEntering);
  }

  function openExtModal(view = "home") {
    if (!app.accepted) return;
    closeSettingsMenu();
    const modal = $("extModal");
    modal.classList.add("show");
    modal.setAttribute("aria-hidden", "false");
    setExtView(view, null, true);
    refresh();
  }

  function closeExtModal() {
    const modal = $("extModal");
    if (!modal) return;
    modal.classList.remove("show");
    modal.setAttribute("aria-hidden", "true");
    const win = $("extWindow");
    if (win) win.dataset.view = "home";
    closeKeyModal();
  }

  // ---------------------------------------------------------------- AI 扩展

  const EFFORT_LABELS = { low: "低", medium: "中", high: "高" };
  const AI_VENDORS = [
    { id: "openai", label: "OpenAI", glyph: "AI", color: "#0f9d7c", hosts: ["api.openai.com"] },
    { id: "anthropic", label: "Anthropic Claude", glyph: "C", color: "#c96442", hosts: ["api.anthropic.com"] },
    { id: "gemini", label: "Google Gemini", glyph: "G", color: "#3b78e7", hosts: ["generativelanguage.googleapis.com"] },
    { id: "deepseek", label: "DeepSeek", glyph: "DS", color: "#4d6bfe", hosts: ["api.deepseek.com"] },
    { id: "qwen", label: "通义千问", glyph: "通", color: "#5b55d6", hosts: ["dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com"] },
    { id: "moonshot", label: "Kimi 月之暗面", glyph: "K", color: "#3f4ea8", hosts: ["api.moonshot.cn", "api.moonshot.ai"] },
    { id: "zhipu", label: "智谱 GLM", glyph: "智", color: "#3458d6", hosts: ["open.bigmodel.cn"] },
    { id: "doubao", label: "豆包 · 火山方舟", glyph: "豆", color: "#2f6bff", hosts: ["ark.cn-beijing.volces.com", "ark.cn-shanghai.volces.com", "volces.com"] },
    { id: "hunyuan", label: "腾讯混元", glyph: "混", color: "#0b5fd8", hosts: ["api.hunyuan.cloud.tencent.com"] },
    { id: "ernie", label: "百度文心", glyph: "文", color: "#3b4fe0", hosts: ["qianfan.baidubce.com", "aip.baidubce.com"] },
    { id: "spark", label: "讯飞星火", glyph: "星", color: "#0d63e8", hosts: ["spark-api-open.xf-yun.com"] },
    { id: "minimax", label: "MiniMax", glyph: "M", color: "#e0532f", hosts: ["api.minimax.chat", "api.minimaxi.com"] },
    { id: "siliconflow", label: "硅基流动", glyph: "SF", color: "#5a57d6", hosts: ["api.siliconflow.cn"] },
    { id: "openrouter", label: "OpenRouter", glyph: "OR", color: "#4f46e5", hosts: ["openrouter.ai"] },
    { id: "azure", label: "Azure OpenAI", glyph: "Az", color: "#0b74c4", hosts: [".openai.azure.com"] },
    { id: "groq", label: "Groq", glyph: "Gq", color: "#e0503a", hosts: ["api.groq.com"] },
    { id: "xai", label: "xAI", glyph: "X", color: "#3a3f4a", hosts: ["api.x.ai"] },
    { id: "mistral", label: "Mistral", glyph: "Mi", color: "#ea5a1f", hosts: ["api.mistral.ai"] },
    { id: "ollama", label: "Ollama 本地", glyph: "Ol", color: "#566072", hosts: ["localhost:11434", "127.0.0.1:11434"] },
  ];
  const aiEditor = { id: "", vendorId: "", effort: "medium", customName: "自定义模型" };
  let aiExtSignatureValue = "";

  function findVendor(id) {
    return AI_VENDORS.find((vendor) => vendor.id === id) || null;
  }

  function detectVendor(apiBase) {
    const raw = String(apiBase || "").trim().toLowerCase();
    if (!raw) return null;
    let host = raw;
    try {
      host = new URL(raw).host.toLowerCase();
    } catch (_) {
      host = raw.replace(/^[a-z]+:\/\//, "").split("/")[0];
    }
    if (!host) return null;
    for (const vendor of AI_VENDORS) {
      if (vendor.hosts.some((h) => host === h || host.endsWith(h) || host.includes(h))) {
        return vendor;
      }
    }
    return null;
  }

  function aiEditorDisplayName() {
    const vendor = findVendor(aiEditor.vendorId);
    if (vendor) return vendor.label;
    return aiEditor.customName || "自定义模型";
  }

  function refreshAiEditorTitle() {
    const display = aiEditorDisplayName();
    const title = $("aiEditorName");
    if (title) title.textContent = display;
    if (extViewName === "aiEditor") $("extTitle").textContent = display;
  }

  function applyAiEditorVendor(vendor) {
    aiEditor.vendorId = vendor ? vendor.id : "";
    const badge = $("aiEditorBadge");
    if (vendor) {
      badge.classList.remove("is-unknown");
      badge.style.setProperty("--vendor-color", vendor.color);
      badge.textContent = vendor.glyph;
    } else {
      badge.classList.add("is-unknown");
      badge.style.removeProperty("--vendor-color");
      badge.textContent = "AI";
    }
    const nameInput = $("aiNameInput");
    if (vendor) {
      nameInput.value = vendor.label;
      nameInput.disabled = true;
    } else {
      nameInput.disabled = false;
      if (document.activeElement !== nameInput) {
        nameInput.value = aiEditor.customName || "自定义模型";
      }
    }
    $("aiEditorHint").textContent = vendor
      ? `已识别厂商「${vendor.label}」，名称不可修改`
      : "未识别厂商，可自定义名称";
    refreshAiEditorTitle();
  }

  function fillAiEditor(ext) {
    const vendor = detectVendor(ext.api_base);
    aiEditor.id = ext.id;
    aiEditor.effort = EFFORT_LABELS[ext.reasoning_effort] ? ext.reasoning_effort : "medium";
    aiEditor.customName = vendor ? "自定义模型" : (ext.name || "自定义模型");
    $("aiNameInput").disabled = false;
    $("aiNameInput").value = aiEditor.customName;
    $("aiBaseInput").value = ext.api_base || "";
    $("aiKeyInput").value = ext.api_key || "";
    $("aiModelInput").value = ext.model || "";
    document.querySelectorAll("#aiEffortGroup button").forEach((button) => {
      button.classList.toggle("active", button.dataset.effort === aiEditor.effort);
    });
    applyAiEditorVendor(vendor);
  }

  function openAiEditor(ext, origin) {
    if (!ext) return;
    fillAiEditor(ext);
    setExtView("aiEditor", origin);
  }

  async function addAiExtension() {
    const button = $("addAiExtBtn");
    if (!button || button.disabled) return;
    button.disabled = true;
    const result = await call("ai_ext_add");
    button.disabled = false;
    if (!result || !result.ok) {
      toast((result && result.error) || "添加失败");
      return;
    }
    toast("已添加：自定义模型");
    await refresh();
  }

  async function saveAiEditor() {
    if (!aiEditor.id) return;
    const vendor = detectVendor($("aiBaseInput").value);
    const name = vendor
      ? vendor.label
      : (String($("aiNameInput").value || "").trim() || "自定义模型");
    const payload = {
      id: aiEditor.id,
      name,
      vendor: vendor ? vendor.id : "",
      api_base: String($("aiBaseInput").value || "").trim(),
      api_key: String($("aiKeyInput").value || ""),
      model: String($("aiModelInput").value || "").trim(),
      reasoning_effort: aiEditor.effort,
    };
    const button = $("aiSaveBtn");
    if (button.disabled) return;
    button.disabled = true;
    const result = await call("ai_ext_save", payload);
    button.disabled = false;
    if (!result || !result.ok) {
      toast((result && result.error) || "保存失败");
      return;
    }
    aiEditor.customName = vendor ? "自定义模型" : name;
    toast("已保存");
    await refresh();
  }

  function renderAiExtensions(list) {
    const items = list || [];
    const box = $("aiExtList");
    if (!box) return;
    const signature = JSON.stringify(items);
    if (signature !== aiExtSignatureValue) {
      aiExtSignatureValue = signature;
      box.innerHTML = "";
      if (!items.length) {
        const empty = document.createElement("p");
        empty.className = "ai-empty ext-stagger";
        empty.textContent = "请点击「添加扩展」按钮添加扩展";
        box.appendChild(empty);
      } else {
        items.forEach((ext, index) => {
          const vendor = findVendor(ext.vendor);
          const item = document.createElement("button");
          item.type = "button";
          item.className = "ai-item ext-stagger";
          item.dataset.aiId = ext.id;
          item.style.setProperty("--i", String(index + 1));
          const badge = document.createElement("span");
          badge.className = "ai-vendor-badge" + (vendor ? "" : " is-unknown");
          if (vendor) badge.style.setProperty("--vendor-color", vendor.color);
          badge.textContent = vendor ? vendor.glyph : "AI";
          const main = document.createElement("span");
          main.className = "ai-item-main";
          const title = document.createElement("strong");
          title.textContent = vendor ? vendor.label : (ext.name || "自定义模型");
          const meta = document.createElement("span");
          const host = String(ext.api_base || "").replace(/^https?:\/\//i, "").replace(/\/.*$/, "")
            || "未填写 API 地址";
          meta.textContent = `${host} · ${ext.model || "未填写模型"} · 推理${EFFORT_LABELS[ext.reasoning_effort] || "中"}`;
          main.appendChild(title);
          main.appendChild(meta);
          item.appendChild(badge);
          item.appendChild(main);
          item.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>');
          box.appendChild(item);
        });
      }
      prepareStagger($("extViewAi"));
    }
    const count = $("aiExtCount");
    if (count) count.textContent = items.length ? `${items.length} 个扩展` : "";
  }

  // ---------------------------------------------------------------- AI 门控与密钥

  function aiUnlockLabel(status) {
    const info = status || {};
    if (!info.enabled) return "";
    if (info.kind === "permanent") return "永久解锁";
    const remaining = Math.max(0, Number(info.remaining || 0));
    const hours = Math.floor(remaining / 3600);
    const minutes = Math.max(1, Math.floor((remaining % 3600) / 60));
    return hours > 0 ? `剩余 ${hours} 小时 ${minutes} 分` : `剩余 ${minutes} 分钟`;
  }

  function refreshExtHeaderMeta() {
    if (extViewName !== "ai") return;
    const meta = $("extTitleMeta");
    if (!meta) return;
    const label = aiUnlockLabel(app.state?.ai_extension || {});
    meta.textContent = label;
    meta.hidden = !label;
  }

  function renderHomeAiGate(status) {
    const info = status || {};
    const unlocked = !!info.enabled;
    const button = $("extChoiceAi");
    if (button) button.classList.toggle("is-locked", !unlocked);
    const hint = $("aiChoiceHint");
    if (hint) {
      hint.textContent = "点击输入密钥开启";
      hint.hidden = unlocked;
    }
    // 永久密钥解锁后不再显示「切换密钥」
    const switchBtn = $("switchKeyBtn");
    if (switchBtn) switchBtn.hidden = !unlocked || info.kind === "permanent";
    refreshExtHeaderMeta();
  }

  function openKeyModal(mode = "unlock") {
    keyModalMode = mode;
    const title = $("keyModalTitle");
    if (title) title.textContent = mode === "switch" ? "切换密钥" : "开启 AI 扩展";
    $("keyInput").value = "";
    $("keyError").textContent = "";
    $("keyModal").classList.add("show");
    $("keyModal").setAttribute("aria-hidden", "false");
    window.setTimeout(() => {
      const input = $("keyInput");
      if (input) input.focus();
    }, 80);
  }

  function closeKeyModal() {
    const modal = $("keyModal");
    if (!modal) return;
    modal.classList.remove("show");
    modal.setAttribute("aria-hidden", "true");
  }

  async function confirmKeyActivation() {
    const input = $("keyInput");
    const value = String(input.value || "").trim();
    if (!value) {
      $("keyError").textContent = "请输入密钥";
      input.focus();
      return;
    }
    const button = $("keyConfirmBtn");
    if (button.disabled) return;
    button.disabled = true;
    const result = await call("ai_ext_activate", value);
    button.disabled = false;
    if (!result || !result.ok) {
      $("keyError").textContent = (result && result.error) || "密钥无效";
      return;
    }
    closeKeyModal();
    toast(keyModalMode === "switch" ? "密钥已切换" : "AI 扩展已开启");
    await refresh();
  }

  async function removeAiEditor() {
    if (!aiEditor.id) return;
    const name = aiEditorDisplayName();
    if (!window.confirm(`移除模型「${name}」？`)) return;
    const button = $("aiRemoveBtn");
    if (!button || button.disabled) return;
    button.disabled = true;
    const result = await call("ai_ext_remove", aiEditor.id);
    button.disabled = false;
    if (!result || !result.ok) {
      toast((result && result.error) || "移除失败");
      return;
    }
    aiEditor.id = "";
    toast(`已移除「${name}」`);
    await refresh();
    setExtView("ai", null);
  }

  // ---------------------------------------------------------------- 浏览器扩展

  // 只按扩展的结构信息判断是否需要重建；启用状态变化时原地改开关，让过渡动画能播完
  function extSignature(list) {
    return JSON.stringify(list.map((ext) => [
      ext.id, ext.name, ext.version, ext.bundled, ext.icon_url || "",
    ]));
  }

  function extensionEnabledMap(ext, module) {
    if (!ext || !ext.enabled) return false;
    if (typeof ext.enabled === "object") return !!ext.enabled[module];
    return !!ext.enabled;
  }

  function syncExtensionSwitches(list) {
    const box = $("extList");
    if (!box) return;
    const byId = new Map(list.map((ext) => [String(ext.id), ext]));
    box.querySelectorAll(".ext-item").forEach((item) => {
      const ext = byId.get(item.dataset.extId);
      if (!ext) return;
      item.querySelectorAll(".switch[data-module]").forEach((node) => {
        if (node.dataset.busy) return;
        const on = extensionEnabledMap(ext, node.dataset.module);
        node.classList.toggle("on", on);
        node.setAttribute("aria-checked", on ? "true" : "false");
      });
    });
  }

  function renderExtensions(list) {
    const items = list || [];
    const signature = extSignature(items);
    if (signature !== app.renderedExtensions) {
      app.renderedExtensions = signature;
      const box = $("extList");
      box.innerHTML = "";
      if (!items.length) {
        box.innerHTML = '<p class="hint">还没有加载任何扩展。</p>';
      } else {
        items.forEach((ext, index) => {
          const item = document.createElement("div");
          item.className = "ext-item ext-stagger";
          item.dataset.extId = String(ext.id);
          item.style.setProperty("--i", String(index + 1));
          const zjyOn = extensionEnabledMap(ext, "zjy");
          const ulOn = extensionEnabledMap(ext, "ulearning");
          item.innerHTML = `
            <div class="ext-icon"></div>
            <div class="ext-main">
              <strong>${escapeHtml(ext.name)}${ext.bundled ? '<span class="ext-tag">内置</span>' : ""}</strong>
              <span>v${escapeHtml(ext.version || "—")} · ${ext.bundled ? "SpeedPilot 内置扩展" : "本地安装"}</span>
            </div>
            <div class="ext-module-toggles">
              <label class="ext-mtoggle"><span>智慧职教</span>
                <button type="button" class="switch sm ${zjyOn ? "on" : ""}" role="switch" aria-checked="${zjyOn}" aria-label="${escapeHtml(ext.name)} · 智慧职教" data-module="zjy"></button>
              </label>
              <label class="ext-mtoggle"><span>优学院</span>
                <button type="button" class="switch sm ${ulOn ? "on" : ""}" role="switch" aria-checked="${ulOn}" aria-label="${escapeHtml(ext.name)} · 优学院" data-module="ulearning"></button>
              </label>
            </div>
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
          item.querySelectorAll(".switch[data-module]").forEach((node) => {
            node.addEventListener("click", async (event) => {
              event.preventDefault();
              if (node.dataset.busy) return;
              const module = node.dataset.module;
              const next = !node.classList.contains("on");
              node.dataset.busy = "1";
              node.classList.toggle("on", next);
              node.setAttribute("aria-checked", next ? "true" : "false");
              const result = await call("toggle_extension", ext.id, module, next);
              if (!result.ok) {
                node.classList.toggle("on", !next);
                node.setAttribute("aria-checked", !next ? "true" : "false");
                toast(result.error || "操作失败");
              }
              delete node.dataset.busy;
              await refresh();
            });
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
        });
      }
    }
    syncExtensionSwitches(items);
    const count = $("extCount");
    if (count) count.textContent = `${items.length} 个扩展`;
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
    if (signature !== app.renderedAnnouncements) {
      app.renderedAnnouncements = signature;
      const box = $("announcements");
      box.innerHTML = "";
      if (!list || !list.length) {
        box.innerHTML = '<p class="hint">公告文件没有内容。</p>';
      } else {
        for (const item of list) {
          const block = document.createElement("div");
          block.className = "announce";
          block.innerHTML = `<h4>v${escapeHtml(item.version)}<span>${escapeHtml(item.date || "")}</span></h4>
            <ul>${(item.notes || []).map((note) => `<li>${escapeHtml(note)}</li>`).join("")}</ul>`;
          box.appendChild(block);
        }
      }
    }
    $("updateDot").classList.toggle("show", !!(app.state?.update_dot || app.forceUpdateDot));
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
      $("version").textContent = state.version || "2.4.0";
      $("settingsVersion").textContent = `v${state.version || "2.4.0"}`;
      $("aboutVersion").textContent = `v${state.version || "2.4.0"}`;
      $("aboutProgramVersion").textContent = state.version || "2.4.0";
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
      renderAiExtensions(state.ai_extensions || []);
      renderHomeAiGate(state.ai_extension || {});
      renderAnnouncements(state.announcements || []);
      maybeShowUpdateNotice();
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
    if (app.updateNoticeOpen) {
      app.pendingUpdateCheck = true;
      return;
    }
    const result = await call("check_update");
    if (!result || !result.ok) {
      if (!silent) showGithubFallback(result?.error || "无法连接 GitHub");
      return;
    }
    renderUpdate(result);
    if (result.has_update) {
      toast(`发现新版本 v${result.latest}，可在齿轮菜单「更新公告」中安装`);
      app.forceUpdateDot = true;
      if (app.state) {
        app.state.update_dot = true;
        if (result.announcement_updated) {
          app.state.announcement_error = result.announcement_error || "";
          if (Array.isArray(result.announcements)) app.state.announcements = result.announcements;
        }
      }
      if (Array.isArray(result.announcements)) {
        app.renderedAnnouncements = "";
        renderAnnouncements(result.announcements);
      } else {
        await refresh();
      }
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
    $("extensionsBtn").addEventListener("click", () => openExtModal("home"));
    $("extClose").addEventListener("click", closeExtModal);
    $("extModal").addEventListener("click", (event) => {
      if (event.target === $("extModal")) closeExtModal();
    });
    $("extBack").addEventListener("click", (event) => {
      const rect = event.currentTarget.getBoundingClientRect();
      const parent = EXT_PARENT[extViewName] || "home";
      setExtView(parent, { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
    });
    document.querySelectorAll(".ext-choice").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.id === "extChoiceAi" && button.classList.contains("is-locked")) {
          openKeyModal();
          return;
        }
        const rect = button.getBoundingClientRect();
        setExtView(button.dataset.extView, { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
      });
    });
    $("addAiExtBtn").addEventListener("click", addAiExtension);
    $("aiSaveBtn").addEventListener("click", saveAiEditor);
    $("aiRemoveBtn").addEventListener("click", removeAiEditor);
    $("switchKeyBtn").addEventListener("click", () => openKeyModal("switch"));
    $("keyConfirmBtn").addEventListener("click", confirmKeyActivation);
    $("keyCancelBtn").addEventListener("click", closeKeyModal);
    $("keyModal").addEventListener("click", (event) => {
      if (event.target === $("keyModal")) closeKeyModal();
    });
    $("keyInput").addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        confirmKeyActivation();
      }
    });
    $("aiExtList").addEventListener("click", (event) => {
      const item = event.target.closest(".ai-item");
      if (!item) return;
      const ext = (app.state?.ai_extensions || [])
        .find((entry) => String(entry.id) === String(item.dataset.aiId));
      if (!ext) return;
      const rect = item.getBoundingClientRect();
      openAiEditor(ext, { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
    });
    $("aiBaseInput").addEventListener("input", () => {
      applyAiEditorVendor(detectVendor($("aiBaseInput").value));
    });
    $("aiNameInput").addEventListener("input", () => {
      if (aiEditor.vendorId) return;
      aiEditor.customName = String($("aiNameInput").value || "").trim() || "自定义模型";
      refreshAiEditorTitle();
    });
    document.querySelectorAll("#aiEffortGroup button").forEach((button) => {
      button.addEventListener("click", () => {
        aiEditor.effort = button.dataset.effort;
        document.querySelectorAll("#aiEffortGroup button").forEach((node) => {
          node.classList.toggle("active", node === button);
        });
      });
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if ($("keyModal").classList.contains("show")) {
          closeKeyModal();
          return;
        }
        if ($("extModal").classList.contains("show")) {
          closeExtModal();
          return;
        }
        if ($("updateNoticeModal").classList.contains("show")) {
          dismissUpdateNotice();
          return;
        }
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
    $("updateNoticeOk").addEventListener("click", dismissUpdateNotice);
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
    primeSelectionIndicators();
    window.addEventListener("resize", refreshSelectionIndicators);
    startPolling();
  });
})();




