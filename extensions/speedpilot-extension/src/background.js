/*!
 * SpeedPilot · 后台 Service Worker
 * 职责：维护工具栏角标（当前速度）、首次安装写入默认配置、导航时清理角标、
 *       响应「打开弹窗」请求（点页面上的速度圆环时用）。
 * 不做任何网络请求。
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
  audioBoost: false,
  filters: { brightness: 1, contrast: 1, saturation: 1, hue: 0, blur: 0 },
  rules: [],
};

const BADGE_COLOR = '#6366f1';
const BADGE_TEXT_COLOR = '#ffffff';

/** 角标最多 4 个字符，过长会被截断，这里先做降精度处理。 */
function badgeText(speed) {
  const n = Math.round(Number(speed) * 100) / 100;
  if (!Number.isFinite(n) || Math.abs(n - 1) < 0.01) return '';
  let text = `${n}x`;
  if (text.length > 4) text = `${Math.round(n * 10) / 10}x`;
  return text.slice(0, 4);
}

function setBadge(tabId, text) {
  if (typeof tabId !== 'number') return;
  try {
    chrome.action.setBadgeText({ tabId, text });
    if (text) {
      chrome.action.setBadgeBackgroundColor({ tabId, color: BADGE_COLOR });
      if (chrome.action.setBadgeTextColor) {
        chrome.action.setBadgeTextColor({ tabId, color: BADGE_TEXT_COLOR });
      }
    }
  } catch (_) {
    /* 受限页面（chrome:// 等）忽略 */
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || typeof msg.type !== 'string') return;

  if (msg.type === 'sp:badge') {
    const tabId = sender && sender.tab ? sender.tab.id : undefined;
    const enabled = msg.enabled !== false;
    const speed = Number(msg.speed) || 1;
    setBadge(tabId, enabled ? badgeText(speed) : '');
    sendResponse({ ok: true });
    return;
  }

  if (msg.type === 'sp:open-popup') {
    // 点页面上的速度圆环 → 打开扩展弹窗（需要用户手势，失败就静默）
    try {
      chrome.action.openPopup({ windowId: sender?.tab?.windowId }, () => {
        void chrome.runtime.lastError;
        sendResponse({ ok: true });
      });
      return true;
    } catch (_) {
      sendResponse({ ok: false });
      return;
    }
  }

  if (msg.type === 'sp:defaults') {
    sendResponse({ settings: { ...DEFAULTS } });
  }
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.local.get({ settings: null }, (data) => {
    if (chrome.runtime.lastError) return;
    if (!data.settings) chrome.storage.local.set({ settings: { ...DEFAULTS } });
  });
});

chrome.tabs.onUpdated.addListener((tabId, info) => {
  if (info && info.status === 'loading') setBadge(tabId, '');
});
