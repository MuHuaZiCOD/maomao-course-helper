/*!
 * SpeedPilot · 控制台注入版（不需要扩展）
 *
 * 用法：打开任意视频页面 → F12 → Console → 粘贴本文件全部内容并回车。
 * 之后在控制台输入：
 *   speed(2)      设成 2×（0.1 ~ 16 之间）
 *   speed(1)      恢复 1×
 *   speed.stop()  停止接管并还原浏览器原生 playbackRate
 *
 * 原理：直接改写页面环境里的 HTMLMediaElement.prototype.playbackRate，
 * 站点自己的倍速逻辑再写 1× 会被当场改写成目标值（比定时轮询更硬）。
 * 注意：它对当前这个标签页有效，刷新即失效；也不会持久化。
 */
(() => {
  if (window.__speedPilotConsole) return window.__speedPilotConsole.help;

  const desc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'playbackRate');
  if (!desc || typeof desc.get !== 'function' || typeof desc.set !== 'function') {
    return '当前浏览器不支持修改 playbackRate';
  }

  const nativeGet = desc.get;
  const nativeSet = desc.set;

  let target = 2;
  let timer = 0;
  const state = { active: true };

  const apply = (el) => {
    try {
      if (Math.abs(el.playbackRate - target) > 0.005) nativeSet.call(el, target);
    } catch (_) {
      /* 忽略受保护播放器 */
    }
  };

  const applyAll = () => {
    try {
      document.querySelectorAll('video, audio').forEach(apply);
    } catch (_) {
      /* 忽略 */
    }
  };

  const hookedSet = function (value) {
    const next = Number(value);
    if (state.active && Number.isFinite(next) && Math.abs(next - target) > 0.005) {
      nativeSet.call(this, target); // 页面的写入被改写成目标速度
      return;
    }
    nativeSet.call(this, value);
  };
  hookedSet.__speedPilotConsole = true;

  try {
    Object.defineProperty(HTMLMediaElement.prototype, 'playbackRate', {
      configurable: true,
      enumerable: desc.enumerable,
      get: nativeGet,
      set: hookedSet,
    });
  } catch (error) {
    return '注入失败：' + (error && error.message);
  }

  const speed = (value) => {
    const next = Number(value);
    if (!Number.isFinite(next)) return target;
    target = Math.min(16, Math.max(0.1, next));
    applyAll();
    return target;
  };

  speed.stop = () => {
    state.active = false;
    clearInterval(timer);
    timer = 0;
    try {
      Object.defineProperty(HTMLMediaElement.prototype, 'playbackRate', desc);
    } catch (_) {
      /* 忽略 */
    }
    return '已停止接管，playbackRate 已还原';
  };

  speed.help = 'speed(2) 设置倍速 · speed(1) 恢复 · speed.stop() 停止接管';

  try {
    Object.defineProperty(window, 'speed', { configurable: true, get: () => speed });
  } catch (_) {
    window.speed = speed;
  }

  applyAll();
  timer = setInterval(applyAll, 1000); // 兜住后插入的视频
  window.__speedPilotConsole = speed;

  return `${speed.help}（当前 ${target}×）`;
})();
