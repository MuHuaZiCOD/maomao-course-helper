/*!
 * SpeedPilot · popup 逻辑（v2.0）
 * 速度 / 画面滤镜 / 声音 / 网站规则 / 偏好，全部写 chrome.storage.local，
 * 内容脚本监听 storage 变化后立即生效。
 */
'use strict';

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
  filters: { brightness: 1, contrast: 1, saturation: 1, hue: 0, blur: 0 },
  rules: [],
};

/* 1–16× 整档 + 常用细分档；滑杆用对数刻度，0.25 / 1 / 4 / 16 等距分布 */
const INT_SPEEDS = Array.from({ length: 16 }, (_, i) => i + 1);
const FINE_SPEEDS = [0.5, 0.75, 1.25, 1.5];
const SLIDER_MIN = 0.25;
const SLIDER_MAX = 16;
const SLIDER_RATIO = Math.log(SLIDER_MAX / SLIDER_MIN); // ln64
const SITE_PREFIX = 'site:';
const MIN_SPEED = 0.1;
const MAX_SPEED = 16;

/** 速度 → 滑杆位置（0–1000） */
const speedToPos = (value) => {
  const v = Math.min(SLIDER_MAX, Math.max(SLIDER_MIN, Number(value) || 1));
  return Math.round((Math.log(v / SLIDER_MIN) / SLIDER_RATIO) * 1000);
};

/** 滑杆位置 → 速度 */
const posToSpeed = (pos) => {
  const p = Math.min(1000, Math.max(0, Number(pos) || 0)) / 1000;
  return round2(SLIDER_MIN * Math.pow(SLIDER_MAX / SLIDER_MIN, p));
};

const FX_DEFS = [
  { key: 'brightness', label: '亮度', min: 0.4, max: 2, step: 0.01, unit: '×', base: 1 },
  { key: 'contrast', label: '对比度', min: 0.4, max: 2, step: 0.01, unit: '×', base: 1 },
  { key: 'saturation', label: '饱和度', min: 0, max: 2, step: 0.01, unit: '×', base: 1 },
  { key: 'hue', label: '色相', min: -180, max: 180, step: 1, unit: '°', base: 0 },
  { key: 'blur', label: '模糊', min: 0, max: 6, step: 0.1, unit: 'px', base: 0 },
];

const FX_PRESETS = {
  standard: { brightness: 1, contrast: 1, saturation: 1, hue: 0, blur: 0 },
  bright: { brightness: 1.18, contrast: 1.06, saturation: 1.15, hue: 0, blur: 0 },
  night: { brightness: 0.78, contrast: 1.18, saturation: 1.05, hue: 0, blur: 0 },
  mono: { brightness: 1.02, contrast: 1.1, saturation: 0, hue: 0, blur: 0 },
};

const $ = (id) => document.getElementById(id);

const state = {
  tabId: null,
  host: '',
  supported: false,
  alive: false,
  videos: 0,
  settings: { ...DEFAULTS },
  current: 1,
};

const clamp = (value, min, max) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return min;
  return Math.min(max, Math.max(min, n));
};
const round2 = (value) => Math.round(clamp(value, MIN_SPEED, MAX_SPEED) * 100) / 100;
const fmt = (value) => `${round2(value)}×`;
const fmtFx = (def, value) => `${Number(value).toFixed(def.step < 0.1 ? 2 : 1).replace(/\.0$/, '')}${def.unit}`;

/* ------------------------------ 基础封装 ------------------------------ */

const storeGet = (keys) =>
  new Promise((resolve) => {
    try {
      chrome.storage.local.get(keys, (data) => {
        void chrome.runtime.lastError;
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
        void chrome.runtime.lastError;
        resolve();
      });
    } catch (_) {
      resolve();
    }
  });

const queryActiveTab = () =>
  new Promise((resolve) => {
    try {
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        void chrome.runtime.lastError;
        resolve((tabs && tabs[0]) || null);
      });
    } catch (_) {
      resolve(null);
    }
  });

const sendTab = (tabId, message, frameId) =>
  new Promise((resolve) => {
    if (tabId == null) {
      resolve(null);
      return;
    }
    try {
      const options = typeof frameId === 'number' ? { frameId } : undefined;
      chrome.tabs.sendMessage(tabId, message, options, (resp) => {
        void chrome.runtime.lastError;
        resolve(resp || null);
      });
    } catch (_) {
      resolve(null);
    }
  });

