/*!
 * SpeedPilot · 主世界注入脚本（manifest: world = "MAIN"）
 *
 * 借鉴 globalSpeed 的两套机制，跑在页面自己的 JS 环境里：
 *
 * 1) 直接接管 playbackRate / defaultPlaybackRate 的原型 setter：
 *    - 普通模式：站点写 1× 会被当场改写成目标速度（写不进去）；
 *    - 隐身模式：站点的读写都落到一个假视图上（它以为还是 1×），真身保持我们的速度，
 *      站点既察觉不到、也纠正不了。
 * 2) 钩住 Element.prototype.attachShadow：页面一创建 Shadow DOM 就通知内容脚本，
 *    立刻进去找 <video>，不用等下一次深扫。
 *
 * 与内容脚本的通信不走 chrome.* API（主世界拿不到），而是看 <html> 上的属性：
 *   data-speedpilot-rate / -lock / -enabled / -ghost
 *
 * 暴露 window.speedPilot 给控制台：
 *   speedPilot.set(2) · speedPilot.ghost(true/false) · speedPilot.real()（读真实速度）
 */
(() => {
  'use strict';

  if (window.__speedPilotMainWorld) return;
  window.__speedPilotMainWorld = true;

  const VERSION = '2.1.0'; // 与 manifest 保持一致
  const ATTR_RATE = 'data-speedpilot-rate';
  const ATTR_LOCK = 'data-speedpilot-lock';
  const ATTR_ENABLED = 'data-speedpilot-enabled';
  const ATTR_GHOST = 'data-speedpilot-ghost';
  const MIN_SPEED = 0.1;
  const MAX_SPEED = 16;
  const EPS = 0.005;
  const PROPS = ['playbackRate', 'defaultPlaybackRate'];

  const natives = {};
  for (const prop of PROPS) {
    try {
      natives[prop] = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, prop);
    } catch (_) {
      natives[prop] = null;
    }
  }
  if (!natives.playbackRate || typeof natives.playbackRate.set !== 'function') return;

  let desired = 1;
  let lockEnabled = true;
  let pluginEnabled = true;
  let ghostEnabled = false;

  // 站点「自以为」的速度值（隐身模式用）
  const ghostView = {
    playbackRate: new WeakMap(),
    defaultPlaybackRate: new WeakMap(),
  };

  // 页面写入先落到这个哑元素上，用来模仿原生 setter 的行为（含范围校验）
  const dummy = document.createElement('audio');

  const nativeGet = (prop, el) => {
    try {
      return natives[prop].get.call(el);
    } catch (_) {
      return 1;
    }
  };

  const nativeSet = (prop, el, value) => {
    try {
      natives[prop].set.call(el, value);
    } catch (_) {
      /* 受保护的播放器会拒绝 */
    }
  };

  /* ------------------------------ 配置同步 ------------------------------ */

  function readConfig() {
    const root = document.documentElement;
    if (!root) return;

    const rawRate = root.getAttribute(ATTR_RATE);
    if (rawRate != null) {
      const value = Number(rawRate);
      if (Number.isFinite(value) && value > 0) desired = Math.min(MAX_SPEED, Math.max(MIN_SPEED, value));
    }

    const rawLock = root.getAttribute(ATTR_LOCK);
    if (rawLock != null) lockEnabled = rawLock !== '0';

    const rawEnabled = root.getAttribute(ATTR_ENABLED);
    if (rawEnabled != null) pluginEnabled = rawEnabled !== '0';

    const nextGhost = root.getAttribute(ATTR_GHOST) === '1';
    if (nextGhost !== ghostEnabled) {
      ghostEnabled = nextGhost;
      // 切换时清掉「假视图」，让页面重新读到真实值（关掉隐身的那一刻）
      ghostView.playbackRate = new WeakMap();
      ghostView.defaultPlaybackRate = new WeakMap();
    }
  }

  /* ------------------------- playbackRate 接管 ------------------------- */

  function installOne(prop) {
    const native = natives[prop];
    if (!native || typeof native.set !== 'function') return false;

    let current;
    try {
      current = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, prop);
    } catch (_) {
      return false;
    }
    if (!current) return false;
    if (current.set && current.set.__speedPilotHook) return true;

    const setter = function (value) {
      const next = Number(value);

      if (!Number.isFinite(next)) {
        nativeSet(prop, this, value);
        return;
      }

      if (ghostEnabled) {
        // 隐身：页面的写入不落到真身上，只更新「它以为的值」。
        // 真身由内容脚本（隔离世界）设置，页面的 get 读不到。
        const clamped = Math.min(MAX_SPEED, Math.max(0.0625, next));
        nativeSet('playbackRate', dummy, clamped);
        ghostView[prop].set(this, clamped);
        return;
      }

      if (pluginEnabled && lockEnabled && Math.abs(next - desired) > EPS) {
        nativeSet(prop, this, desired);
        return;
      }

      nativeSet(prop, this, next);
    };
    setter.__speedPilotHook = true;

    try {
      Object.defineProperty(HTMLMediaElement.prototype, prop, {
        configurable: true,
        enumerable: current.enumerable,
        get: function () {
          if (ghostEnabled) {
            const seen = ghostView[prop].get(this);
            return seen === undefined ? 1 : seen;
          }
          return native.get.call(this);
        },
        set: setter,
      });
      return true;
    } catch (_) {
      return false;
    }
  }

  function installHooks() {
    for (const prop of PROPS) installOne(prop);
  }

  function enforce(el) {
    if (!pluginEnabled || !lockEnabled || !el) return;
    if (Math.abs(nativeGet('playbackRate', el) - desired) > EPS) {
      nativeSet('playbackRate', el, desired);
    }
  }

  function allMedia() {
    try {
      return document.querySelectorAll('video, audio');
    } catch (_) {
      return [];
    }
  }

  function enforceAll() {
    if (!pluginEnabled || !lockEnabled) return;
    for (const el of allMedia()) enforce(el);
  }

  /* --------------------------- 发现钩子 --------------------------- */

  // 页面一建 Shadow DOM 就通知内容脚本去扫（比定时深扫快得多）
  try {
    const nativeAttach = Element.prototype.attachShadow;
    if (typeof nativeAttach === 'function' && !nativeAttach.__speedPilotHook) {
      const attach = function (init) {
        const root = nativeAttach.call(this, init);
        try {
          window.postMessage({ __speedPilot: 'shadow' }, '*');
        } catch (_) {
          /* 忽略 */
        }
        return root;
      };
      attach.__speedPilotHook = true;
      attach.toString = () => nativeAttach.toString();
      Element.prototype.attachShadow = attach;
    }
  } catch (_) {
    /* 忽略 */
  }

  // 与 globalSpeed 一样：钩 play / pause / load，媒体一动就同步给内容脚本
  for (const method of ['play', 'pause', 'load']) {
    try {
      const proto = HTMLMediaElement.prototype;
      const original = proto[method];
      if (typeof original !== 'function' || original.__speedPilotHook) continue;
      const wrapped = function (...args) {
        const result = original.apply(this, args);
        try {
          window.postMessage({ __speedPilot: 'media' }, '*');
        } catch (_) {
          /* 忽略 */
        }
        return result;
      };
      wrapped.__speedPilotHook = true;
      wrapped.toString = () => original.toString();
      proto[method] = wrapped;
    } catch (_) {
      /* 忽略 */
    }
  }

  for (const type of ['play', 'playing', 'loadedmetadata', 'seeked']) {
    document.addEventListener(
      type,
      (event) => {
        const el = event.target;
        if (el instanceof HTMLMediaElement) enforce(el);
      },
      true
    );
  }

  function refresh() {
    readConfig();
    enforceAll();
  }

  try {
    new MutationObserver(refresh).observe(document, {
      subtree: true,
      attributes: true,
      attributeFilter: [ATTR_RATE, ATTR_LOCK, ATTR_ENABLED, ATTR_GHOST],
    });
  } catch (_) {
    /* 忽略 */
  }

  // 站点若重定义原型属性来「反倍速」，定期把钩子装回来
  window.setInterval(() => {
    for (const prop of PROPS) {
      let desc;
      try {
        desc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, prop);
      } catch (_) {
        continue;
      }
      if (!desc || !desc.set || !desc.set.__speedPilotHook) installOne(prop);
    }
  }, 2000);

  /* --------------------------- 控制台 API --------------------------- */

  function post(type, payload) {
    try {
      window.postMessage(Object.assign({ __speedPilot: type }, payload), '*');
    } catch (_) {
      /* 忽略 */
    }
  }

  const api = {
    version: VERSION,
    get speed() {
      return desired;
    },
    get locked() {
      return lockEnabled;
    },
    get enabled() {
      return pluginEnabled;
    },
    get ghosted() {
      return ghostEnabled;
    },
    set(value) {
      const n = Number(value);
      if (Number.isFinite(n)) post('set', { speed: n });
      return desired;
    },
    lock(value) {
      post('lock', { value: value !== false });
      return lockEnabled;
    },
    ghost(value) {
      post('ghost', { value: value !== false });
      return ghostEnabled;
    },
    /** 画面滤镜：speedPilot.filter({ brightness: 1.2, contrast: 1.1 }) */
    filter(patch) {
      if (patch && typeof patch === 'object') post('filters', { value: patch });
    },
    /** 音量 0 – 1 */
    volume(value) {
      const n = Number(value);
      if (Number.isFinite(n)) post('volume', { value: n });
    },
    /** 是否保持音调（false = 变速同时变调） */
    pitch(value) {
      post('pitch', { value: value !== false });
    },
    pip() {
      post('pip', {});
    },
    off() {
      post('enabled', { value: false });
    },
    on() {
      post('enabled', { value: true });
    },
    /** 真实 playbackRate（隐身模式下页面读不到的那个值） */
    real(el) {
      const target = el || document.querySelector('video, audio');
      if (!target) return null;
      return Math.round(nativeGet('playbackRate', target) * 1000) / 1000;
    },
    help() {
      return 'set(2) 速度 · ghost(true) 隐身 · real() 真实值 · filter({brightness:1.2}) 滤镜 · volume(0.5) · pitch(false) · pip() · lock(false) · off()/on()';
    },
  };

  try {
    Object.defineProperty(window, 'speedPilot', { configurable: true, get: () => api });
  } catch (_) {
    /* 忽略 */
  }

  /* ------------------------------ 启动 ------------------------------ */

  installHooks();
  readConfig();
  enforceAll();
})();
