/*!
 * SpeedPilot · 视频倍速领航 — 内容脚本（v2.0，对齐 globalSpeed 架构）
 *
 * 架构：
 *   主世界脚本（src/main-world.js）负责「页面内发现 + 属性接管 + 隐身」，
 *   本脚本（隔离世界）负责「注册媒体、下发速度/滤镜/音量、圆环指示器、快捷键、规则」。
 *
 * 加速原语与 globalSpeed 一致：HTMLMediaElement.playbackRate（含 defaultPlaybackRate）。
 * 强制保持：主世界 setter 当场改写 + 这里 1 秒巡检兜底 + 单元素写入限流。
 *
 * 隐私：纯本地运行，不发任何网络请求。
 */
(() => {
  'use strict';

  if (window.__speedPilotContentLoaded) return;
  window.__speedPilotContentLoaded = true;

  const MIN_SPEED = 0.1;
  const MAX_SPEED = 16;
  const EPS = 0.005;

  const DEFAULTS = {
    enabled: true,
    globalSpeed: 1,
    step: 0.25,
    lockSpeed: true,
    rememberPerSite: true,
    ghostMode: false,
    indicator: true,
    keepPitch: true,
    volume: 1,
    audioBoost: false,
    filters: { brightness: 1, contrast: 1, saturation: 1, hue: 0, blur: 0 },
    rules: [],
  };

  const SITE_KEY = (() => {
    try {
      const host = String(location.hostname || '')
        .toLowerCase()
        .replace(/^www\./, '');
      if (host) return host;
      return location.protocol === 'file:' ? '本地文件' : 'unknown';
    } catch (_) {
      return 'unknown';
    }
  })();

  const SITE_STORE_KEY = `site:${SITE_KEY}`;

  const MAIN_ATTR_RATE = 'data-speedpilot-rate';
  const MAIN_ATTR_LOCK = 'data-speedpilot-lock';
  const MAIN_ATTR_ENABLED = 'data-speedpilot-enabled';
  const MAIN_ATTR_GHOST = 'data-speedpilot-ghost';

  const IS_TOP = (() => {
    try {
      return window.top === window;
    } catch (_) {
      return false;
    }
  })();

  /* ------------------------------- 状态 ------------------------------- */

  let settings = { ...DEFAULTS };
  let siteSpeed = null;
  let ruleSpeed = null;
  let target = 1;
  let manualOverride = false;

  const tracked = new Set();
  const tapped = new WeakSet();
  const limiter = new WeakMap(); // element -> { start, count, violations, bannedUntil }

  let enforceTimer = 0;
  let scanTimer = 0;
  let scanDeepPending = false;
  let deepScanAt = 0;

  /* ------------------------------ 小工具 ------------------------------ */

  const clamp = (value, min, max) => {
    const n = Number(value);
    if (!Number.isFinite(n)) return min;
    return Math.min(max, Math.max(min, n));
  };

  const clampSpeed = (value) => clamp(value, MIN_SPEED, MAX_SPEED);
  const roundSpeed = (value) => Math.round(clampSpeed(value) * 1000) / 1000;
  const formatSpeed = (value) => `${Math.round(clampSpeed(value) * 100) / 100}×`;

  const storeGet = (keys) =>
    new Promise((resolve) => {
      try {
        chrome.storage.local.get(keys, (data) => {
          void (chrome.runtime && chrome.runtime.lastError);
          resolve(data || {});
        });
      } catch (_) {
        resolve({});
      }
    });

  const storeSet = (obj) =>
    new Promise((resolve) => {
      try {
        chrome.storage.local.set(obj, () => {
          void (chrome.runtime && chrome.runtime.lastError);
          resolve();
        });
      } catch (_) {
        resolve();
      }
    });

  /* ------------------------------ 速度状态 ------------------------------ */

  function matchRule() {
    const rules = Array.isArray(settings.rules) ? settings.rules : [];
    for (const rule of rules) {
      if (!rule || !rule.pattern || rule.enabled === false) continue;
      const speed = Number(rule.speed);
      if (!Number.isFinite(speed) || speed <= 0) continue;
      try {
        if (new RegExp(String(rule.pattern), 'i').test(location.href)) return clampSpeed(speed);
      } catch (_) {
        if (location.href.toLowerCase().includes(String(rule.pattern).toLowerCase())) return clampSpeed(speed);
      }
    }
    return null;
  }

  function effectiveSpeed() {
    if (ruleSpeed != null) return ruleSpeed;
    if (settings.rememberPerSite && siteSpeed != null) return siteSpeed;
    return settings.globalSpeed;
  }

  function setTarget(value, opts = {}) {
    const next = roundSpeed(value);
    const changed = Math.abs(next - target) > 1e-6;
    target = next;
    publishMainConfig();
    if (settings.enabled) {
      enforceAll();
      applyFilters();
    }
    if (changed && opts.announce !== false) showIndicator();
    reportBadge();
  }

  async function applyUserSpeed(value) {
    manualOverride = true;
    ruleSpeed = null;
    setTarget(value);
    if (settings.rememberPerSite) {
      await storeSet({ [SITE_STORE_KEY]: target });
    }
  }

  function bump(direction) {
    const step = Number(settings.step) > 0 ? Number(settings.step) : 0.25;
    const next = Math.round((target + (direction >= 0 ? step : -step)) * 100) / 100;
    void applyUserSpeed(clamp(next, 0.25, MAX_SPEED));
  }

  function recomputeFromStore() {
    ruleSpeed = matchRule();
    if (manualOverride) return;
    setTarget(effectiveSpeed(), { announce: false });
  }

  function publishMainConfig() {
    const root = document.documentElement;
    if (!root) return;
    try {
      root.setAttribute(MAIN_ATTR_RATE, String(target));
      root.setAttribute(MAIN_ATTR_LOCK, settings.lockSpeed ? '1' : '0');
      root.setAttribute(MAIN_ATTR_ENABLED, settings.enabled ? '1' : '0');
      root.setAttribute(MAIN_ATTR_GHOST, settings.ghostMode ? '1' : '0');
    } catch (_) {
      /* 忽略 */
    }
  }

  function reportBadge() {
    if (!IS_TOP) return;
    try {
      chrome.runtime.sendMessage({ type: 'sp:badge', speed: target, enabled: settings.enabled }, () => {
        void (chrome.runtime && chrome.runtime.lastError);
      });
    } catch (_) {
      /* 忽略 */
    }
  }

  /* --------------------------- 媒体注册与下发 --------------------------- */

  function applyRate(el) {
    if (!el || !settings.enabled) return;
    const state = limiter.get(el) || { start: 0, count: 0, violations: 0, bannedUntil: 0 };
    const now = Date.now();
    if (state.bannedUntil > now) return;
    if (now - state.start > 20000) {
      state.start = now;
      state.count = 0;
    }
    state.count += 1;
    if (state.count > 1000) {
      // 与 globalSpeed 一致：短时间写入太多次就停手，避免和站点互相拉扯
      if (state.count === 1001) {
        state.violations += 1;
        if (state.violations >= 3) state.bannedUntil = now + 60000;
      }
      limiter.set(el, state);
      return;
    }
    limiter.set(el, state);

    try {
      if (Math.abs(el.playbackRate - target) > EPS) el.playbackRate = target;
    } catch (_) {
      return;
    }
    try {
      if (Math.abs(el.defaultPlaybackRate - target) > EPS) el.defaultPlaybackRate = target;
    } catch (_) {
      /* 某些播放器不允许改 */
    }
    try {
      el.preservesPitch = settings.keepPitch !== false;
      if ('mozPreservesPitch' in el) el.mozPreservesPitch = settings.keepPitch !== false;
      if ('webkitPreservesPitch' in el) el.webkitPreservesPitch = settings.keepPitch !== false;
    } catch (_) {
      /* 忽略 */
    }
  }

  function filterString() {
    const f = settings.filters || {};
    const parts = [];
    if (Number(f.brightness) !== 1) parts.push(`brightness(${clamp(f.brightness, 0.2, 3)})`);
    if (Number(f.contrast) !== 1) parts.push(`contrast(${clamp(f.contrast, 0.2, 3)})`);
    if (Number(f.saturation) !== 1) parts.push(`saturate(${clamp(f.saturation, 0, 3)})`);
    if (Number(f.hue)) parts.push(`hue-rotate(${clamp(f.hue, -180, 180)}deg)`);
    if (Number(f.blur)) parts.push(`blur(${clamp(f.blur, 0, 10)}px)`);
    return parts.join(' ');
  }

  function applyFilter(el) {
    if (!(el instanceof HTMLVideoElement)) return;
    try {
      if (!el.dataset.spFilterInit) {
        el.dataset.spFilterInit = '1';
        el.dataset.spFilterBase = el.style.filter || '';
      }
      const base = el.dataset.spFilterBase || '';
      const extra = settings.enabled ? filterString() : '';
      const next = [base, extra].filter(Boolean).join(' ');
      if (el.style.filter !== next) el.style.filter = next;
    } catch (_) {
      /* 忽略 */
    }
  }

  function applyFilters() {
    for (const el of tracked) applyFilter(el);
  }

  function applyVolume(el) {
    if (!el) return;
    const wanted = settings.enabled ? clamp(settings.volume, 0, 1) : 1;
    try {
      if (Math.abs(el.volume - wanted) > 0.001) el.volume = wanted;
    } catch (_) {
      /* 忽略 */
    }
  }

  function applyAll(el) {
    applyRate(el);
    applyFilter(el);
    applyVolume(el);
  }

  function enforceAll() {
    if (!settings.enabled) return;
    for (const el of tracked) {
      if (!el.isConnected) {
        tracked.delete(el);
        continue;
      }
      applyRate(el);
    }
  }

  function restoreOriginal() {
    for (const el of tracked) {
      if (!el.isConnected) continue;
      try {
        if (Math.abs(el.playbackRate - target) < 0.05) el.playbackRate = 1;
      } catch (_) {
        /* 忽略 */
      }
      try {
        el.style.filter = el.dataset.spFilterBase || '';
      } catch (_) {
        /* 忽略 */
      }
      try {
        el.volume = 1;
      } catch (_) {
        /* 忽略 */
      }
    }
  }

  function register(el) {
    if (!el || tracked.has(el)) return;
    tracked.add(el);

    if (!tapped.has(el)) {
      tapped.add(el);
      const sync = () => {
        if (settings.enabled) applyRate(el);
      };
      for (const type of ['play', 'playing', 'loadedmetadata', 'loadeddata', 'seeked']) {
        el.addEventListener(type, sync, { passive: true });
      }
      el.addEventListener(
        'ratechange',
        () => {
          if (UI.visible) updateIndicator();
        },
        { passive: true }
      );
      el.addEventListener(
        'emptied',
        () => {
          tracked.delete(el);
        },
        { passive: true }
      );
    }

    applyAll(el);
  }

  function collectShadow(root, out, depth) {
    if (!root || depth > 6) return;
    let nodes;
    try {
      nodes = root.querySelectorAll('*');
    } catch (_) {
      return;
    }
    const limit = Math.min(nodes.length, 6000);
    let shadows = 0;
    for (let i = 0; i < limit; i += 1) {
      const el = nodes[i];
      if (!el || !el.shadowRoot) continue;
      shadows += 1;
      try {
        for (const media of el.shadowRoot.querySelectorAll('video, audio')) out.add(media);
      } catch (_) {
        /* 忽略 */
      }
      collectShadow(el.shadowRoot, out, depth + 1);
      if (shadows >= 40) break;
    }
  }

  function scan(deep) {
    const found = new Set();
    try {
      for (const el of document.querySelectorAll('video, audio')) found.add(el);
    } catch (_) {
      /* 忽略 */
    }

    const now = Date.now();
    if (deep || now - deepScanAt > 4500) {
      deepScanAt = now;
      collectShadow(document, found, 0);
    }

    for (const el of found) register(el);
    for (const el of tracked) {
      if (!el.isConnected) tracked.delete(el);
    }
    updateIndicator();
  }

  function scheduleScan(delay, deep) {
    if (deep) scanDeepPending = true;
    if (scanTimer) return;
    scanTimer = window.setTimeout(() => {
      scanTimer = 0;
      const pending = scanDeepPending;
      scanDeepPending = false;
      scan(pending);
    }, delay || 400);
  }

  function startWatchers() {
    try {
      const observer = new MutationObserver(() => scheduleScan(400));
      observer.observe(document.documentElement || document, { childList: true, subtree: true });
    } catch (_) {
      /* 忽略 */
    }
    window.setInterval(() => scan(false), 1800);

    // 与 globalSpeed 的 SpeedSync 一致：1 秒一次强制循环
    if (!enforceTimer) {
      enforceTimer = window.setInterval(() => {
        if (!settings.enabled || !settings.lockSpeed) return;
        for (const el of tracked) {
          if (el.isConnected && Math.abs(el.playbackRate - target) > EPS) applyRate(el);
        }
      }, 1000);
    }
  }

  /* ------------------------------ 指示器 ------------------------------ */

  const UI = {
    host: null,
    shadow: null,
    bubble: null,
    valueEl: null,
    labelEl: null,
    visible: false,
    hideTimer: 0,
    outTimer: 0,
  };

  const INDICATOR_HTML = `
  <style>
    :host { all: initial; }
    .bubble {
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      width: 96px;
      height: 96px;
      border-radius: 50%;
      pointer-events: auto;
      cursor: pointer;
      color: #f5f7ff;
      font: 700 26px/1 "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
      background: conic-gradient(from 0deg, #818cf8 var(--pct, 25%), rgba(255, 255, 255, 0.1) 0);
      box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45), 0 0 0 1px rgba(255, 255, 255, 0.06);
      opacity: 0;
      transform: scale(0.72);
      transition: opacity 0.18s ease, transform 0.18s ease;
      will-change: transform, opacity;
      -webkit-user-select: none;
      user-select: none;
      -webkit-tap-highlight-color: transparent;
    }
    .bubble::after {
      content: "";
      position: absolute;
      inset: 5px;
      border-radius: 50%;
      background: rgba(14, 16, 24, 0.92);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12);
    }
    .inner {
      position: relative;
      z-index: 1;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 3px;
    }
    .value { font-size: 26px; letter-spacing: -0.5px; font-variant-numeric: tabular-nums; }
    .label {
      font-size: 9px;
      font-weight: 600;
      letter-spacing: 1.2px;
      color: #8b93b5;
      text-transform: uppercase;
    }
    .hint {
      position: absolute;
      bottom: -18px;
      left: 50%;
      transform: translateX(-50%);
      font: 500 10px/1 "Microsoft YaHei", system-ui, sans-serif;
      color: rgba(233, 236, 255, 0.55);
      white-space: nowrap;
      opacity: 0;
      transition: opacity 0.2s ease;
    }
    .bubble:hover .hint { opacity: 1; }

    :host([data-on="true"]) .bubble { animation: spIn 460ms cubic-bezier(0.2, 1.35, 0.4, 1) forwards; }
    :host([data-on="false"]) .bubble { animation: spOut 200ms ease forwards; pointer-events: none; }

    @keyframes spIn {
      0% { opacity: 0; transform: scale(0.7) translateY(10px); }
      55% { opacity: 1; transform: scale(1.06) translateY(0); }
      75% { transform: scale(0.985); }
      100% { opacity: 1; transform: scale(1); }
    }
    @keyframes spOut {
      0% { opacity: 1; transform: scale(1); }
      100% { opacity: 0; transform: scale(0.94) translateY(6px); }
    }
    @media (prefers-reduced-motion: reduce) {
      :host([data-on="true"]) .bubble { animation: spFade 200ms ease forwards; }
      @keyframes spFade { from { opacity: 0; } to { opacity: 1; } }
    }
  </style>
  <div class="bubble" role="status" aria-live="polite" title="点击打开设置 · 滚轮调速">
    <div class="inner">
      <span class="value">1×</span>
      <span class="label">speed</span>
    </div>
    <span class="hint">滚轮调速 · 点击设置</span>
  </div>`;

  function ensureIndicator() {
    if (UI.host) return true;
    if (!settings.indicator) return false;
    const parent = document.body || document.documentElement;
    if (!parent) return false;

    const host = document.createElement('div');
    host.id = 'speedpilot-indicator';
    host.setAttribute('data-on', 'false');
    host.style.cssText =
      'all:initial;position:fixed;right:20px;bottom:20px;z-index:2147483647;pointer-events:none;';

    const shadow = host.attachShadow({ mode: 'open' });
    shadow.innerHTML = INDICATOR_HTML;

    const bubble = shadow.querySelector('.bubble');
    UI.host = host;
    UI.shadow = shadow;
    UI.bubble = bubble;
    UI.valueEl = shadow.querySelector('.value');
    UI.labelEl = shadow.querySelector('.label');

    for (const type of ['pointerdown', 'mousedown', 'mouseup', 'dblclick', 'contextmenu']) {
      shadow.addEventListener(type, (event) => event.stopPropagation(), true);
    }
    shadow.addEventListener(
      'click',
      (event) => {
        event.preventDefault();
        event.stopPropagation();
        openPopup();
      },
      true
    );
    bubble.addEventListener(
      'wheel',
      (event) => {
        event.preventDefault();
        event.stopPropagation();
        bump(event.deltaY > 0 ? -1 : 1);
      },
      { passive: false }
    );

    parent.appendChild(host);
    updateIndicator();
    return true;
  }

  function updateIndicator() {
    if (!UI.host) return;
    if (UI.valueEl) UI.valueEl.textContent = formatSpeed(target);
    if (UI.labelEl) UI.labelEl.textContent = settings.lockSpeed ? '已锁定' : '倍速';
    const pct = Math.max(3, Math.min(100, Math.sqrt(target / MAX_SPEED) * 100));
    if (UI.bubble) UI.bubble.style.setProperty('--pct', `${pct}%`);
  }

  function showIndicator() {
    if (!settings.indicator) return;
    if (!ensureIndicator()) return;
    updateIndicator();
    window.clearTimeout(UI.hideTimer);
    window.clearTimeout(UI.outTimer);
    UI.visible = true;
    // 重新触发进场动画
    UI.host.setAttribute('data-on', 'false');
    void UI.host.offsetWidth;
    UI.host.setAttribute('data-on', 'true');
    mountIndicator();
    UI.hideTimer = window.setTimeout(() => {
      UI.host.setAttribute('data-on', 'false');
      UI.outTimer = window.setTimeout(() => {
        UI.visible = false;
        mountIndicator();
      }, 220);
    }, 1500);
  }

  function mountIndicator() {
    if (!UI.host) return;
    const fs = document.fullscreenElement;
    try {
      if (fs) {
        if (!fs.contains(UI.host)) fs.appendChild(UI.host);
      } else if (document.body && UI.host.parentNode !== document.body) {
        document.body.appendChild(UI.host);
      }
    } catch (_) {
      /* 忽略 */
    }
  }

  function openPopup() {
    try {
      chrome.runtime.sendMessage({ type: 'sp:open-popup' }, () => {
        void (chrome.runtime && chrome.runtime.lastError);
      });
    } catch (_) {
      /* 忽略 */
    }
  }

  /* ------------------------------ 事件 ------------------------------ */

  function isTypingTarget(el) {
    if (!el || el.nodeType !== 1) return false;
    const tag = el.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
    return el.isContentEditable === true;
  }

  function onKeyDown(event) {
    if (event.altKey && !event.ctrlKey && !event.metaKey) {
      if (isTypingTarget(event.target)) return;
      if (!tracked.size) return;
      let handled = true;
      if (event.key === 'ArrowUp') bump(1);
      else if (event.key === 'ArrowDown') bump(-1);
      else if (event.key === '0') void applyUserSpeed(1);
      else if (event.key === '9') void applyUserSpeed(2);
      else if (event.key.toLowerCase() === 'm') toggleMute();
      else if (event.key.toLowerCase() === 'p') void requestPiP();
      else handled = false;
      if (!handled) return;
      event.preventDefault();
      event.stopPropagation();
    }
  }

  function activeMedia() {
    let best = null;
    let bestScore = 0;
    for (const el of tracked) {
      if (!el.isConnected || !(el instanceof HTMLVideoElement)) continue;
      const rect = el.getBoundingClientRect();
      const inView = rect.bottom > 0 && rect.top < window.innerHeight && rect.width >= 60 && rect.height >= 40;
      if (!inView) continue;
      const score = rect.width * rect.height * (el.paused ? 1 : 1.8);
      if (score > bestScore) {
        bestScore = score;
        best = el;
      }
    }
    return best;
  }

  function toggleMute() {
    const el = activeMedia();
    if (!el) return;
    el.muted = !el.muted;
    showIndicator();
  }

  async function requestPiP() {
    const el = activeMedia();
    if (!el) return false;
    try {
      if (document.pictureInPictureElement) {
        await document.exitPictureInPicture();
        return false;
      }
      if (el.disablePictureInPicture) el.disablePictureInPicture = false;
      await el.requestPictureInPicture();
      return true;
    } catch (_) {
      return false;
    }
  }

  function onFullscreenChange() {
    mountIndicator();
  }

  async function updateSetting(patch) {
    settings = { ...settings, ...patch };
    publishMainConfig();
    await storeSet({ settings: { ...settings } });
    if (settings.enabled) {
      enforceAll();
      applyFilters();
      for (const el of tracked) applyVolume(el);
    } else {
      restoreOriginal();
    }
    updateIndicator();
    reportBadge();
  }

  async function setFilters(patch) {
    const filters = { ...(settings.filters || {}), ...(patch || {}) };
    await updateSetting({ filters });
  }

  /* ------------------------------ 消息 ------------------------------ */

  function bindMessages() {
    chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
      if (!msg || typeof msg.type !== 'string' || msg.type.indexOf('sp:') !== 0) return undefined;
      switch (msg.type) {
        case 'sp:hello':
          sendResponse({
            ok: true,
            site: SITE_KEY,
            speed: target,
            videos: tracked.size,
            enabled: settings.enabled,
            locked: settings.lockSpeed,
            ghost: settings.ghostMode,
            indicator: settings.indicator,
            filters: settings.filters,
            volume: settings.volume,
            keepPitch: settings.keepPitch,
            rule: ruleSpeed,
            isTop: IS_TOP,
          });
          return undefined;
        case 'sp:set-speed':
          void applyUserSpeed(Number(msg.speed));
          sendResponse({ ok: true, speed: target });
          return undefined;
        case 'sp:bump':
          bump(Number(msg.direction) >= 0 ? 1 : -1);
          sendResponse({ ok: true, speed: target });
          return undefined;
        case 'sp:filters':
          void setFilters(msg.filters);
          sendResponse({ ok: true });
          return undefined;
        case 'sp:volume':
          void updateSetting({ volume: clamp(msg.value, 0, 1) });
          sendResponse({ ok: true });
          return undefined;
        case 'sp:pitch':
          void updateSetting({ keepPitch: msg.value !== false });
          sendResponse({ ok: true });
          return undefined;
        case 'sp:pip':
          void requestPiP().then((ok) => sendResponse({ ok }));
          return true;
        case 'sp:refresh':
          manualOverride = false;
          recomputeFromStore();
          sendResponse({ ok: true, speed: target });
          return undefined;
        default:
          return undefined;
      }
    });

    // 页面主世界（含控制台 API）发来的指令
    window.addEventListener('message', (event) => {
      if (event.source !== window) return;
      const data = event.data;
      if (!data || typeof data !== 'object' || data.__speedPilot == null) return;

      switch (data.__speedPilot) {
        case 'set': {
          const speed = Number(data.speed);
          if (Number.isFinite(speed)) void applyUserSpeed(speed);
          break;
        }
        case 'lock':
          void updateSetting({ lockSpeed: data.value !== false });
          break;
        case 'enabled':
          void updateSetting({ enabled: data.value !== false });
          break;
        case 'ghost':
          void updateSetting({ ghostMode: data.value !== false });
          break;
        case 'filters':
          void setFilters(data.value || {});
          break;
        case 'volume':
          void updateSetting({ volume: clamp(data.value, 0, 1) });
          break;
        case 'pitch':
          void updateSetting({ keepPitch: data.value !== false });
          break;
        case 'pip':
          void requestPiP();
          break;
        case 'media':
          scheduleScan(80, false);
          break;
        case 'shadow':
          scheduleScan(120, true);
          break;
        default:
          break;
      }
    });
  }

  function bindStorage() {
    chrome.storage.onChanged.addListener((changes, areaName) => {
      if (areaName !== 'local') return;

      const prev = { ...settings };
      const prevFilters = JSON.stringify(prev.filters);

      if (changes.settings) settings = { ...DEFAULTS, ...(changes.settings.newValue || {}) };
      if (changes[SITE_STORE_KEY]) {
        const value = changes[SITE_STORE_KEY].newValue;
        const stored = value == null ? NaN : Number(value);
        siteSpeed = Number.isFinite(stored) && stored > 0 ? stored : null;
      }

      publishMainConfig();

      if (changes.settings || changes[SITE_STORE_KEY]) {
        recomputeFromStore();
        updateIndicator();
      }

      if (changes.settings && settings.enabled) {
        // 滤镜 / 音量 / 音调 等设置变化后立即作用到现有媒体
        enforceAll();
        applyFilters();
        for (const el of tracked) applyVolume(el);
      }

      if (prev.enabled !== settings.enabled) {
        if (settings.enabled) {
          enforceAll();
          applyFilters();
        } else {
          restoreOriginal();
        }
      }

      if (prev.indicator !== settings.indicator) {
        if (settings.indicator) ensureIndicator();
        else if (UI.host) UI.host.style.display = 'none';
      }

      if (JSON.stringify(settings.filters) !== prevFilters) applyFilters();

      if (prev.lockSpeed !== settings.lockSpeed) {
        updateIndicator();
        publishMainConfig();
      }
    });
  }

  function bindEvents() {
    document.addEventListener('keydown', onKeyDown, true);
    document.addEventListener('fullscreenchange', onFullscreenChange, true);
    document.addEventListener('webkitfullscreenchange', onFullscreenChange, true);
    window.addEventListener('resize', () => mountIndicator(), { passive: true });

    document.addEventListener(
      'DOMContentLoaded',
      () => {
        scan(false);
        ensureIndicator();
      },
      { once: true }
    );

    bindMessages();
    bindStorage();
  }

  /* -------------------------------- 启动 -------------------------------- */

  async function boot() {
    const data = await storeGet({ settings: DEFAULTS, [SITE_STORE_KEY]: null });
    settings = { ...DEFAULTS, ...(data.settings || {}) };
    // 兜底：老版本设置里没有 filters/volume 等字段
    settings.filters = { ...DEFAULTS.filters, ...(settings.filters || {}) };

    const raw = data[SITE_STORE_KEY];
    const stored = raw == null ? NaN : Number(raw);
    siteSpeed = Number.isFinite(stored) && stored > 0 ? stored : null;
    ruleSpeed = matchRule();
    target = roundSpeed(effectiveSpeed());

    publishMainConfig();
    bindEvents();
    startWatchers();
    scan(true);
    ensureIndicator();
    if (settings.enabled) enforceAll();
    else restoreOriginal();
    reportBadge();
  }

  void boot();
})();