async function ensureContent(tabId) {
  const first = await sendTab(tabId, { type: 'sp:hello' }, 0);
  if (first && first.ok) return first;
  try {
    await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      files: ['src/content.js'],
    });
    await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      files: ['src/main-world.js'],
      world: 'MAIN',
    });
  } catch (_) {
    return null;
  }
  return await sendTab(tabId, { type: 'sp:hello' }, 0);
}

function hostOf(url) {
  try {
    const u = new URL(url);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
    return u.hostname.toLowerCase().replace(/^www\./, '');
  } catch (_) {
    return '';
  }
}

/* ------------------------------ 渲染 ------------------------------ */

function renderSpeed() {
  const speedEl = $('speed');
  speedEl.textContent = fmt(state.current);

  const slider = $('slider');
  const pos = speedToPos(state.current);
  if (slider.value !== String(pos)) slider.value = String(pos);
  slider.style.setProperty('--fill', `${pos / 10}%`);

  for (const btn of $('int-grid').children) {
    btn.dataset.active = Math.abs(Number(btn.dataset.speed) - state.current) < 0.015 ? 'true' : 'false';
  }
  for (const btn of $('fine-row').children) {
    btn.dataset.active = Math.abs(Number(btn.dataset.speed) - state.current) < 0.015 ? 'true' : 'false';
  }
  const custom = $('custom-speed');
  if (custom && document.activeElement !== custom) custom.value = String(round2(state.current));
}

function bumpSpeedLabel() {
  const el = $('speed');
  el.classList.remove('bump');
  void el.offsetWidth;
  el.classList.add('bump');
  setTimeout(() => el.classList.remove('bump'), 220);
}

function renderStatus() {
  let text;
  if (!state.supported) text = '不支持此页面';
  else if (!state.alive) text = '未连接 · 刷新页面或该页禁止注入';
  else if (state.videos > 0) text = `监控中 · ${state.videos} 个媒体`;
  else text = '本页暂未发现视频';

  $('status').textContent = text;
  $('site-line').textContent = state.supported
    ? state.host || '此页面'
    : '浏览器内部页 / 扩展商店等页面无法注入脚本';

  document.body.classList.toggle('unsupported', !state.supported);

  const power = $('power');
  power.setAttribute('aria-checked', state.settings.enabled ? 'true' : 'false');
  power.title = state.settings.enabled ? '已启用，点击暂停' : '已暂停，点击启用';

  $('remember').checked = state.settings.rememberPerSite !== false;
  $('lock').checked = state.settings.lockSpeed !== false;
  $('ghost').checked = state.settings.ghostMode === true;
  $('indicator').checked = state.settings.indicator !== false;
  $('pitch').checked = state.settings.keepPitch !== false;
}

function renderFx() {
  const wrap = $('fx');
  const filters = state.settings.filters || DEFAULTS.filters;

  if (!wrap.children.length) {
    for (const def of FX_DEFS) {
      const row = document.createElement('div');
      row.className = 'fx-row';

      const label = document.createElement('span');
      label.textContent = def.label;

      const input = document.createElement('input');
      input.type = 'range';
      input.min = String(def.min);
      input.max = String(def.max);
      input.step = String(def.step);
      input.dataset.fx = def.key;
      input.setAttribute('aria-label', def.label);

      const out = document.createElement('output');
      row.append(label, input, out);
      wrap.append(row);

      input.addEventListener('input', () => {
        const value = Number(input.value);
        out.textContent = fmtFx(def, value);
        input.style.setProperty('--fill', `${((value - def.min) / (def.max - def.min)) * 100}%`);
        queueFx({ [def.key]: value });
      });
    }
  }

  for (const def of FX_DEFS) {
    const input = wrap.querySelector(`input[data-fx="${def.key}"]`);
    if (!input) continue;
    const value = Number(filters[def.key]);
    const safe = Number.isFinite(value) ? clamp(value, def.min, def.max) : def.base;
    input.value = String(safe);
    const out = input.parentElement.querySelector('output');
    if (out) out.textContent = fmtFx(def, safe);
    input.style.setProperty('--fill', `${((safe - def.min) / (def.max - def.min)) * 100}%`);
  }
}

function renderAudio() {
  const volume = Number(state.settings.volume);
  const value = Number.isFinite(volume) ? clamp(volume, 0, 1) : 1;
  const input = $('volume');
  input.value = String(value);
  input.style.setProperty('--fill', `${value * 100}%`);
  $('volume-val').textContent = `${Math.round(value * 100)}%`;
}

