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
    theme: ["主题", "调整界面颜色、主题色与界面质感。"],
    zoom: ["网址缩放", "按网址包含文字匹配对应的浏览器缩放。"],
    updates: ["更新公告", "查看更新日志，并从 GitHub 检查新版本。"],
  };
  const THEME_KEY = "maomao.theme";
  const MODE_KEY = "maomao.mode";
  const ACCENT_KEY = "maomao.accent";
  const MATERIAL_KEY = "maomao.material";
  const FONT_KEY = "maomao.font";
  const FONT_PRESETS = {
    yahei: '"Inter", "Segoe UI Variable Text", "Segoe UI", "MiSans", "PingFang SC", "Microsoft YaHei UI", "微软雅黑", sans-serif',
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
  const MOTION_DEMO_LABELS = { none: "关闭动效", low: "轻量过渡", medium: "开关渐显", high: "弹性反馈", full: "完整动效" };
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
    unipusDirty: false,
    materialLevel: "full",
    fontId: "yahei",
    toastTimer: 0,
    update: null,
    modeTransition: null,
    mode: "system",
    accentColor: null,
    accentSource: "custom",
    accentDesktopHex: "",
    desktopColors: null,
    accentInitialized: false,
    confirmResolver: null,
    accepted: false,
    disclaimerLoaded: false,
    disclaimerReady: false,
    disclaimerTimer: 0,
    updateNoticeShown: false,
    updateNoticeOpen: false,
    pendingUpdateCheck: false,
    silentCheckTimer: 0,
    forceUpdateDot: false,
    loginQrOpen: false,
    lastLoginQrData: "",
    pollTimer: 0,
    avatarFailedSrc: "",
    coursesDataKey: "",
    selectingCourse: false,
    profileRefreshing: false,
  };

  const ROUTES = {
    get_state: "/api/state",
    start: "/api/start",
    stop: "/api/stop",
    login: "/api/login",
    cancel_login: "/api/cancel_login",
    select_course: "/api/select_course",
    refresh_profile: "/api/refresh_profile",
    save_umooc_account: "/api/save_umooc_account",
    clear_umooc_account: "/api/clear_umooc_account",
    save_unipus_account: "/api/save_unipus_account",
    clear_unipus_account: "/api/clear_unipus_account",
    select_unipus_ai_extension: "/api/select_unipus_ai_extension",
    select_unipus_tts_extension: "/api/select_unipus_tts_extension",
    save_unipus_tts_config: "/api/save_unipus_tts_config",
    desktop_colors: "/api/desktop_colors",
    save_config: "/api/save_config",
    save_zoom_rules: "/api/save_rules",
    switch_module: "/api/switch_module",
    toggle_extension: "/api/toggle_ext",
    ai_ext_activate: "/api/ai_ext_activate",
    ai_ext_add: "/api/ai_ext_add",
    ai_ext_save: "/api/ai_ext_save",
    ai_ext_detect_models: "/api/ai_ext_detect_models",
    ai_ext_open_web_login: "/api/ai_ext_open_web_login",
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
      else if (method === "ai_ext_add") body = { preset: args[0] || "" };
      else if (method === "ai_ext_save") body = args[0] || {};
      else if (method === "ai_ext_detect_models") body = args[0] || {};
      else if (method === "ai_ext_open_web_login") body = { id: args[0] || "" };
      else if (method === "ai_ext_remove") body = { id: args[0] };
      else if (method === "remove_extension") body = { id: args[0] };
      else if (method === "install_extension") body = { filename: args[0], data: args[1] };
      else if (method === "switch_module") body = { module: args[0] };
      else if (method === "save_umooc_account") body = { username: args[0], password: args[1] };
      else if (method === "save_unipus_account") body = { username: args[0], password: args[1] };
      else if (method === "select_unipus_ai_extension") body = { id: args[0] || "" };
      else if (method === "select_unipus_tts_extension") body = { id: args[0] || "" };
      else if (method === "save_unipus_tts_config") body = args[0] || {};
      else if (method === "select_course") body = { id: args[0] || "" };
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

  // ---------------------------------------------------------------- 自定义下拉与确认弹窗

  function closeAllDropdowns(exceptRoot) {
    document.querySelectorAll(".mm-dropdown.open").forEach((root) => {
      if (root === exceptRoot) return;
      root.classList.remove("open");
      const btn = root.querySelector(".mm-dropdown-toggle");
      if (btn) btn.setAttribute("aria-expanded", "false");
    });
    document.querySelectorAll(".card.dropdown-host-open").forEach((card) => {
      if (!card.querySelector(".mm-dropdown.open")) card.classList.remove("dropdown-host-open");
    });
  }

  function syncDropdownSelected(id, value) {
    const root = $(id);
    if (!root) return;
    const current = String(value ?? "");
    root.dataset.value = current;
    let label = "";
    root.querySelectorAll(".mm-dropdown-item").forEach((item) => {
      const active = String(item.dataset.value ?? "") === current;
      item.classList.toggle("is-current", active);
      item.setAttribute("aria-selected", active ? "true" : "false");
      if (active) {
        const text = item.querySelector(".mm-dropdown-item-label");
        label = text ? text.textContent : item.textContent;
      }
    });
    const labelEl = root.querySelector(".mm-dropdown-value");
    if (labelEl && label) labelEl.textContent = label;
  }

  function setDropdownOptions(id, items, value, disabled = false) {
    const root = $(id);
    if (!root) return;
    const menu = root.querySelector(".mm-dropdown-menu");
    const btn = root.querySelector(".mm-dropdown-toggle");
    const labelEl = root.querySelector(".mm-dropdown-value");
    if (!menu || !btn) return;
    const list = Array.isArray(items) ? items : [];
    const current = String(value ?? "");
    btn.disabled = !!disabled;
    root.classList.toggle("is-disabled", !!disabled);
    menu.innerHTML = "";
    if (!list.length) {
      const empty = document.createElement("div");
      empty.className = "mm-dropdown-empty";
      empty.textContent = "暂无可选项";
      menu.appendChild(empty);
      if (labelEl) labelEl.textContent = "暂无选项";
      root.dataset.value = current;
      return;
    }
    let selectedLabel = "";
    for (const item of list) {
      const itemValue = String(item.value ?? "");
      const active = itemValue === current;
      if (active) selectedLabel = item.label || itemValue;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "mm-dropdown-item" + (active ? " is-current" : "");
      button.setAttribute("role", "option");
      button.setAttribute("aria-selected", active ? "true" : "false");
      button.dataset.value = itemValue;
      const text = document.createElement("span");
      text.className = "mm-dropdown-item-label";
      text.textContent = item.label || itemValue;
      button.appendChild(text);
      if (item.meta) {
        const meta = document.createElement("span");
        meta.className = "mm-dropdown-item-meta";
        meta.textContent = item.meta;
        button.appendChild(meta);
      }
      const check = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      check.setAttribute("viewBox", "0 0 24 24");
      check.setAttribute("aria-hidden", "true");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", "m5 12.5 4.5 4.5L19 7.5");
      check.appendChild(path);
      button.appendChild(check);
      menu.appendChild(button);
    }
    root.dataset.value = current;
    if (labelEl) labelEl.textContent = selectedLabel || "请选择";
  }

  function setupDropdown(id, onChange) {
    const root = $(id);
    if (!root) return;
    const btn = root.querySelector(".mm-dropdown-toggle");
    const menu = root.querySelector(".mm-dropdown-menu");
    if (!btn || !menu) return;
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      if (btn.disabled) return;
      const open = !root.classList.contains("open");
      closeAllDropdowns(root);
      root.classList.toggle("open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      const host = root.closest(".card");
      if (host) host.classList.toggle("dropdown-host-open", open);
    });
    menu.addEventListener("click", (event) => {
      event.stopPropagation();
      const item = event.target.closest(".mm-dropdown-item");
      if (!item) return;
      const value = String(item.dataset.value ?? "");
      closeAllDropdowns();
      if (typeof onChange === "function") onChange(value, root);
    });
    btn.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowDown" && event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      closeAllDropdowns(root);
      root.classList.add("open");
      btn.setAttribute("aria-expanded", "true");
      const target = root.querySelector(".mm-dropdown-item.is-current") || root.querySelector(".mm-dropdown-item");
      if (target) target.focus();
    });
  }

  function initDropdowns() {
    setupDropdown("interfaceModeDropdown", (value, root) => {
      const origin = root ? root.querySelector(".mm-dropdown-toggle") : $("modeToggle");
      applyModeWithReveal(value, origin);
    });
    setupDropdown("themeColorSourceDropdown", (value) => setAccentSource(value));
    setupDropdown("unipusAiDropdown", (value) => selectUnipusAiExtension(value));
    setupDropdown("umoocAiDropdown", (value) => selectUnipusAiExtension(value));
    setupDropdown("unipusTtsDropdown", (value) => selectUnipusTtsModel(value));
    document.addEventListener("click", () => closeAllDropdowns());
  }

  function openConfirmDialog(options = {}) {
    const modal = $("confirmModal");
    if (!modal) return Promise.resolve(false);
    if (app.confirmResolver) {
      const previous = app.confirmResolver;
      app.confirmResolver = null;
      previous(false);
    }
    $("confirmTitle").textContent = options.title || "确认操作";
    $("confirmDesc").textContent = options.desc || "";
    const okBtn = $("confirmOkBtn");
    const cancelBtn = $("confirmCancelBtn");
    okBtn.textContent = options.okText || "确认";
    cancelBtn.textContent = options.cancelText || "取消";
    okBtn.classList.toggle("primary", !!options.primary);
    okBtn.classList.toggle("danger", !options.primary);
    closeAllDropdowns();
    modal.classList.add("show");
    modal.setAttribute("aria-hidden", "false");
    return new Promise((resolve) => {
      app.confirmResolver = resolve;
      window.setTimeout(() => okBtn.focus(), 60);
    });
  }

  function closeConfirmDialog(result) {
    const modal = $("confirmModal");
    if (modal) {
      modal.classList.remove("show");
      modal.setAttribute("aria-hidden", "true");
    }
    const resolve = app.confirmResolver;
    app.confirmResolver = null;
    if (resolve) resolve(!!result);
  }

  // ---------------------------------------------------------------- 主题色与界面颜色

  const INTERFACE_MODE_LABELS = { light: "浅色", dark: "深色", system: "跟随系统" };

  function normalizeInterfaceMode(value) {
    return value === "light" || value === "dark" || value === "system" ? value : "system";
  }

  function preferredDark() {
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function effectiveDarkFor(mode) {
    return mode === "dark" || (mode === "system" && preferredDark());
  }

  function clampChannel(value) {
    const n = Math.round(Number(value) || 0);
    return Math.min(255, Math.max(0, n));
  }

  function normalizeAccentRgb(rgb) {
    return Array.isArray(rgb) && rgb.length === 3 ? rgb.map(clampChannel) : null;
  }

  function accentHex(rgb) {
    const list = normalizeAccentRgb(rgb) || [0, 0, 0];
    return "#" + list.map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase();
  }

  function parseCssRgb(value) {
    const match = String(value || "").match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i);
    if (!match) return null;
    return [clampChannel(match[1]), clampChannel(match[2]), clampChannel(match[3])];
  }

  function defaultAccentRgb(dark) {
    return dark ? [76, 111, 232] : [47, 95, 224];
  }

  function applyAccentVars(rgb, dark) {
    const clean = normalizeAccentRgb(rgb);
    if (!clean) return;
    const [r, g, b] = clean;
    const mix = (value, target, ratio) => Math.round(value + (target - value) * ratio);
    const hover = dark
      ? [mix(r, 255, 0.16), mix(g, 255, 0.16), mix(b, 255, 0.16)]
      : [mix(r, 0, 0.12), mix(g, 0, 0.12), mix(b, 0, 0.12)];
    const soft = dark ? 0.16 : 0.10;
    const style = document.body.style;
    style.setProperty("--accent", "rgb(" + r + ", " + g + ", " + b + ")");
    style.setProperty("--accent-hover", "rgb(" + hover[0] + ", " + hover[1] + ", " + hover[2] + ")");
    style.setProperty("--accent-soft", "rgba(" + r + ", " + g + ", " + b + ", " + soft + ")");
    style.setProperty("--accent-rgb", r + " " + g + " " + b);
  }

  function clearAccentVars() {
    const style = document.body.style;
    ["--accent", "--accent-hover", "--accent-soft", "--accent-rgb"].forEach((name) => style.removeProperty(name));
  }

  function renderAccentControls(rgb) {
    const clean = normalizeAccentRgb(rgb) || defaultAccentRgb(document.body.classList.contains("dark"));
    const fields = [["accentR", clean[0]], ["accentG", clean[1]], ["accentB", clean[2]]];
    fields.forEach(([id, value]) => {
      const input = $(id);
      if (input && document.activeElement !== input && String(input.value) !== String(value)) input.value = String(value);
    });
    const hex = accentHex(clean);
    const preview = $("themeColorPreview");
    if (preview) preview.style.background = "rgb(" + clean[0] + "," + clean[1] + "," + clean[2] + ")";
    const hexEl = $("themeColorHex");
    if (hexEl) hexEl.textContent = hex;
    const chip = $("themeColorChip");
    if (chip) chip.textContent = hex;
  }

  function persistAccentState() {
    try {
      localStorage.setItem(ACCENT_KEY, JSON.stringify({
        source: app.accentSource === "desktop" ? "desktop" : "custom",
        rgb: app.accentColor,
        desktopHex: app.accentDesktopHex || "",
      }));
    } catch (_) {}
  }

  function applyAccentRgb(rgb, persist = true) {
    const clean = normalizeAccentRgb(rgb);
    if (!clean) return;
    app.accentColor = clean;
    applyAccentVars(clean, document.body.classList.contains("dark"));
    renderAccentControls(clean);
    if (persist) persistAccentState();
  }

  function syncAccentSourcePanels() {
    const source = app.accentSource === "desktop" ? "desktop" : "custom";
    syncDropdownSelected("themeColorSourceDropdown", source);
    const custom = $("themeColorCustomPanel");
    const desktop = $("themeColorDesktopPanel");
    if (custom) custom.hidden = source !== "custom";
    if (desktop) desktop.hidden = source !== "desktop";
  }

  function desktopFallbackColors() {
    return [
      { hex: "#0078D4", r: 0, g: 120, b: 212, label: "Windows 蓝" },
      { hex: "#2F5FE0", r: 47, g: 95, b: 224, label: "默认蓝" },
      { hex: "#1F7A5C", r: 31, g: 122, b: 92, label: "松石绿" },
      { hex: "#B45309", r: 180, g: 83, b: 9, label: "琥珀橙" },
      { hex: "#7C3AED", r: 124, g: 58, b: 237, label: "暮光紫" },
    ];
  }

  async function loadDesktopColors(force = false) {
    if (app.desktopColors && !force) return app.desktopColors;
    let colors = [];
    try {
      const result = await call("desktop_colors");
      if (result && result.ok && Array.isArray(result.colors)) colors = result.colors;
    } catch (_) {}
    if (!colors.length) colors = desktopFallbackColors();
    app.desktopColors = colors;
    return colors;
  }

  function renderDesktopColors(colors) {
    const box = $("desktopColorList");
    if (!box) return;
    box.innerHTML = "";
    const currentHex = String(app.accentDesktopHex || accentHex(app.accentColor) || "").toUpperCase();
    for (const color of colors) {
      const rawHex = String(color.hex || accentHex([color.r, color.g, color.b]));
      const hex = rawHex.toUpperCase();
      const button = document.createElement("button");
      button.type = "button";
      button.className = "desktop-color-item" + (hex === currentHex ? " active" : "");
      button.dataset.hex = hex;
      button.setAttribute("role", "option");
      button.setAttribute("aria-selected", hex === currentHex ? "true" : "false");
      const swatch = document.createElement("span");
      swatch.className = "desktop-swatch";
      swatch.style.background = hex;
      const copy = document.createElement("span");
      copy.className = "desktop-color-copy";
      const name = document.createElement("strong");
      name.textContent = color.label || "桌面颜色";
      const code = document.createElement("span");
      code.textContent = hex;
      copy.appendChild(name);
      copy.appendChild(code);
      button.appendChild(swatch);
      button.appendChild(copy);
      button.addEventListener("click", () => {
        const rgb = [clampChannel(color.r), clampChannel(color.g), clampChannel(color.b)];
        app.accentDesktopHex = hex;
        applyAccentRgb(rgb);
        renderDesktopColors(colors);
      });
      box.appendChild(button);
    }
  }

  async function activateDesktopAccent() {
    const colors = await loadDesktopColors();
    if (app.accentSource !== "desktop") return;
    const saved = String(app.accentDesktopHex || "").toUpperCase();
    const chosen = colors.find((item) => String(item.hex || "").toUpperCase() === saved) || colors[0];
    if (!chosen) return;
    app.accentDesktopHex = String(chosen.hex || accentHex([chosen.r, chosen.g, chosen.b])).toUpperCase();
    applyAccentRgb([chosen.r, chosen.g, chosen.b]);
    renderDesktopColors(colors);
  }

  function setAccentSource(source) {
    app.accentSource = source === "desktop" ? "desktop" : "custom";
    syncAccentSourcePanels();
    persistAccentState();
    if (app.accentSource === "desktop") {
      activateDesktopAccent();
    } else if (!app.accentColor) {
      const current = parseCssRgb(getComputedStyle(document.body).getPropertyValue("--accent"))
        || defaultAccentRgb(document.body.classList.contains("dark"));
      applyAccentRgb(current);
    } else {
      applyAccentRgb(app.accentColor);
    }
  }

  function readAccentInputs() {
    return [clampChannel($("accentR").value), clampChannel($("accentG").value), clampChannel($("accentB").value)];
  }

  function onAccentInputChange() {
    app.accentSource = "custom";
    syncAccentSourcePanels();
    applyAccentRgb(readAccentInputs());
  }

  function resetAccentColor(showToast = true) {
    app.accentSource = "custom";
    app.accentColor = null;
    app.accentDesktopHex = "";
    clearAccentVars();
    try { localStorage.removeItem(ACCENT_KEY); } catch (_) {}
    syncAccentSourcePanels();
    renderAccentControls(defaultAccentRgb(document.body.classList.contains("dark")));
    if (showToast) toast("已恢复默认主题色");
  }

  function initAccent() {
    setDropdownOptions("themeColorSourceDropdown", [
      { value: "custom", label: "自定义 RGB" },
      { value: "desktop", label: "跟随桌面" },
    ], "custom");
    ["accentR", "accentG", "accentB"].forEach((id) => {
      const input = $(id);
      if (!input) return;
      input.addEventListener("input", onAccentInputChange);
      input.addEventListener("change", () => {
        const clean = readAccentInputs();
        applyAccentRgb(clean);
        renderAccentControls(clean);
      });
    });
    const resetBtn = $("resetAccentBtn");
    if (resetBtn) resetBtn.addEventListener("click", () => resetAccentColor(true));
    let stored = null;
    try { stored = JSON.parse(localStorage.getItem(ACCENT_KEY) || "null"); } catch (_) { stored = null; }
    const savedRgb = normalizeAccentRgb(stored && stored.rgb);
    if (savedRgb) {
      app.accentSource = stored && stored.source === "desktop" ? "desktop" : "custom";
      app.accentDesktopHex = String((stored && stored.desktopHex) || "");
      app.accentColor = savedRgb;
      syncAccentSourcePanels();
      applyAccentRgb(savedRgb, false);
      if (app.accentSource === "desktop") activateDesktopAccent();
    } else {
      app.accentSource = "custom";
      app.accentColor = null;
      clearAccentVars();
      syncAccentSourcePanels();
      renderAccentControls(defaultAccentRgb(document.body.classList.contains("dark")));
    }
    app.accentInitialized = true;
  }

  // ---------------------------------------------------------------- 主题


  function applyMode(mode, persist = true) {
    const normalized = normalizeInterfaceMode(mode);
    const dark = effectiveDarkFor(normalized);
    app.mode = normalized;
    document.body.classList.toggle("dark", dark);
    document.body.dataset.mode = normalized;
    const toggle = $("modeToggle");
    if (toggle) {
      toggle.title = dark ? "切换到浅色界面" : "切换到深色界面";
      toggle.setAttribute("aria-label", toggle.title);
      toggle.setAttribute("aria-pressed", dark ? "true" : "false");
    }
    const chip = $("interfaceColorChip");
    if (chip) chip.textContent = normalized === "system" ? "跟随系统 · " + (dark ? "深色" : "浅色") : (INTERFACE_MODE_LABELS[normalized] || normalized);
    if ($("interfaceModeDropdown")) syncDropdownSelected("interfaceModeDropdown", normalized);
    if (app.accentColor) applyAccentVars(app.accentColor, dark);
    else if (app.accentInitialized) renderAccentControls(defaultAccentRgb(dark));
    if (persist) {
      try { localStorage.setItem(MODE_KEY, normalized); } catch (_) {}
    }
  }

  /* 颜色以触发按钮为中心扩散到整页；不支持 View Transitions 时退回直接切换 */
  function applyModeWithReveal(mode, origin) {
    const target = normalizeInterfaceMode(mode);
    const targetDark = effectiveDarkFor(target);
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (app.materialLevel === "none" || reduced || targetDark === document.body.classList.contains("dark")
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
    let mode = "system";
    try {
      const stored = localStorage.getItem(MODE_KEY);
      if (stored === "light" || stored === "dark" || stored === "system") mode = stored;
    } catch (_) {}
    setDropdownOptions("interfaceModeDropdown", [
      { value: "light", label: "浅色" },
      { value: "dark", label: "深色" },
      { value: "system", label: "跟随系统" },
    ], mode);
    applyMode(mode, false);
    const mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
    if (mq) {
      const onSystemChange = () => { if (app.mode === "system") applyMode("system", false); };
      if (mq.addEventListener) mq.addEventListener("change", onSystemChange);
      else if (mq.addListener) mq.addListener(onSystemChange);
    }
    const toggle = (event) => {
      const origin = event && event.currentTarget ? event.currentTarget : $("modeToggle");
      applyModeWithReveal(document.body.classList.contains("dark") ? "light" : "dark", origin);
    };
    if ($("modeToggle")) $("modeToggle").addEventListener("click", toggle);
  }

  function pulseValueNode(node, changed) {
    if (!node || !changed || app.materialLevel === "none" || app.materialLevel === "low" || reducedMotion()) return;
    if (typeof node.animate !== "function") return;
    const duration = { medium: 140, high: 170, full: 200 }[app.materialLevel] || 160;
    try {
      node.animate(
        [
          { transform: "scale(1)" },
          { transform: "scale(1.12)", offset: .45 },
          { transform: "scale(1)" },
        ],
        { duration, easing: "cubic-bezier(.34,1.56,.64,1)" }
      );
    } catch (_) {}
  }

  function applyTheme(alpha, blur, persist = true) {
    const nextAlpha = Math.min(100, Math.max(30, Number(alpha) || 76));
    const nextBlur = Math.min(40, Math.max(0, Number(blur) || 0));
    const alphaOut = $("glassAlphaOut");
    const blurOut = $("glassBlurOut");
    const prevAlphaText = alphaOut ? alphaOut.textContent : "";
    const prevBlurText = blurOut ? blurOut.textContent : "";
    document.documentElement.style.setProperty("--glass-alpha", String(nextAlpha / 100));
    document.documentElement.style.setProperty("--glass-blur", `${nextBlur}px`);
    $("glassAlpha").value = String(nextAlpha);
    $("glassBlur").value = String(nextBlur);
    if ($("glassAlpha") && $("glassBlur")) {
      $("glassAlpha").style.setProperty("--range-pct", `${((nextAlpha - 30) / 70) * 100}%`);
      $("glassBlur").style.setProperty("--range-pct", `${(nextBlur / 40) * 100}%`);
    }
    if (alphaOut) alphaOut.textContent = `${nextAlpha}%`;
    if (blurOut) blurOut.textContent = `${nextBlur}px`;
    document.querySelectorAll(".theme-preset").forEach((button) => {
      const active = Number(button.dataset.alpha) === nextAlpha && Number(button.dataset.blur) === nextBlur;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
    pulseValueNode(alphaOut, prevAlphaText !== (alphaOut ? alphaOut.textContent : ""));
    pulseValueNode(blurOut, prevBlurText !== (blurOut ? blurOut.textContent : ""));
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
    document.body.dataset.material = next;
    MATERIAL_LEVELS.forEach((item) => {
      document.body.classList.toggle(`material-${item}`, item === next);
    });
    document.querySelectorAll(".material-option").forEach((button) => {
      const active = button.dataset.material === next;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", active ? "true" : "false");
    });
    const chip = $("materialChip");
    if (chip) chip.textContent = MATERIAL_LABELS[next];
    const tag = $("motionDemoTag");
    if (tag) tag.textContent = MOTION_DEMO_LABELS[next] || MATERIAL_LABELS[next];
    playMotionDemo();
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
    const demoBtn = $("motionDemoBtn");
    if (demoBtn) demoBtn.addEventListener("click", playMotionDemo);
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

  let motionDemoTimer = 0;
  const segmentedSchedules = [];

  function playMotionDemo() {
    const demo = $("motionDemo");
    const sw = $("motionDemoSwitch");
    if (!demo) return;
    window.clearTimeout(motionDemoTimer);
    demo.classList.remove("is-played");
    if (sw) sw.classList.remove("on");
    void demo.offsetWidth;
    window.requestAnimationFrame(() => {
      demo.classList.add("is-played");
      if (sw) sw.classList.add("on");
    });
    motionDemoTimer = window.setTimeout(() => {
      demo.classList.remove("is-played");
      if (sw) sw.classList.remove("on");
    }, 1400);
  }

  function initSegmentedIndicators() {
    const groups = [$("aiRegionTabs"), $("aiEffortGroup")].filter(Boolean);
    groups.forEach((group) => {
      if (group.querySelector(":scope > .seg-thumb")) return;
      group.classList.add("seg-control");
      const thumb = document.createElement("span");
      thumb.className = "seg-thumb";
      thumb.setAttribute("aria-hidden", "true");
      group.insertBefore(thumb, group.firstChild);
      const place = () => {
        const active = group.querySelector("button.active");
        if (!active) {
          thumb.style.opacity = "0";
          return;
        }
        const gr = group.getBoundingClientRect();
        const ar = active.getBoundingClientRect();
        if (!ar.width || !ar.height) {
          thumb.style.opacity = "0";
          return;
        }
        thumb.style.opacity = "1";
        thumb.style.width = `${ar.width}px`;
        thumb.style.height = `${ar.height}px`;
        thumb.style.transform = `translate(${ar.left - gr.left}px, ${ar.top - gr.top}px)`;
      };
      const schedule = () => window.requestAnimationFrame(place);
      try {
        new MutationObserver(schedule).observe(group, { subtree: true, attributes: true, attributeFilter: ["class"] });
      } catch (_) {}
      window.addEventListener("resize", schedule);
      segmentedSchedules.push(schedule);
      schedule();
    });
  }

  function refreshSegmentedIndicators() {
    segmentedSchedules.forEach((schedule) => schedule());
  }

  function initDawnEffects() {
    document.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      if (app.materialLevel === "none" || app.materialLevel === "low" || reducedMotion()) return;
      const host = event.target && event.target.closest
        ? event.target.closest(".btn, .theme-preset, .icon-btn, .material-option, .font-option, .ext-choice, .course-tile, .stat")
        : null;
      if (!host || host.disabled || host.classList.contains("is-skeleton")) return;
      const rect = host.getBoundingClientRect();
      const ring = document.createElement("span");
      ring.className = "du-press";
      ring.style.left = `${event.clientX - rect.left}px`;
      ring.style.top = `${event.clientY - rect.top}px`;
      host.appendChild(ring);
      window.setTimeout(() => {
        try { ring.remove(); } catch (_) {}
      }, 560);
    }, { passive: true });
    initSegmentedIndicators();
    window.addEventListener("resize", refreshSegmentedIndicators);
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
      resetAccentColor(false);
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
    const moduleName = state.module_name || (moduleId === "ulearning" ? "优学院" : (moduleId === "unipus" ? "U校园（旧版）" : "智慧职教"));
    const changed = moduleId !== app.moduleId;
    app.moduleId = moduleId;
    document.body.classList.toggle("module-ulearning", moduleId === "ulearning");
    document.body.classList.toggle("module-unipus", moduleId === "unipus");
    const nav = $("gooeyNav");
    nav.dataset.active = moduleId;
    nav.querySelectorAll(".module-btn").forEach((button) => {
      button.classList.toggle("active", button.dataset.module === moduleId);
      button.disabled = !!state.running || !!state.login_running;
    });
    swapText($("titlebarModule"), moduleName);
    if ($("panel-account").classList.contains("active")) {
      $("pageSub").textContent = moduleId === "ulearning"
        ? "优学院账号保存在本机，保存后会静默同步个人中心与课程。"
        : (moduleId === "unipus"
          ? "U校园账号保存在本机，保存后会静默同步学生主页与课程。"
          : "智慧职教扫码登录会话保存在本机，不保存密码。");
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
    app.unipusDirty = false;
    $("unipusPass").value = "";
    await refresh();
    toast(moduleId === "ulearning" ? "已切换到优学院" : (moduleId === "unipus" ? "已切换到 U校园（旧版）" : "已切换到智慧职教"));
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
    const activeDockBtn = document.querySelector(`.dock-item[data-panel="${name}"]`);
    if (activeDockBtn && app.materialLevel !== "none" && !reducedMotion()) {
      activeDockBtn.classList.remove("pop");
      void activeDockBtn.offsetWidth;
      activeDockBtn.classList.add("pop");
      window.setTimeout(() => activeDockBtn.classList.remove("pop"), 380);
    }
    const [title, defaultSub] = TITLES[name] || TITLES.dashboard;
    const activeModule = app.state?.active_module;
    const sub = name === "account" && activeModule === "ulearning"
      ? "优学院账号密码保存在本机，启动时自动登录。"
      : (name === "account" && activeModule === "unipus"
        ? "U校园账号密码保存在本机，启动时自动登录并 AI 自动答题。"
        : defaultSub);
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
    } else if (state.active_module === "ulearning" || state.active_module === "unipus") {
      if (state.credentials_saved && state.profile?.loading) {
        pill.classList.add("warn");
        swapText(text, "同步中…");
      } else if (state.credentials_saved) {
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

  function renderUnipusAi(state) {
    const ai = state.unipus_ai || {};
    const models = Array.isArray(ai.models) ? ai.models : [];
    const selectedId = String(ai.selected_id || "");
    const disabled = !models.length || !!state.running;
    const optionItems = [];
    if (!models.length) {
      optionItems.push({ value: "", label: "未配置 AI 模型" });
    } else {
      if (!selectedId) optionItems.push({ value: "", label: "请选择可用的 AI 模型" });
      for (const item of models) {
        const label = String(item.name || "自定义模型")
          + (item.provider_type === "web" ? " · 免费网页版" : (item.model ? (" · " + item.model) : ""))
          + (item.ready ? "" : "（未配置完整）");
        optionItems.push({ value: String(item.id || ""), label: label, meta: item.ready ? "" : "待完善" });
      }
    }
    const signature = JSON.stringify(optionItems) + "|" + selectedId + "|" + (disabled ? "1" : "0");
    let hintText = "";
    if (ai.ready) {
      const chosen = ai.selected || {};
      if (chosen.provider_type === "web" || String(chosen.vendor || "").endsWith("_web")) {
        hintText = "答题将使用「" + (chosen.name || "网页版模型") + "」免费网页版；首次使用请在 AI 扩展中打开网页版登录，正确率不保证。";
      } else {
        hintText = "答题将使用「" + (chosen.name || "自定义模型") + "」"
          + (chosen.model ? ("（" + chosen.model + "）") : "")
          + " 调用 AI 获取答案。可在「设置 → 扩展 → AI 扩展」修改。";
      }
    } else if (!models.length) {
      hintText = "尚未配置 AI 答题模型：请到「设置 → 扩展 → AI 扩展」新增模型并填写 API 地址、API Key 和模型。";
    } else {
      hintText = "现有 AI 模型配置不完整：请到「设置 → 扩展 → AI 扩展」补全 API 地址、API Key 和模型。";
    }
    const targets = [
      { select: "unipusAiModel", dropdown: "unipusAiDropdown", chip: "unipusAiChip", hint: "unipusAiHint" },
      { select: "umoocAiModel", dropdown: "umoocAiDropdown", chip: "umoocAiChip", hint: "umoocAiHint" },
    ];
    for (const target of targets) {
      const select = $(target.select);
      const dropdown = $(target.dropdown);
      const chip = $(target.chip);
      const hint = $(target.hint);
      if (select) {
        if (select.dataset.sig !== signature) {
          select.dataset.sig = signature;
          select.innerHTML = optionItems.map((item) => '<option value="' + escapeHtml(item.value) + '"'
            + (item.value === selectedId ? " selected" : "") + '>' + escapeHtml(item.label) + "</option>").join("");
        }
        select.value = selectedId;
        select.disabled = disabled;
      }
      if (dropdown && dropdown.dataset.sig !== signature) {
        dropdown.dataset.sig = signature;
        setDropdownOptions(target.dropdown, optionItems, selectedId, disabled);
      }
      if (chip) {
        if (ai.ready) {
          chip.textContent = "已就绪";
          chip.classList.add("on");
        } else if (!models.length) {
          chip.textContent = "未配置";
          chip.classList.remove("on");
        } else {
          chip.textContent = "待完善";
          chip.classList.remove("on");
        }
      }
      if (hint) {
        hint.textContent = hintText;
        hint.classList.toggle("is-warn", !ai.ready);
      }
    }
  }

  function renderUnipusTts(state) {
    const tts = state.unipus_tts || {};
    const engine = String(tts.engine || "local");
    const models = Array.isArray(tts.models) ? tts.models : [];
    const selectedId = engine === "ai" ? String(tts.extension_id || "") : "";
    const items = [{ value: "", label: "本地语音（系统语音，免费）" }];
    for (const ext of models) {
      items.push({
        value: String(ext.id || ""),
        label: String(ext.name || "语音模型") + (ext.model ? " · " + ext.model : "") + (ext.ready ? "" : "（未配置完整）"),
        meta: ext.ready ? "" : "待完善",
      });
    }
    if (engine === "ai" && selectedId && !models.some((ext) => String(ext.id || "") === selectedId)) {
      items.push({ value: selectedId, label: "语音模型已删除或不可用", meta: "待完善" });
    } else if (engine === "ai" && !selectedId && tts.legacy) {
      items.push({ value: "__legacy__", label: "AI 语音合成 · " + (tts.model || "旧配置") });
    }
    const current = engine === "ai" ? (selectedId || (tts.legacy ? "__legacy__" : "")) : "";
    const dropdown = $("unipusTtsDropdown");
    const disabled = !!state.running;
    const signature = JSON.stringify(items) + "|" + current + "|" + (disabled ? "1" : "0");
    if (dropdown && dropdown.dataset.sig !== signature) {
      dropdown.dataset.sig = signature;
      setDropdownOptions("unipusTtsDropdown", items, current, disabled);
    }
    const chip = $("unipusTtsChip");
    if (chip) {
      chip.textContent = engine === "ai" ? (tts.ready ? "已就绪" : "待完善") : "本地生成";
      chip.classList.toggle("on", engine !== "ai" || !!tts.ready);
    }
    const hint = $("unipusTtsHint");
    if (hint) {
      hint.textContent = engine === "ai"
        ? "语音题将使用所选 AI 语音模型合成发音并注入作答；可到「设置 → 扩展 → AI 扩展 → 添加扩展 → 语音模型」添加更多语音模型。"
        : "语音题会使用本地系统英文语音合成发音并注入作答；也可在「设置 → 扩展 → AI 扩展」添加 TTS 语音模型。";
    }
  }

  function renderAccount(state) {
    const isUmooc = state.active_module === "ulearning";
    const isUnipus = state.active_module === "unipus";
    const isCredential = isUmooc || isUnipus;
    const ok = !!state.logged_in;
    const moduleName = state.module_name || "智慧职教";
    $("accountCard").hidden = isCredential;
    $("loginLogCard").hidden = isCredential;
    $("umoocCard").hidden = !isUmooc;
    $("umoocLogCard").hidden = !isUmooc;
    $("unipusCard").hidden = !isUnipus;
    $("unipusLogCard").hidden = !isUnipus;

    if (isUnipus) {
      const saved = !!state.credentials_saved;
      const profile = state.profile || {};
      const profileOk = saved && !!profile.ok && !!profile.name;
      const displayName = profileOk ? String(profile.name) : "";
      const avatarUrl = saved ? String(profile.avatar_url || "") : "";
      const img = $("unipusAvatarImg");
      const fallback = $("unipusAvatarFallback");
      const showPhoto = !!avatarUrl && app.avatarFailedSrc !== avatarUrl;
      img.hidden = !showPhoto;
      fallback.hidden = showPhoto;
      if (showPhoto) {
        if (img.getAttribute("src") !== avatarUrl) img.setAttribute("src", avatarUrl);
        img.alt = displayName ? (displayName + "的头像") : "头像";
      } else if (img.getAttribute("src")) {
        img.removeAttribute("src");
        img.alt = "";
      }
      fallback.textContent = displayName ? Array.from(displayName)[0] : "U";
      $("unipusAvatar").classList.toggle("ok", saved);
      $("unipusAvatar").classList.toggle("has-photo", showPhoto);
      $("unipusChip").textContent = profileOk ? "已同步" : (saved ? "已保存" : "未保存");
      $("unipusChip").classList.toggle("ok", saved);
      if (!app.unipusDirty && document.activeElement !== $("unipusUser")) {
        $("unipusUser").value = state.unipus_username || "";
      }
      $("unipusPass").placeholder = saved ? "已保存，留空则不修改" : "请输入 U校园密码";
      if (displayName) {
        $("unipusTitle").textContent = displayName;
        $("unipusDesc").textContent = "U校园（旧版）· 学生主页资料已同步";
      } else if (saved && profile.loading) {
        $("unipusTitle").textContent = "U校园账号";
        $("unipusDesc").textContent = "正在静默登录并同步学生主页头像、姓名与课程…";
      } else if (saved && profile.error) {
        $("unipusTitle").textContent = "U校园账号";
        $("unipusDesc").textContent = "资料与课程同步失败 · " + profile.error;
      } else {
        $("unipusTitle").textContent = saved ? "U校园账号" : "尚未保存账号";
        $("unipusDesc").textContent = saved
          ? "账号密码保存在本机；点击「刷新」可重新静默登录并同步资料。"
          : "账号密码保存在本机；保存后会静默登录 U校园（旧版），读取学生主页头像、姓名与课程列表。";
      }
      $("unipusHint").textContent = saved
        ? (profile.loading
          ? "正在静默登录 U校园并同步学生主页与课程，请稍候…"
          : (profile.error
            ? ("同步失败 · " + profile.error + "。可点击课程区「刷新」重试。")
            : "账号已保存。启动浏览器会自动登录 U校园，并对已选课程自动答题。"))
        : "保存后会静默登录 U校园（旧版），自动同步学生主页头像、姓名与课程列表。";
      $("statLogin").textContent = saved ? "已保存" : "未保存";
      $("accountBadge").classList.toggle("show", !saved);
      if ($("panel-account").classList.contains("active")) {
        $("pageSub").textContent = "U校园账号保存在本机，保存后会静默同步学生主页与课程。";
      }
      $("saveUnipusBtn").disabled = !!state.running;
      $("clearUnipusBtn").disabled = !!state.running;
      renderUnipusAi(state);
      renderUnipusTts(state);
      return;
    }

    if (isUmooc) {
      const saved = !!state.credentials_saved;
      const profile = state.profile || {};
      const profileOk = saved && !!profile.ok && !!profile.name;
      const displayName = profileOk ? String(profile.name) : "";
      const avatarUrl = saved ? String(profile.avatar_url || "") : "";
      const img = $("umoocAvatarImg");
      const fallback = $("umoocAvatarFallback");
      const showPhoto = !!avatarUrl && app.avatarFailedSrc !== avatarUrl;
      img.hidden = !showPhoto;
      fallback.hidden = showPhoto;
      if (showPhoto) {
        if (img.getAttribute("src") !== avatarUrl) img.setAttribute("src", avatarUrl);
        img.alt = displayName ? `${displayName}的头像` : "头像";
      } else if (img.getAttribute("src")) {
        img.removeAttribute("src");
        img.alt = "";
      }
      fallback.textContent = displayName ? Array.from(displayName)[0] : "优";
      $("umoocAvatar").classList.toggle("ok", saved);
      $("umoocAvatar").classList.toggle("has-photo", showPhoto);
      $("umoocChip").textContent = profileOk ? "已同步" : (saved ? "已保存" : "未保存");
      $("umoocChip").classList.toggle("ok", saved);
      if (!app.umoocDirty && document.activeElement !== $("umoocUser")) {
        $("umoocUser").value = state.umooc_username || "";
      }
      $("umoocPass").placeholder = saved ? "已保存，留空则不修改" : "请输入优学院密码";
      if (displayName) {
        const orgText = String(profile.school || "").trim();
        $("umoocTitle").textContent = displayName;
        $("umoocDesc").textContent = orgText
          ? (orgText.includes("优学院") ? orgText : `${orgText} · 优学院`)
          : "个人中心资料已同步";
      } else if (saved && profile.loading) {
        $("umoocTitle").textContent = "优学院账号";
        $("umoocDesc").textContent = "正在静默登录并同步个人中心头像、姓名与课程…";
      } else if (saved && profile.error) {
        $("umoocTitle").textContent = "优学院账号";
        $("umoocDesc").textContent = `个人中心与课程同步失败 · ${profile.error}`;
      } else {
        $("umoocTitle").textContent = saved ? "优学院账号" : "尚未保存账号";
        $("umoocDesc").textContent = saved
          ? "账号密码保存在本机；点击「刷新」可重新静默登录并同步资料。"
          : "账号密码保存在本机；保存后会静默登录一次，读取个人中心头像、姓名与课程列表。";
      }
      $("umoocHint").textContent = saved
        ? (profile.loading
          ? "正在静默登录优学院并同步个人中心与课程，请稍候…"
          : (profile.error
            ? `同步失败 · ${profile.error}。可点击课程区「刷新」重试。`
            : "账号已保存。启动浏览器会自动登录，并进入已选课程自动学习未完成专题。"))
        : "保存后会静默登录优学院，自动同步个人中心头像、姓名与课程列表。";
      $("statLogin").textContent = saved ? "已保存" : "未保存";
      $("accountBadge").classList.toggle("show", !saved);
      if ($("panel-account").classList.contains("active")) {
        $("pageSub").textContent = "优学院账号保存在本机，保存后会静默同步个人中心与课程。";
      }
      $("saveUmoocBtn").disabled = !!state.running;
      $("clearUmoocBtn").disabled = !!state.running;
      renderUnipusAi(state);
      return;
    }

    $("accountBadge").classList.toggle("show", !ok);
    const profile = state.profile || {};
    const profileOk = ok && !!profile.ok && !!profile.name;
    const displayName = profileOk ? String(profile.name) : "";
    const avatarUrl = ok ? String(profile.avatar_url || "") : "";
    const avatarImg = $("avatarImg");
    const avatarFallback = $("avatarFallback");
    const showPhoto = !!avatarUrl && app.avatarFailedSrc !== avatarUrl;
    avatarImg.hidden = !showPhoto;
    avatarFallback.hidden = showPhoto;
    if (showPhoto) {
      if (avatarImg.getAttribute("src") !== avatarUrl) avatarImg.setAttribute("src", avatarUrl);
      avatarImg.alt = displayName ? `${displayName}的头像` : "头像";
    } else if (avatarImg.getAttribute("src")) {
      avatarImg.removeAttribute("src");
      avatarImg.alt = "";
    }
    avatarFallback.textContent = ok ? (displayName ? Array.from(displayName)[0] : "已") : "未";
    $("avatar").classList.toggle("ok", ok);
    $("avatar").classList.toggle("has-photo", showPhoto);
    if (displayName) {
      $("accountTitle").textContent = displayName;
      const profileMeta = [profile.school, profile.class_name, profile.grade_name].filter(Boolean);
      $("accountDesc").textContent = profileMeta.length
        ? profileMeta.join(" · ")
        : `已登录${moduleName}，个人中心资料已同步。`;
    } else if (ok && profile.loading) {
      $("accountTitle").textContent = `已登录${moduleName}`;
      $("accountDesc").textContent = "正在同步个人中心资料与学习空间课程…";
    } else if (ok && profile.error) {
      $("accountTitle").textContent = `已登录${moduleName}`;
      $("accountDesc").textContent = `个人中心资料同步失败 · ${profile.error}`;
    } else {
      $("accountTitle").textContent = ok ? `已登录${moduleName}` : `尚未登录${moduleName}`;
      $("accountDesc").textContent = ok
        ? `${moduleName}账号会话已保存在本机浏览器配置里，启动时直接进入课程选择。`
        : `登录${moduleName}后会把账号会话保存在本机浏览器配置里，不保存密码。`;
    }
    $("accountChip").textContent = ok ? "已登录" : "未登录";
    $("accountChip").classList.toggle("ok", ok);
    $("statLogin").textContent = ok ? "已登录" : "未登录";
    $("loginBtn").disabled = !!state.login_running || !!state.running;
    $("reloginBtn").disabled = !!state.login_running || !!state.running;
    if (state.login_running) {
      $("loginBtn").textContent = "等待扫码…";
    } else {
      $("loginBtn").textContent = `扫码登录${moduleName}`;
    }
    if (state.login_error && state.login_error !== app.lastLoginError) {
      app.lastLoginError = state.login_error;
      toast(state.login_error, 4200);
    }
  }

  function courseInitial(name) {
    const text = String(name || "").trim();
    return text ? Array.from(text)[0] : "课";
  }

  function courseTileHtml(course, index, selectedId, mode) {
    const isUmooc = mode === "ulearning";
    const isUnipus = mode === "unipus";
    const cover = String(course.cover || "");
    const name = String(course.name || "未命名课程");
    const title = escapeHtml(name);
    const cls = escapeHtml(course.class_name || "—");
    const teacher = escapeHtml(course.teacher || "—");
    const termText = String(course.term || "");
    const selected = String(course.id) === String(selectedId);
    const fallback = escapeHtml(courseInitial(name));
    const teacherLabel = isUmooc ? "教师" : "主持教师";
    const statusText = escapeHtml(course.status || "—");
    const groupText = escapeHtml(course.group || "—");
    const coverHtml = cover
      ? `<img src="${escapeHtml(cover)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">`
      : "";
    const termRow = termText
      ? `<span class="course-row"><span>学期</span><strong title="${escapeHtml(termText)}">${escapeHtml(termText)}</strong></span>`
      : "";
    const metaRows = isUnipus
      ? `<span class="course-row"><span>状态</span><strong title="${statusText}">${statusText}</strong></span>
          <span class="course-row"><span>分组</span><strong title="${groupText}">${groupText}</strong></span>`
      : `<span class="course-row"><span>${teacherLabel}</span><strong title="${teacher}">${teacher}</strong></span>
          ${termRow}`;
    return `<button class="course-tile${selected ? " selected" : ""}" type="button" role="radio" aria-checked="${selected ? "true" : "false"}" data-course-id="${escapeHtml(course.id)}" style="--tile-index:${index}">
      <span class="course-cover">
        <span class="course-cover-fallback" aria-hidden="true">${fallback}</span>
        ${coverHtml}
        <span class="course-picked" aria-hidden="true">已选</span>
      </span>
      <span class="course-body">
        <strong class="course-title" title="${title}">${title}</strong>
        <span class="course-meta">
          <span class="course-row"><span>班级</span><strong title="${cls}">${cls}</strong></span>
          ${metaRows}
        </span>
      </span>
    </button>`;
  }

  function renderCourses(state) {
    const card = $("courseCard");
    if (!card) return;
    const isUmooc = state.active_module === "ulearning";
    const isUnipus = state.active_module === "unipus";
    const isCredential = isUmooc || isUnipus;
    card.hidden = false;
    const ok = isCredential ? !!state.credentials_saved : !!state.logged_in;
    const profile = state.profile || {};
    const courses = Array.isArray(state.courses) ? state.courses : [];
    const selected = state.selected_course || {};
    const selectedId = String(selected.id || "");
    const loading = !!profile.loading;
    const error = String(profile.error || "");
    const hasCourses = courses.length > 0;
    const showSkeleton = ok && loading && !hasCourses;
    const showGrid = ok && hasCourses;
    let stateText = "";
    let showState = false;
    let stateError = false;
    let showRetry = false;
    if (!ok) {
      stateText = isUmooc
        ? "保存优学院账号密码后会自动同步个人中心头像、姓名与课程列表。"
        : (isUnipus
          ? "保存 U校园账号密码后会自动同步学生主页头像、姓名与课程列表。"
          : "登录智慧职教后会自动同步个人中心的头像、姓名与学习空间课程。");
      showState = true;
    } else if (!hasCourses && loading) {
      showState = false;
    } else if (!hasCourses && error) {
      stateText = `课程同步失败 · ${error}`;
      showState = true;
      stateError = true;
      showRetry = true;
    } else if (!hasCourses) {
      stateText = isUmooc
        ? "课程列表暂无课程，稍后点「刷新」重试。"
        : (isUnipus ? "学生主页暂无课程，稍后点「刷新」重试。" : "学习空间暂无课程，稍后点「刷新」重试。");
      showState = true;
      showRetry = true;
    }
    $("courseSkeleton").hidden = !showSkeleton;
    $("courseState").hidden = !showState;
    $("courseState").classList.toggle("is-error", stateError);
    $("courseStateText").textContent = stateText;
    $("retryCoursesBtn").hidden = !showRetry;
    $("retryCoursesBtn").disabled = loading;
    $("courseGrid").hidden = !showGrid;
    $("refreshCoursesBtn").disabled = !ok || loading;
    $("refreshCoursesBtn").textContent = loading ? "同步中…" : "刷新";
    $("courseCountChip").textContent = hasCourses ? `${courses.length} 门` : "0 门";
    const sourceLabel = isUmooc
      ? "优学院个人中心与课程列表"
      : (isUnipus ? "U校园学生主页" : "智慧职教个人中心与学习空间");
    $("courseSub").textContent = ok
      ? (hasCourses ? `同步自${sourceLabel}，点击卡片选择要学习的课程。` : `同步自${sourceLabel}。`)
      : (isUmooc
        ? "保存优学院账号密码后自动读取个人中心与课程列表。"
        : (isUnipus
          ? "保存 U校园账号密码后自动读取学生主页与课程列表。"
          : "登录后自动读取个人中心头像、姓名与学习空间课程。"));
    const grid = $("courseGrid");
    if (showGrid) {
      const displayList = courses.map((course) => ({
        id: course.id || "",
        name: course.name || "",
        class_name: course.class_name || "",
        teacher: course.teacher || "",
        term: course.term || "",
        cover: course.cover || "",
        status: course.status || "",
        group: course.group || "",
      }));
      const listKey = (isUmooc ? "umooc:" : (isUnipus ? "unipus:" : "zjy:")) + JSON.stringify(displayList);
      const tileMode = state.active_module || "zjy";
      if (app.coursesDataKey !== listKey || !grid.children.length) {
        app.coursesDataKey = listKey;
        grid.innerHTML = displayList.map((course, index) => courseTileHtml(course, index, selectedId, tileMode)).join("");
        grid.classList.remove("animate-in");
        if (!reducedMotion() && app.materialLevel !== "none") {
          void grid.offsetWidth;
          grid.classList.add("animate-in");
        }
      } else {
        grid.querySelectorAll(".course-tile").forEach((tile) => {
          const active = String(tile.dataset.courseId || "") === selectedId;
          tile.classList.toggle("selected", active);
          tile.setAttribute("aria-checked", active ? "true" : "false");
        });
      }
    } else if (app.coursesDataKey) {
      app.coursesDataKey = "";
      grid.innerHTML = "";
      grid.classList.remove("animate-in");
    }
    let foot = "";
    let footWarn = false;
    if (ok && hasCourses) {
      if (selectedId && selected.name) {
        foot = state.running
          ? `已选《${selected.name}》；当前任务运行中，修改选择会在下次启动时生效。`
          : (isUmooc
            ? `已选《${selected.name}》，启动后将自动登录并学习该课程的未完成专题。`
            : (isUnipus
              ? `已选《${selected.name}》，启动后将自动登录 U校园并进入该课程自动答题。`
              : `已选《${selected.name}》，启动浏览器后将自动进入该课程学习。`));
      } else {
        foot = "点击课程卡片即可选择；未选择时启动后可在浏览器中手动挑选课程。";
      }
      if (loading) foot = `正在刷新课程列表… ${foot}`;
      if (profile.fetched_text) foot += ` 上次同步 ${profile.fetched_text}`;
      if (error) {
        foot = `刷新失败 · ${error}。${foot}`;
        footWarn = true;
      }
    }
    $("courseFoot").hidden = !foot;
    $("courseFoot").textContent = foot;
    $("courseFoot").classList.toggle("is-warn", footWarn);
  }

  function renderDashboard(state) {
    const running = !!state.running;
    const isUmooc = state.active_module === "ulearning";
    const isUnipus = state.active_module === "unipus";
    const isCredential = isUmooc || isUnipus;
    const ready = isCredential ? !!state.credentials_saved : !!state.logged_in;
    const profileLoading = !!state.profile?.loading;
    const aiReady = !isUnipus || !!state.unipus_ai?.ready;
    $("startBtn").disabled = !ready || running || (!isCredential && !!state.login_running) || (isCredential && profileLoading) || (isUnipus && !aiReady);
    $("stopBtn").disabled = !running;
    swapText($("statZoom"), `${state.config?.default_zoom ?? 33}%`);
    swapText($("statRate"), `${Number(state.config?.rate ?? 3.65).toFixed(2)}×`);
    swapText($("heroRate"), `${Number(state.config?.rate ?? 3.65).toFixed(2)}×`);
    swapText($("heroZoom"), `${state.config?.default_zoom ?? 33}%`);
    const activeModule = state.active_module || "zjy";
    swapText($("statExt"), String((state.extensions || [])
      .filter((ext) => ext.enabled && ext.enabled[activeModule]).length));
    $("runStateChip").textContent = running ? "运行中" : "待命";
    $("runStateChip").classList.toggle("on", running);
    const selected = state.selected_course || {};
    const selectedName = selected.name ? String(selected.name) : "";
    $("heroTarget").hidden = !selectedName;
    if (selectedName) {
      $("heroTarget").textContent = `已选：${selectedName}`;
      $("heroTarget").title = selected.class_name ? `${selectedName} · ${selected.class_name}` : selectedName;
    }
    if (!ready) {
      $("heroHint").textContent = isUmooc
        ? "请先到「账号」输入并保存优学院账号密码，保存后即可启动浏览器。"
        : (isUnipus
          ? "请先到「账号」输入并保存 U校园账号密码，保存后即可启动浏览器。"
          : `请先到「账号」完成${state.module_name || "智慧职教"}登录，登录成功后即可启动浏览器。`);
    } else if (!isCredential && state.login_running) {
      $("heroHint").textContent = "扫码登录已开启，请在弹窗中扫码；成功后启动按钮会启用。";
    } else if (running) {
      $("heroHint").textContent = "自动化浏览器正在运行；需要停止时点右侧「停止」。";
    } else if (isUmooc) {
      if (profileLoading) {
        $("heroHint").textContent = "正在静默登录并同步优学院个人中心与课程，完成后即可启动。";
      } else if (selectedName) {
        $("heroHint").textContent = `将学习《${selectedName}》，启动后自动登录优学院并进入未完成专题。`;
      } else {
        $("heroHint").textContent = "账号已保存。启动后自动登录优学院并自动完成未完成专题；未选择课程时可在浏览器中挑选。";
      }
    } else if (isUnipus) {
      if (profileLoading) {
        $("heroHint").textContent = "正在静默登录并同步 U校园学生主页与课程，完成后即可启动。";
      } else if (!aiReady) {
        $("heroHint").textContent = "请先到「设置 → 扩展 → AI 扩展」配置答题模型（API 地址、API Key 和模型）。";
      } else if (selectedName) {
        $("heroHint").textContent = `将学习《${selectedName}》，启动后自动登录 U校园并开始 AI 自动答题。`;
      } else {
        $("heroHint").textContent = "账号与 AI 模型已就绪。启动后自动登录 U校园；未选择课程时可在浏览器中挑选。";
      }
    } else if (selectedName) {
      $("heroHint").textContent = `将学习《${selectedName}》，启动后自动进入该课程并继续未完成模块。`;
    } else {
      $("heroHint").textContent = "已登录，可以启动浏览器。可在「账号」选择课程，或启动后在浏览器里手动选择。";
    }
  }

  function paintLogPanel(logEl, chipEl, text, chipText, chipState, resetToken) {
    if (!logEl) return;
    const prevText = logEl.textContent;
    const textChanged = prevText !== text;
    const visible = logEl.clientHeight > 0;
    const nearBottom = logEl.scrollTop + logEl.clientHeight >= logEl.scrollHeight - 40;
    if (textChanged) logEl.textContent = text;
    const newRun = textChanged && !!resetToken
      && text.includes(resetToken) && !prevText.includes(resetToken);
    if (!logEl._rendered) {
      if (visible) {
        logEl.scrollTop = logEl.scrollHeight;
        logEl._rendered = true;
        logEl._pendingBottom = false;
      } else if (textChanged) {
        logEl._pendingBottom = true;
      }
    } else if (!visible) {
      if (textChanged) logEl._pendingBottom = true;
    } else if (textChanged || logEl._pendingBottom) {
      if (nearBottom || newRun || logEl._pendingBottom) logEl.scrollTop = logEl.scrollHeight;
      logEl._pendingBottom = false;
    }
    if (chipEl) {
      chipEl.textContent = chipText;
      chipEl.classList.toggle("on", chipState === "on");
      chipEl.classList.toggle("live", chipState === "live");
    }
  }

  function renderLogs(state) {
    const log = $("runLog");
    const nearBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 40;
    const text = (state.logs || []).join("\n") || "等待启动…";
    if (log.textContent !== text) log.textContent = text;
    if (nearBottom) log.scrollTop = log.scrollHeight;

    const loginOk = !!state.logged_in;
    const loginProfile = state.profile || {};
    const loginLogs = Array.isArray(state.login_logs) ? state.login_logs : [];
    const loginPlaceholder = loginOk
      ? (loginProfile.loading ? "正在同步个人中心资料与课程…" : "暂无运行日志。")
      : "点击「扫码登录智慧职教」后，这里会显示登录与同步的运行日志。";
    let loginChipText = "未登录";
    let loginChipState = "";
    if (state.login_running) {
      loginChipText = "待扫码";
      loginChipState = "live";
    } else if (loginOk && loginProfile.loading) {
      loginChipText = "同步中";
      loginChipState = "live";
    } else if (loginOk && loginProfile.error) {
      loginChipText = "同步失败";
    } else if (loginOk && loginProfile.ok) {
      loginChipText = "已同步";
      loginChipState = "on";
    } else if (loginOk) {
      loginChipText = "已登录";
      loginChipState = "on";
    }
    paintLogPanel(
      $("loginLog"), $("loginChip"),
      loginLogs.join("\n") || loginPlaceholder,
      loginChipText, loginChipState, "正在获取智慧职教登录二维码"
    );

    const umoocLog = $("umoocLog");
    if (umoocLog) {
      const umoocSaved = !!state.credentials_saved;
      const profile = state.profile || {};
      const umoocLogs = Array.isArray(state.umooc_logs) ? state.umooc_logs : [];
      const umoocPlaceholder = umoocSaved
        ? ((profile.loading || state.umooc_syncing) ? "正在准备登录与同步…" : "暂无同步日志。")
        : "保存账号后，这里会显示登录与同步的运行日志。";
      let umoocChipText = "未开始";
      let umoocChipState = "";
      if (umoocSaved && (profile.loading || state.umooc_syncing)) {
        umoocChipText = "同步中";
        umoocChipState = "live";
      } else if (profile.error) {
        umoocChipText = "同步失败";
      } else if (profile.ok && umoocSaved) {
        umoocChipText = "已同步";
        umoocChipState = "on";
      } else if (umoocSaved) {
        umoocChipText = "等待同步";
      }
      paintLogPanel(
        umoocLog, $("umoocLogChip"),
        umoocLogs.join("\n") || umoocPlaceholder,
        umoocChipText, umoocChipState, "开始同步优学院账号"
      );
    }

    const unipusLog = $("unipusLog");
    if (unipusLog) {
      const unipusSaved = !!state.credentials_saved;
      const profile = state.profile || {};
      const unipusLogs = Array.isArray(state.unipus_logs) ? state.unipus_logs : [];
      const unipusPlaceholder = unipusSaved
        ? ((profile.loading || state.unipus_syncing) ? "正在准备登录与同步…" : "暂无同步日志。")
        : "保存账号后，这里会显示登录与同步的运行日志。";
      let unipusChipText = "未开始";
      let unipusChipState = "";
      if (unipusSaved && (profile.loading || state.unipus_syncing)) {
        unipusChipText = "同步中";
        unipusChipState = "live";
      } else if (profile.error) {
        unipusChipText = "同步失败";
      } else if (profile.ok && unipusSaved) {
        unipusChipText = "已同步";
        unipusChipState = "on";
      } else if (unipusSaved) {
        unipusChipText = "等待同步";
      }
      paintLogPanel(
        unipusLog, $("unipusLogChip"),
        unipusLogs.join("\n") || unipusPlaceholder,
        unipusChipText, unipusChipState, "开始同步U校园账号"
      );
    }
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

  const EXT_TITLES = { home: "扩展", browser: "浏览器扩展", ai: "AI 扩展", aiAdd: "添加模型", aiEditor: "自定义模型" };
  const EXT_PARENT = { browser: "home", ai: "home", aiAdd: "ai", aiEditor: "ai" };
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
      home: "extViewHome", browser: "extViewBrowser", ai: "extViewAi",
      aiAdd: "extViewAiAdd", aiEditor: "extViewAiEditor",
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
      window.requestAnimationFrame(refreshSegmentedIndicators);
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
    { id: "openai", label: "OpenAI", glyph: "AI", color: "#0f9d7c", bg: "#f1f5f4", icon: "/assets/ai-icons/openai.svg", hosts: ["api.openai.com"] },
    { id: "anthropic", label: "Anthropic Claude", glyph: "C", color: "#c96442", bg: "#fbf1ec", icon: "/assets/ai-icons/anthropic.svg", hosts: ["api.anthropic.com"] },
    { id: "gemini", label: "Google Gemini", glyph: "G", color: "#3b78e7", bg: "#f0f5ff", icon: "/assets/ai-icons/gemini.svg", hosts: ["generativelanguage.googleapis.com"] },
    { id: "deepseek", label: "DeepSeek", glyph: "DS", color: "#4d6bfe", bg: "#eef2ff", icon: "/assets/ai-icons/deepseek.svg", hosts: ["api.deepseek.com"] },
    { id: "qwen", label: "通义千问", glyph: "通", color: "#5b55d6", bg: "#f2efff", icon: "/assets/ai-icons/qwen.svg", hosts: ["dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com"] },
    { id: "moonshot", label: "Kimi 月之暗面", glyph: "K", color: "#3f4ea8", bg: "#f2f4f8", icon: "/assets/ai-icons/kimi.svg", hosts: ["api.moonshot.cn", "api.moonshot.ai"] },
    { id: "zhipu", label: "智谱 GLM", glyph: "智", color: "#3458d6", bg: "#eef3ff", icon: "/assets/ai-icons/zhipu.svg", hosts: ["open.bigmodel.cn"] },
    { id: "doubao", label: "豆包 · 火山方舟", glyph: "豆", color: "#2f6bff", bg: "#eef4ff", icon: "/assets/ai-icons/doubao.svg", hosts: ["ark.cn-beijing.volces.com", "ark.cn-shanghai.volces.com", "volces.com"] },
    { id: "hunyuan", label: "腾讯混元", glyph: "混", color: "#0b5fd8", bg: "#eaf5ff", icon: "/assets/ai-icons/hunyuan.svg", hosts: ["api.hunyuan.cloud.tencent.com"] },
    { id: "ernie", label: "百度文心", glyph: "文", color: "#3b4fe0", bg: "#eef4ff", icon: "/assets/ai-icons/wenxin.svg", hosts: ["qianfan.baidubce.com", "aip.baidubce.com"] },
    { id: "spark", label: "讯飞星火", glyph: "星", color: "#0d63e8", bg: "#eef4ff", icon: "/assets/ai-icons/spark.svg", hosts: ["spark-api-open.xf-yun.com"] },
    { id: "minimax", label: "MiniMax", glyph: "M", color: "#e0532f", bg: "#fff1f2", icon: "/assets/ai-icons/minimax.svg", hosts: ["api.minimax.chat", "api.minimaxi.com"] },
    { id: "siliconflow", label: "硅基流动", glyph: "SF", color: "#5a57d6", bg: "#f2efff", icon: "/assets/ai-icons/siliconflow.svg", hosts: ["api.siliconflow.cn"] },
    { id: "openrouter", label: "OpenRouter", glyph: "OR", color: "#4f46e5", bg: "#f3efff", icon: "/assets/ai-icons/openrouter.svg", hosts: ["openrouter.ai"] },
    { id: "azure", label: "Azure OpenAI", glyph: "Az", color: "#0b74c4", bg: "#eaf4ff", icon: "/assets/ai-icons/azure.svg", hosts: [".openai.azure.com"] },
    { id: "groq", label: "Groq", glyph: "Gq", color: "#e0503a", bg: "#fff1ed", icon: "/assets/ai-icons/groq.svg", hosts: ["api.groq.com"] },
    { id: "xai", label: "xAI", glyph: "X", color: "#3a3f4a", bg: "#f1f2f4", icon: "/assets/ai-icons/xai.svg", hosts: ["api.x.ai"] },
    { id: "mistral", label: "Mistral", glyph: "Mi", color: "#ea5a1f", bg: "#fff6e8", icon: "/assets/ai-icons/mistral.svg", hosts: ["api.mistral.ai"] },
    { id: "ollama", label: "Ollama 本地", glyph: "Ol", color: "#566072", bg: "#f3f4f5", icon: "/assets/ai-icons/ollama.svg", hosts: ["localhost:11434", "127.0.0.1:11434"] },
    { id: "elevenlabs", label: "ElevenLabs", glyph: "EL", color: "#1f2937", bg: "#f3f4f6", hosts: ["api.elevenlabs.io"] },
    { id: "deepgram", label: "Deepgram", glyph: "DG", color: "#0f766e", bg: "#ecfdf5", hosts: ["api.deepgram.com"] },
    { id: "azure_tts", label: "Azure AI Speech", glyph: "Az", color: "#0b74c4", bg: "#eaf4ff", icon: "/assets/ai-icons/azure.svg", hosts: [".tts.speech.microsoft.com", "speech.platform.bing.com"] },
  ];
  const AI_DEFAULT_PROMPT = "仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里";
  const aiEditor = {
    id: "", vendorId: "", kind: "chat", providerType: "api", effort: "medium",
    customName: "自定义模型", detectedModels: [], detecting: false,
  };
  let aiExtSignatureValue = "";
  let aiPresetSelected = "";
  let aiPresetRegion = "all";
  let aiPresetKind = "chat";

  function aiDefaultPrompt() {
    return String(app.state?.ai_default_prompt || AI_DEFAULT_PROMPT);
  }

  function findVendor(id) {
    return AI_VENDORS.find((vendor) => vendor.id === id) || null;
  }

  function paintVendorBadge(badge, vendor) {
    if (!badge) return;
    badge.classList.remove("has-logo");
    badge.classList.toggle("is-unknown", !vendor);
    badge.style.removeProperty("--vendor-bg");
    badge.style.removeProperty("--vendor-color");
    badge.innerHTML = "";
    if (!vendor) {
      badge.textContent = "AI";
      return;
    }
    badge.style.setProperty("--vendor-color", vendor.color || "#6b7280");
    badge.style.setProperty("--vendor-bg", vendor.bg || "#ffffff");
    if (!vendor.icon) {
      badge.textContent = vendor.glyph || "AI";
      return;
    }
    badge.classList.add("has-logo");
    const img = document.createElement("img");
    img.alt = "";
    img.decoding = "async";
    img.src = vendor.icon;
    img.addEventListener("error", () => {
      badge.classList.remove("has-logo");
      badge.textContent = vendor.glyph || "AI";
    });
    badge.appendChild(img);
  }

  function detectVendor(apiBase, includeWeb = false) {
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
      if (vendor.web && !includeWeb) continue;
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

  function applyAiEditorMode(providerType) {
    const isTts = aiEditor.kind === "tts";
    aiEditor.providerType = providerType === "web" && !isTts ? "web" : "api";
    const isWeb = aiEditor.providerType === "web";
    const fields = $("aiApiFields");
    if (fields) fields.hidden = isWeb;
    const notice = $("aiWebNotice");
    if (notice) notice.hidden = !isWeb;
    const voiceField = $("aiVoiceField");
    if (voiceField) voiceField.hidden = !isTts;
    const effortField = $("aiEffortField");
    if (effortField) effortField.hidden = isTts;
    const promptField = $("aiPromptField");
    if (promptField) promptField.hidden = isTts;
    const modelLabel = $("aiModelLabel");
    if (modelLabel) modelLabel.textContent = isTts ? "语音模型" : "模型";
    const win = $("extWindow");
    if (win) win.dataset.editorMode = isWeb ? "web" : (isTts ? "tts" : "api");
    refreshAiEditorTitle();
  }

  function applyAiEditorVendor(vendor) {
    aiEditor.vendorId = vendor ? vendor.id : "";
    paintVendorBadge($("aiEditorBadge"), vendor);
    const nameInput = $("aiNameInput");
    if (!nameInput) return;
    if (aiEditor.providerType === "web") {
      nameInput.value = vendor ? vendor.label : (aiEditor.customName || "自定义模型");
      nameInput.disabled = true;
      $("aiEditorHint").textContent = "免费网页版 · 无需 API Key · 正确率不保证";
    } else if (vendor) {
      nameInput.value = vendor.label;
      nameInput.disabled = true;
      $("aiEditorHint").textContent = (aiEditor.kind === "tts" ? "语音合成模型 · 已识别厂商「" : "已识别厂商「") + vendor.label + "」，名称不可修改";
    } else {
      nameInput.disabled = false;
      if (document.activeElement !== nameInput) {
        nameInput.value = aiEditor.customName || "自定义模型";
      }
      $("aiEditorHint").textContent = aiEditor.kind === "tts" ? "语音合成模型 · 未识别厂商，可自定义名称" : "未识别厂商，可自定义名称";
    }
    refreshAiEditorTitle();
  }

  function setAiDetectStatus(text, kind = "") {
    const node = $("aiDetectStatus");
    if (!node) return;
    node.textContent = text || "";
    node.classList.toggle("is-error", kind === "error");
    node.classList.toggle("is-ok", kind === "ok");
  }

  function resetAiDetectState(clearStatus = true) {
    aiEditor.detectedModels = [];
    aiEditor.detecting = false;
    const button = $("aiDetectModelsBtn");
    if (button) {
      button.disabled = false;
      button.textContent = "自动识别（模型）";
    }
    const chips = $("aiModelChips");
    if (chips) {
      chips.hidden = true;
      chips.innerHTML = "";
    }
    if (clearStatus) setAiDetectStatus("");
  }

  function renderModelChips(models) {
    const box = $("aiModelChips");
    if (!box) return;
    const list = Array.isArray(models) ? models : [];
    if (!list.length) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    const current = String($("aiModelInput").value || "").trim();
    box.hidden = false;
    box.innerHTML = list.map((name) => {
      const active = name === current;
      const safe = escapeHtml(name);
      return '<button type="button" class="ai-model-chip' + (active ? " active" : "") +
        '" data-model="' + safe + '" title="' + safe + '">' + safe + "</button>";
    }).join("");
  }

  function syncModelChipActive() {
    const current = String($("aiModelInput").value || "").trim();
    document.querySelectorAll("#aiModelChips .ai-model-chip").forEach((chip) => {
      chip.classList.toggle("active", String(chip.dataset.model || "") === current);
    });
  }

  function fillAiEditor(ext) {
    const vendorById = findVendor(ext.vendor);
    const kind = ext.kind === "tts" ? "tts" : "chat";
    const isWeb = kind !== "tts" && (ext.provider_type === "web" || !!(vendorById && vendorById.web));
    aiEditor.id = ext.id;
    aiEditor.kind = kind;
    aiEditor.providerType = isWeb ? "web" : "api";
    aiEditor.effort = EFFORT_LABELS[ext.reasoning_effort] ? ext.reasoning_effort : "medium";
    aiEditor.detectedModels = [];
    aiEditor.detecting = false;
    const vendor = isWeb ? vendorById : detectVendor(ext.api_base);
    aiEditor.vendorId = vendor ? vendor.id : "";
    aiEditor.customName = vendor ? "自定义模型" : (ext.name || "自定义模型");
    $("aiNameInput").disabled = false;
    $("aiNameInput").value = aiEditor.customName;
    $("aiBaseInput").value = ext.api_base || "";
    $("aiKeyInput").value = ext.api_key || "";
    $("aiModelInput").value = ext.model || "";
    if ($("aiVoiceInput")) $("aiVoiceInput").value = ext.voice || "";
    $("aiPromptInput").value = (ext.custom_prompt === undefined || ext.custom_prompt === null)
      ? aiDefaultPrompt()
      : String(ext.custom_prompt);
    document.querySelectorAll("#aiEffortGroup button").forEach((button) => {
      button.classList.toggle("active", button.dataset.effort === aiEditor.effort);
    });
    resetAiDetectState(true);
    applyAiEditorMode(aiEditor.providerType);
    applyAiEditorVendor(vendor);
  }

  function openAiEditor(ext, origin) {
    if (!ext) return;
    fillAiEditor(ext);
    setExtView("aiEditor", origin);
  }

  function regionLabel(region) {
    if (region === "cn") return "国内";
    if (region === "global") return "国外";
    if (region === "free") return "免费网页版";
    if (region === "custom") return "自定义";
    return "模型";
  }

  function hostFromBase(base) {
    return String(base || "").replace(/^https?:\/\//i, "").replace(/\/.*$/, "");
  }

  function aiPresets() {
    const chat = Array.isArray(app.state?.ai_presets) ? app.state.ai_presets : [];
    const tts = Array.isArray(app.state?.ai_tts_presets) ? app.state.ai_tts_presets : [];
    return [
      ...chat.map((item) => ({ ...item, kind: item.kind || "chat" })),
      ...tts.map((item) => ({ ...item, kind: item.kind || "tts" })),
    ];
  }

  function filteredPresets() {
    const keyword = String($("aiAddSearch")?.value || "").trim().toLowerCase();
    return aiPresets().filter((item) => {
      if ((item.kind || "chat") !== aiPresetKind) return false;
      if (aiPresetRegion !== "all" && item.region !== aiPresetRegion) return false;
      if (!keyword) return true;
      const hay = [item.label, item.vendor, item.api_base, item.model, item.model_placeholder, item.note, item.voice]
        .join(" ").toLowerCase();
      return hay.includes(keyword);
    });
  }

  function updateAiAddFoot() {
    const item = aiPresets().find((entry) => entry.id === aiPresetSelected) || null;
    const label = $("aiAddSelected");
    const next = $("aiAddNext");
    if (!label || !next) return;
    if (!item) {
      label.textContent = "请选择要添加的模型";
      next.disabled = true;
      next.textContent = "下一步";
      return;
    }
    label.textContent = item.provider_type === "web"
      ? "已选择：" + item.label + "（免费网页版）"
      : "已选择：" + item.label + " · " + (hostFromBase(item.api_base) || "自定义 API");
    next.disabled = false;
    next.textContent = item.provider_type === "web"
      ? "下一步：网页版设置"
      : (item.kind === "tts" ? "下一步：配置语音模型" : "下一步：填写 API Key");
  }

  function renderAiPresets() {
    const box = $("aiPresetList");
    if (!box) return;
    const list = filteredPresets();
    box.innerHTML = "";
    if (!list.length) {
      const empty = document.createElement("p");
      empty.className = "ai-empty";
      empty.textContent = "没有找到匹配的模型，换个关键词试试";
      box.appendChild(empty);
      updateAiAddFoot();
      return;
    }
    for (const item of list) {
      const vendor = findVendor(item.vendor);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "ai-preset-item" + (item.id === aiPresetSelected ? " selected" : "");
      button.dataset.presetId = item.id;
      button.setAttribute("role", "option");
      button.setAttribute("aria-selected", item.id === aiPresetSelected ? "true" : "false");
      const badge = document.createElement("span");
      badge.className = "ai-preset-badge";
      paintVendorBadge(badge, vendor);
      const main = document.createElement("span");
      main.className = "ai-preset-main";
      const top = document.createElement("span");
      top.className = "ai-preset-top";
      const strong = document.createElement("strong");
      strong.textContent = item.label || item.id;
      const tag = document.createElement("span");
      tag.className = "ai-region-tag" + (item.region === "free" ? " is-free" : "");
      tag.textContent = regionLabel(item.region);
      top.appendChild(strong);
      top.appendChild(tag);
      const meta = document.createElement("span");
      meta.className = "ai-preset-meta";
      if (item.provider_type === "web") {
        meta.textContent = "网页版 · 无需 API Key · 正确率不保证";
      } else if (item.kind === "tts") {
        const modelText = item.model || item.model_placeholder || "填写语音模型";
        meta.textContent = "语音合成 · " + (hostFromBase(item.api_base) || "自定义 API") + " · " + modelText + (item.voice ? " · 音色 " + item.voice : "");
      } else {
        const modelText = item.model || item.model_placeholder || "填写模型";
        meta.textContent = hostFromBase(item.api_base) + " · " + modelText;
      }
      meta.title = item.note || meta.textContent;
      main.appendChild(top);
      main.appendChild(meta);
      const check = document.createElement("span");
      check.className = "ai-preset-check";
      check.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';
      button.appendChild(badge);
      button.appendChild(main);
      button.appendChild(check);
      box.appendChild(button);
    }
    updateAiAddFoot();
  }

  function openAiAddView(origin) {
    aiPresetSelected = "";
    aiPresetRegion = "all";
    aiPresetKind = "chat";
    document.querySelectorAll("#aiKindTabs button").forEach((button) => {
      const active = button.dataset.kind === "chat";
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
    });
    const freeTab = document.querySelector('#aiRegionTabs button[data-region="free"]');
    if (freeTab) freeTab.hidden = false;
    const search = $("aiAddSearch");
    if (search) { search.value = ""; search.placeholder = "搜索模型、厂商或 API 地址"; }
    document.querySelectorAll("#aiRegionTabs button").forEach((button) => {
      const active = button.dataset.region === "all";
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
    });
    renderAiPresets();
    setExtView("aiAdd", origin);
  }

  async function addPresetExtension() {
    if (!aiPresetSelected) return;
    const button = $("aiAddNext");
    if (!button || button.disabled) return;
    const rect = button.getBoundingClientRect();
    const origin = { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
    button.disabled = true;
    const result = await call("ai_ext_add", aiPresetSelected);
    if (!result || !result.ok) {
      button.disabled = false;
      toast((result && result.error) || "添加失败");
      return;
    }
    const ext = result.extension || null;
    toast("已创建模型，请填写配置并保存");
    await refresh();
    if (ext) openAiEditor(ext, origin);
    else button.disabled = false;
  }

  async function detectAiModels() {
    if (aiEditor.detecting) return;
    const base = String($("aiBaseInput").value || "").trim();
    const key = String($("aiKeyInput").value || "");
    const vendor = detectVendor(base);
    if (!base) {
      setAiDetectStatus("请先填写 API 地址", "error");
      $("aiBaseInput").focus();
      return;
    }
    if (!key && (!vendor || vendor.id !== "ollama")) {
      setAiDetectStatus("请先填写 API Key", "error");
      $("aiKeyInput").focus();
      return;
    }
    if (vendor) applyAiEditorVendor(vendor);
    const button = $("aiDetectModelsBtn");
    aiEditor.detecting = true;
    button.disabled = true;
    button.textContent = "识别中…";
    setAiDetectStatus("正在读取可用模型…");
    const result = await call("ai_ext_detect_models", {
      api_base: base,
      api_key: key,
      vendor: (vendor && vendor.id) || aiEditor.vendorId || "",
      provider_type: "api",
      kind: aiEditor.kind,
    });
    aiEditor.detecting = false;
    button.disabled = false;
    button.textContent = "自动识别（模型）";
    if (!result || !result.ok) {
      aiEditor.detectedModels = [];
      const chips = $("aiModelChips");
      if (chips) { chips.hidden = true; chips.innerHTML = ""; }
      setAiDetectStatus((result && result.error) || "自动识别失败", "error");
      return;
    }
    const models = Array.isArray(result.models) ? result.models : [];
    aiEditor.detectedModels = models;
    renderModelChips(models);
    const current = String($("aiModelInput").value || "").trim();
    if (!current && models.length) $("aiModelInput").value = models[0];
    syncModelChipActive();
    setAiDetectStatus("识别到 " + models.length + " 个可用模型，点击下方模型可填入", "ok");
  }

  async function openWebAiLogin() {
    if (!aiEditor.id) return;
    const button = $("aiWebLoginBtn");
    if (!button || button.disabled) return;
    button.disabled = true;
    const result = await call("ai_ext_open_web_login", aiEditor.id);
    button.disabled = false;
    if (!result || !result.ok) {
      toast((result && result.error) || "无法打开登录窗口");
      return;
    }
    toast(result.message || "已打开网页版登录窗口，登录完成后关闭窗口即可");
  }

  async function saveAiEditor() {
    if (!aiEditor.id) return;
    const isWeb = aiEditor.providerType === "web";
    const vendor = isWeb ? findVendor(aiEditor.vendorId) : detectVendor($("aiBaseInput").value);
    const name = isWeb
      ? ((vendor && vendor.label) || aiEditor.customName || "自定义模型")
      : (vendor ? vendor.label : (String($("aiNameInput").value || "").trim() || "自定义模型"));
    const payload = {
      id: aiEditor.id,
      name,
      vendor: vendor ? vendor.id : "",
      kind: aiEditor.kind === "tts" ? "tts" : "chat",
      provider_type: isWeb ? "web" : "api",
      api_base: String($("aiBaseInput").value || "").trim(),
      api_key: isWeb ? "" : String($("aiKeyInput").value || ""),
      model: isWeb ? "" : String($("aiModelInput").value || "").trim(),
      voice: aiEditor.kind === "tts" ? String($("aiVoiceInput").value || "").trim() : "",
      reasoning_effort: aiEditor.effort,
      custom_prompt: String($("aiPromptInput").value || "").trim(),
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
        empty.textContent = "请点击「添加扩展」按钮选择要添加的模型";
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
          badge.className = "ai-vendor-badge";
          paintVendorBadge(badge, vendor);
          const main = document.createElement("span");
          main.className = "ai-item-main";
          const title = document.createElement("strong");
          title.textContent = vendor ? vendor.label : (ext.name || "自定义模型");
          const meta = document.createElement("span");
          const isTts = ext.kind === "tts";
          const isWeb = !isTts && (ext.provider_type === "web" || !!(vendor && vendor.web));
          if (isWeb) {
            meta.textContent = "网页版（免费）· 需登录官网 · 正确率不保证";
          } else {
            const host = String(ext.api_base || "").replace(/^https?:\/\//i, "").replace(/\/.*$/, "")
              || "未填写 API 地址";
            if (isTts) {
              meta.textContent = "语音模型 · " + host + " · " + (ext.model || "未填写模型") + (ext.voice ? " · 音色 " + ext.voice : "");
            } else {
              meta.textContent = host + " · " + (ext.model || "未填写模型") + " · 推理" + (EFFORT_LABELS[ext.reasoning_effort] || "中");
            }
          }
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
    const confirmed = await openConfirmDialog({
      title: "移除模型",
      desc: "确定要移除模型「" + name + "」吗？该模型的 API 地址与 API Key 配置将一并删除。",
      okText: "确认",
      cancelText: "取消",
    });
    if (!confirmed) return;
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
              const confirmed = await openConfirmDialog({
                title: "删除扩展",
                desc: "确定要删除扩展「" + ext.name + "」吗？",
                okText: "确认",
                cancelText: "取消",
              });
              if (!confirmed) return;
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
      $("version").textContent = state.version || "2.6.0";
      $("settingsVersion").textContent = `v${state.version || "2.6.0"}`;
      $("aboutVersion").textContent = `v${state.version || "2.6.0"}`;
      $("aboutProgramVersion").textContent = state.version || "2.6.0";
      if (!app.accepted) renderDisclaimer(state);
      renderModule(state);
      setStatus(state);
      renderDashboard(state);
      renderAccount(state);
      renderCourses(state);
      renderLogs(state);
      renderConfig(state);
      renderLogo(state);
      if (!app.renderedRules) renderRules(state.zoom_rules || DEFAULT_RULES);
      renderExtensions(state.extensions || []);
      renderAiExtensions(state.ai_extensions || []);
      renderHomeAiGate(state.ai_extension || {});
      renderAnnouncements(state.announcements || []);
      renderLoginQr(state);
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
    const selected = app.state?.selected_course || {};
    const selectedName = selected.name ? String(selected.name) : "";
    const activeModule = app.state?.active_module;
    toast(activeModule === "ulearning"
      ? (selectedName ? `浏览器已启动，正在登录并进入《${selectedName}》…` : "浏览器已启动，正在自动登录优学院…")
      : (activeModule === "unipus"
        ? (selectedName ? `浏览器已启动，正在登录并进入《${selectedName}》自动答题…` : "浏览器已启动，正在自动登录 U校园…")
        : (selectedName ? `浏览器已启动，正在进入《${selectedName}》…` : "浏览器已启动，请选择课程")));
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

  async function selectCourse(id) {
    if (!id || app.selectingCourse) return;
    app.selectingCourse = true;
    try {
      const result = await call("select_course", id);
      if (!result.ok) {
        toast(result.error || "选择课程失败");
        return;
      }
      if (app.state) {
        app.state.selected_course = result.selected_course || {};
        renderAccount(app.state);
        renderDashboard(app.state);
        renderCourses(app.state);
      }
      const name = result.selected_course?.name || "课程";
      toast(app.state?.running ? `已选择《${name}》，下次启动生效` : `已选择《${name}》`);
    } finally {
      app.selectingCourse = false;
    }
    await refresh();
  }

  async function refreshProfile() {
    if (app.profileRefreshing) return;
    app.profileRefreshing = true;
    try {
      const result = await call("refresh_profile");
      if (!result.ok) {
        toast(result.error || "同步失败");
        return;
      }
      toast("正在同步个人中心与课程…");
      await refresh();
    } finally {
      app.profileRefreshing = false;
    }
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
    toast("优学院账号已保存，正在静默登录并同步个人中心与课程…");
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

  async function saveUnipusAccount() {
    const username = String($("unipusUser").value || "").trim();
    const password = String($("unipusPass").value || "");
    if (!username) {
      toast("请输入 U校园账号");
      return;
    }
    const result = await call("save_unipus_account", username, password);
    if (!result.ok) {
      toast(result.error || "保存失败");
      return;
    }
    $("unipusPass").value = "";
    app.unipusDirty = false;
    toast("U校园账号已保存，正在静默登录并同步学生主页与课程…");
    await refresh();
  }

  async function clearUnipusAccount() {
    const result = await call("clear_unipus_account");
    if (!result.ok) {
      toast(result.error || "清除失败");
      return;
    }
    app.unipusDirty = false;
    $("unipusUser").value = "";
    $("unipusPass").value = "";
    toast("已清除 U校园账号");
    await refresh();
  }

  async function selectUnipusAiExtension(idArg) {
    const id = typeof idArg === "string" ? idArg : String($("unipusAiModel").value || "");
    const result = await call("select_unipus_ai_extension", id);
    if (!result.ok) {
      toast(result.error || "选择 AI 模型失败");
      await refresh();
      return;
    }
    if (app.state && result.ai) app.state.unipus_ai = result.ai;
    if (app.state) {
      renderAccount(app.state);
      renderDashboard(app.state);
    }
    toast("已切换 AI 答题模型");
  }

  async function selectUnipusTtsModel(idArg) {
    const id = typeof idArg === "string" ? idArg : "";
    if (id === "__legacy__") return;
    const result = await call("select_unipus_tts_extension", id);
    if (!result.ok) {
      toast(result.error || "选择语音模型失败");
      await refresh();
      return;
    }
    if (app.state && result.tts) app.state.unipus_tts = result.tts;
    if (app.state) renderAccount(app.state);
    toast(id ? "已切换 AI 语音合成模型" : "已切换为本地语音合成");
  }

  // ---------------------------------------------------------------- 扫码登录弹窗

  function setLoginQrStatus(text, isError = false) {
    $("loginQrHint").textContent = text;
    $("loginQrFrame").classList.toggle("is-error", isError);
  }

  function showLoginQrModal() {
    app.loginQrOpen = true;
    app.lastLoginQrData = "";
    $("loginQrImage").hidden = true;
    $("loginQrImage").removeAttribute("src");
    $("loginQrLoading").hidden = false;
    $("loginQrLoading").textContent = "正在获取二维码…";
    $("loginQrCancel").textContent = "取消登录";
    $("loginQrCancel").disabled = false;
    setLoginQrStatus("正在静默获取登录二维码…");
    lockApplication(true);
    $("loginQrModal").classList.add("show");
    $("loginQrModal").setAttribute("aria-hidden", "false");
  }

  function closeLoginQrModal() {
    if (!app.loginQrOpen && !$("loginQrModal").classList.contains("show")) return;
    app.loginQrOpen = false;
    app.lastLoginQrData = "";
    $("loginQrModal").classList.remove("show");
    $("loginQrModal").setAttribute("aria-hidden", "true");
    if ($("updateNoticeModal").classList.contains("show")
        || $("disclaimerModal").classList.contains("show")) return;
    lockApplication(false);
  }

  async function cancelLoginQr() {
    if ($("loginQrCancel").disabled) return;
    $("loginQrCancel").disabled = true;
    const running = !!app.state?.login_running;
    if (running) {
      await call("cancel_login");
      toast("已取消登录");
    }
    closeLoginQrModal();
    await refresh();
  }

  function renderLoginQr(state) {
    const qr = state.login_qr || {};
    const qrState = String(qr.state || "");
    if (!app.loginQrOpen) {
      if (state.login_running && (qr.data_url || qrState === "waiting" || qrState === "starting")) {
        showLoginQrModal();
      } else {
        return;
      }
    }
    if (qrState === "success") {
      closeLoginQrModal();
      toast("智慧职教登录成功");
      return;
    }
    if (qrState === "error") {
      $("loginQrImage").hidden = true;
      $("loginQrLoading").hidden = false;
      $("loginQrLoading").textContent = qr.message || "获取二维码失败";
      $("loginQrCancel").textContent = "关闭";
      $("loginQrCancel").disabled = false;
      setLoginQrStatus(qr.message || "获取二维码失败，请关闭后重试。", true);
      return;
    }
    const data = String(qr.data_url || "");
    if (data) {
      if (data !== app.lastLoginQrData) {
        app.lastLoginQrData = data;
        $("loginQrImage").src = data;
        $("loginQrImage").hidden = false;
        $("loginQrLoading").hidden = true;
        $("loginQrCancel").textContent = "取消登录";
        $("loginQrCancel").disabled = false;
        setLoginQrStatus("请使用手机扫码登录，登录成功后会自动关闭弹窗。");
      }
      return;
    }
    if (state.login_running || qrState === "starting" || qrState === "waiting") {
      $("loginQrImage").hidden = true;
      $("loginQrLoading").hidden = false;
      $("loginQrLoading").textContent = "正在获取二维码…";
      setLoginQrStatus("正在静默获取登录二维码…");
      return;
    }
    $("loginQrImage").hidden = true;
    $("loginQrLoading").hidden = false;
    $("loginQrLoading").textContent = "登录进程已结束";
    $("loginQrCancel").textContent = "关闭";
    setLoginQrStatus("登录进程已结束，请关闭后重试。", true);
  }

  async function login() {
    if (!app.accepted) return;
    const result = await call("login");
    if (!result.ok) {
      toast(result.error || "无法获取登录二维码");
      return;
    }
    showPanel("account");
    showLoginQrModal();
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
    $("addAiExtBtn").addEventListener("click", () => {
      const rect = $("addAiExtBtn").getBoundingClientRect();
      openAiAddView({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
    });
    $("aiAddCancel").addEventListener("click", () => {
      const rect = $("aiAddCancel").getBoundingClientRect();
      setExtView("ai", { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
    });
    $("aiAddNext").addEventListener("click", addPresetExtension);
    $("aiAddSearch").addEventListener("input", renderAiPresets);
    $("aiKindTabs").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-kind]");
      if (!button) return;
      aiPresetKind = button.dataset.kind === "tts" ? "tts" : "chat";
      document.querySelectorAll("#aiKindTabs button").forEach((node) => {
        const active = node === button;
        node.classList.toggle("active", active);
        node.setAttribute("aria-selected", active ? "true" : "false");
      });
      const freeTab = document.querySelector('#aiRegionTabs button[data-region="free"]');
      if (freeTab) freeTab.hidden = aiPresetKind === "tts";
      if (aiPresetKind === "tts" && aiPresetRegion === "free") {
        aiPresetRegion = "all";
        document.querySelectorAll("#aiRegionTabs button").forEach((node) => {
          const active = node.dataset.region === "all";
          node.classList.toggle("active", active);
          node.setAttribute("aria-selected", active ? "true" : "false");
        });
      }
      aiPresetSelected = "";
      const search = $("aiAddSearch");
      if (search) search.placeholder = aiPresetKind === "tts" ? "搜索语音模型、厂商或 API 地址" : "搜索模型、厂商或 API 地址";
      renderAiPresets();
    });
    $("aiRegionTabs").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-region]");
      if (!button) return;
      aiPresetRegion = button.dataset.region || "all";
      document.querySelectorAll("#aiRegionTabs button").forEach((node) => {
        const active = node === button;
        node.classList.toggle("active", active);
        node.setAttribute("aria-selected", active ? "true" : "false");
      });
      renderAiPresets();
    });
    $("aiPresetList").addEventListener("click", (event) => {
      const item = event.target.closest(".ai-preset-item");
      if (!item) return;
      aiPresetSelected = String(item.dataset.presetId || "");
      document.querySelectorAll("#aiPresetList .ai-preset-item").forEach((node) => {
        const active = node === item;
        node.classList.toggle("selected", active);
        node.setAttribute("aria-selected", active ? "true" : "false");
      });
      updateAiAddFoot();
    });
    $("aiDetectModelsBtn").addEventListener("click", detectAiModels);
    $("aiModelChips").addEventListener("click", (event) => {
      const chip = event.target.closest(".ai-model-chip");
      if (!chip) return;
      $("aiModelInput").value = String(chip.dataset.model || "");
      syncModelChipActive();
    });
    $("aiModelInput").addEventListener("input", syncModelChipActive);
    $("aiPromptResetBtn").addEventListener("click", () => {
      $("aiPromptInput").value = aiDefaultPrompt();
      toast("已恢复默认提示词");
    });
    $("aiWebLoginBtn").addEventListener("click", openWebAiLogin);
    $("aiSaveBtn").addEventListener("click", saveAiEditor);
    $("aiRemoveBtn").addEventListener("click", removeAiEditor);
    $("switchKeyBtn").addEventListener("click", () => openKeyModal("switch"));
    $("keyConfirmBtn").addEventListener("click", confirmKeyActivation);
    $("keyCancelBtn").addEventListener("click", closeKeyModal);
    $("confirmCancelBtn").addEventListener("click", () => closeConfirmDialog(false));
    $("confirmOkBtn").addEventListener("click", () => closeConfirmDialog(true));
    $("confirmModal").addEventListener("click", (event) => {
      if (event.target === $("confirmModal")) closeConfirmDialog(false);
    });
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
      if (aiEditor.providerType !== "web") resetAiDetectState(true);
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
        if ($("confirmModal").classList.contains("show")) {
          closeConfirmDialog(false);
          return;
        }
        if (document.querySelector(".mm-dropdown.open")) {
          closeAllDropdowns();
          return;
        }
        if ($("keyModal").classList.contains("show")) {
          closeKeyModal();
          return;
        }
        if ($("extModal").classList.contains("show")) {
          closeExtModal();
          return;
        }
        if ($("loginQrModal").classList.contains("show")) {
          cancelLoginQr();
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
    $("loginQrClose").addEventListener("click", cancelLoginQr);
    $("loginQrCancel").addEventListener("click", cancelLoginQr);
    $("refreshCoursesBtn").addEventListener("click", refreshProfile);
    $("retryCoursesBtn").addEventListener("click", refreshProfile);
    $("courseGrid").addEventListener("click", (event) => {
      const tile = event.target.closest(".course-tile");
      if (!tile) return;
      selectCourse(tile.dataset.courseId || "");
    });
    $("courseGrid").addEventListener("error", (event) => {
      if (event.target && event.target.tagName === "IMG") event.target.classList.add("img-error");
    }, true);
    $("avatarImg").addEventListener("load", () => {
      app.avatarFailedSrc = "";
      $("avatarImg").hidden = false;
      $("avatarFallback").hidden = true;
      $("avatar").classList.add("has-photo");
    });
    $("avatarImg").addEventListener("error", () => {
      const src = $("avatarImg").getAttribute("src") || "";
      if (src) app.avatarFailedSrc = src;
      $("avatarImg").hidden = true;
      $("avatarFallback").hidden = false;
      $("avatar").classList.remove("has-photo");
    });
    $("umoocAvatarImg").addEventListener("load", () => {
      app.avatarFailedSrc = "";
      $("umoocAvatarImg").hidden = false;
      $("umoocAvatarFallback").hidden = true;
      $("umoocAvatar").classList.add("has-photo");
    });
    $("umoocAvatarImg").addEventListener("error", () => {
      const src = $("umoocAvatarImg").getAttribute("src") || "";
      if (src) app.avatarFailedSrc = src;
      $("umoocAvatarImg").hidden = true;
      $("umoocAvatarFallback").hidden = false;
      $("umoocAvatar").classList.remove("has-photo");
    });
    $("saveUmoocBtn").addEventListener("click", saveUmoocAccount);
    $("clearUmoocBtn").addEventListener("click", clearUmoocAccount);
    $("umoocUser").addEventListener("input", () => { app.umoocDirty = true; });
    $("umoocPass").addEventListener("input", () => { app.umoocDirty = true; });
    $("unipusAvatarImg").addEventListener("load", () => {
      app.avatarFailedSrc = "";
      $("unipusAvatarImg").hidden = false;
      $("unipusAvatarFallback").hidden = true;
      $("unipusAvatar").classList.add("has-photo");
    });
    $("unipusAvatarImg").addEventListener("error", () => {
      const src = $("unipusAvatarImg").getAttribute("src") || "";
      if (src) app.avatarFailedSrc = src;
      $("unipusAvatarImg").hidden = true;
      $("unipusAvatarFallback").hidden = false;
      $("unipusAvatar").classList.remove("has-photo");
    });
    $("saveUnipusBtn").addEventListener("click", saveUnipusAccount);
    $("clearUnipusBtn").addEventListener("click", clearUnipusAccount);
    $("unipusUser").addEventListener("input", () => { app.unipusDirty = true; });
    $("unipusPass").addEventListener("input", () => { app.unipusDirty = true; });
    $("unipusAiModel").addEventListener("change", () => selectUnipusAiExtension());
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
    const tick = async () => {
      await refresh();
      const fast = !!app.state?.login_running || app.loginQrOpen;
      window.clearTimeout(app.pollTimer);
      app.pollTimer = window.setTimeout(tick, fast ? 220 : 1000);
    };
    tick();
  }

  window.addEventListener("error", (event) => {
    const node = $("statusText");
    if (node) node.textContent = "JS错误：" + (event.message || event.error || "");
  });
  window.addEventListener("DOMContentLoaded", () => {
    bind();
    initDropdowns();
    initTheme();
    initMaterial();
    initFont();
    initDawnEffects();
    initModuleNav();
    initMode();
    initAccent();
    initDisclaimer();
    initWindowChrome();
    primeSelectionIndicators();
    window.addEventListener("resize", refreshSelectionIndicators);
    startPolling();
  });
})();