function renderRules() {
  const list = $('rules');
  list.textContent = '';
  const rules = Array.isArray(state.settings.rules) ? state.settings.rules : [];

  if (!rules.length) {
    const li = document.createElement('li');
    li.className = 'empty';
    li.textContent = '还没有规则';
    list.append(li);
    return;
  }

  for (const rule of rules) {
    const li = document.createElement('li');

    const pattern = document.createElement('span');
    pattern.textContent = String(rule.pattern || '');
    pattern.title = String(rule.pattern || '');

    const speed = document.createElement('b');
    speed.textContent = fmt(Number(rule.speed) || 1);

    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'del';
    del.textContent = '✕';
    del.title = '删除规则';
    del.dataset.id = String(rule.id || '');

    li.append(pattern, speed, del);
    list.append(li);
  }
}

function renderAll() {
  renderSpeed();
  renderStatus();
  renderFx();
  renderAudio();
  renderRules();
}

/* ------------------------------ 操作 ------------------------------ */

let fxTimer = 0;
let volumeTimer = 0;
function queueFx(patch) {
  state.settings.filters = { ...(state.settings.filters || {}), ...patch };
  window.clearTimeout(fxTimer);
  fxTimer = window.setTimeout(() => {
    void storeSet({ settings: { ...state.settings } });
  }, 90);
}

async function patchSettings(patch, options = {}) {
  state.settings = { ...state.settings, ...patch };
  await storeSet({ settings: { ...state.settings } });
  renderStatus();
  renderSpeed();

  if (options.refresh) {
    await sendTab(state.tabId, { type: 'sp:refresh' });
    const hello = await sendTab(state.tabId, { type: 'sp:hello' }, 0);
    if (hello && hello.ok) {
      state.current = round2(hello.speed);
      renderSpeed();
    }
  }
}

async function applySpeed(value) {
  const next = round2(value);
  state.current = next;
  renderSpeed();
  bumpSpeedLabel();

  if (!state.settings.enabled) {
    await patchSettings({ enabled: true });
  }

  await sendTab(state.tabId, { type: 'sp:set-speed', speed: next });

  if (state.host) {
    await storeSet({ [SITE_PREFIX + state.host]: next });
  }

  const hello = await sendTab(state.tabId, { type: 'sp:hello' }, 0);
  if (hello && hello.ok) {
    state.alive = true;
    state.videos = Number(hello.videos) || 0;
    renderStatus();
  }
}

async function addRule(pattern, speed) {
  const rules = Array.isArray(state.settings.rules) ? [...state.settings.rules] : [];
  rules.push({
    id: `r${Date.now()}`,
    pattern,
    speed: round2(speed),
    enabled: true,
  });
  await patchSettings({ rules }, { refresh: true });
  renderRules();
}

async function removeRule(id) {
  const rules = (state.settings.rules || []).filter((rule) => String(rule.id) !== id);
  await patchSettings({ rules }, { refresh: true });
  renderRules();
}

/* ------------------------------ 初始化 ------------------------------ */

function buildSpeedButtons() {
  const intGrid = $('int-grid');
  for (const speed of INT_SPEEDS) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.dataset.speed = String(speed);
    btn.textContent = String(speed);
    btn.title = `${speed}×`;
    btn.addEventListener('click', () => {
      void applySpeed(speed);
    });
    intGrid.append(btn);
  }

  const fineRow = $('fine-row');
  for (const speed of FINE_SPEEDS) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.dataset.speed = String(speed);
    btn.textContent = fmt(speed);
    btn.addEventListener('click', () => {
      void applySpeed(speed);
    });
    fineRow.append(btn);
  }
}

function bindEvents() {
  $('power').addEventListener('click', () => {
    void patchSettings({ enabled: !state.settings.enabled });
  });

  $('remember').addEventListener('change', (e) => {
    void patchSettings({ rememberPerSite: e.target.checked }, { refresh: true });
  });
  $('lock').addEventListener('change', (e) => {
    void patchSettings({ lockSpeed: e.target.checked });
  });
  $('ghost').addEventListener('change', (e) => {
    void patchSettings({ ghostMode: e.target.checked });
  });
  $('indicator').addEventListener('change', (e) => {
    void patchSettings({ indicator: e.target.checked });
  });
  $('pitch').addEventListener('change', (e) => {
    void patchSettings({ keepPitch: e.target.checked });
  });

  $('slider').addEventListener('input', (e) => {
    state.current = posToSpeed(e.target.value);
    renderSpeed();
  });
  $('slider').addEventListener('change', (e) => {
    void applySpeed(posToSpeed(e.target.value));
  });

  const applyCustom = () => {
    const input = $('custom-speed');
    const value = clamp(Number(input.value), MIN_SPEED, MAX_SPEED);
    input.value = String(round2(value));
    void applySpeed(value);
  };
  $('custom-apply').addEventListener('click', applyCustom);
  $('custom-speed').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      applyCustom();
    }
  });

  for (const btn of document.querySelectorAll('[data-bump]')) {
    btn.addEventListener('click', () => {
      const step = Number(state.settings.step) > 0 ? Number(state.settings.step) : 0.25;
      const delta = Number(btn.dataset.bump) > 0 ? step : -step;
      void applySpeed(clamp(state.current + delta, 0.25, MAX_SPEED));
    });
  }

  $('reset').addEventListener('click', () => {
    void applySpeed(1);
  });

  $('pip').addEventListener('click', async () => {
    await sendTab(state.tabId, { type: 'sp:pip' });
    window.setTimeout(() => window.close(), 260);
  });

  $('volume').addEventListener('input', (e) => {
    const value = clamp(e.target.value, 0, 1);
    e.target.style.setProperty('--fill', `${value * 100}%`);
    $('volume-val').textContent = `${Math.round(value * 100)}%`;
    state.settings.volume = value;
    window.clearTimeout(volumeTimer);
    volumeTimer = window.setTimeout(() => {
      void storeSet({ settings: { ...state.settings } });
    }, 90);
  });

  $('fx-reset').addEventListener('click', () => {
    state.settings.filters = { ...DEFAULTS.filters };
    void storeSet({ settings: { ...state.settings } });
    renderFx();
  });

  document.querySelector('.fx-presets').addEventListener('click', (e) => {
    const preset = e.target instanceof Element ? e.target.closest('button[data-fx]') : null;
    if (!preset) return;
    const key = preset.dataset.fx;
    if (!key || !FX_PRESETS[key]) return;
    state.settings.filters = { ...FX_PRESETS[key] };
    void storeSet({ settings: { ...state.settings } });
    renderFx();
  });

  $('rule-add-btn').addEventListener('click', () => {
    const form = $('rule-form');
    form.hidden = !form.hidden;
    if (!form.hidden) $('rule-pattern').focus();
  });

  $('rule-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const pattern = $('rule-pattern').value.trim();
    const speed = Number($('rule-speed').value);
    if (!pattern || !Number.isFinite(speed) || speed < 0.1 || speed > 16) return;
    $('rule-pattern').value = '';
    $('rule-form').hidden = true;
    void addRule(pattern, speed);
  });

  $('rules').addEventListener('click', (e) => {
    const btn = e.target instanceof Element ? e.target.closest('button.del') : null;
    if (!btn || !btn.dataset.id) return;
    void removeRule(btn.dataset.id);
  });
}

async function init() {
  const verEl = $('ver');
  if (verEl) {
    try {
      verEl.textContent = chrome.runtime.getManifest().version;
    } catch (_) {
      /* 忽略 */
    }
  }

  buildSpeedButtons();
  bindEvents();

  const tab = await queryActiveTab();
  state.tabId = tab ? tab.id : null;
  state.host = hostOf(tab ? tab.url : '');
  state.supported = Boolean(state.host);

  const data = await storeGet(null);
  state.settings = { ...DEFAULTS, ...((data && data.settings) || {}) };
  state.settings.filters = { ...DEFAULTS.filters, ...(state.settings.filters || {}) };

  const raw = state.host ? data[SITE_PREFIX + state.host] : null;
  const stored = raw == null ? NaN : Number(raw);
  state.current = round2(
    state.settings.rememberPerSite && Number.isFinite(stored) && stored > 0
      ? stored
      : state.settings.globalSpeed
  );

  renderAll();

  if (!state.supported) return;

  const hello = await ensureContent(state.tabId);
  if (hello && hello.ok) {
    state.alive = true;
    state.videos = Number(hello.videos) || 0;
    state.current = round2(hello.speed);
    if (hello.site) state.host = hello.site;
    if (typeof hello.enabled === 'boolean') state.settings.enabled = hello.enabled;
    renderAll();
  } else {
    state.alive = false;
    renderStatus();
  }

  chrome.storage.onChanged.addListener((changes, areaName) => {
    if (areaName !== 'local') return;
    if (changes.settings) {
      const prevFilters = JSON.stringify(state.settings.filters);
      state.settings = { ...DEFAULTS, ...(changes.settings.newValue || {}) };
      state.settings.filters = { ...DEFAULTS.filters, ...(state.settings.filters || {}) };
      renderStatus();
      renderAudio();
      renderRules();
      if (JSON.stringify(state.settings.filters) !== prevFilters) renderFx();
    }
  });
}

void init();
