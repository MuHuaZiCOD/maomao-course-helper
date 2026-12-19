#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
智慧职教（zjy2.icve.com.cn）课件自动下一节。

逻辑：
  * 当前课件是视频：等视频真正播放完，再点击页脚「下一个课件：xxx」右边的链接；
  * 当前课件不是视频（PPT / 文档等）：等若干秒加载后，直接点击「下一个课件」链接；
  * 点击后如果页面自己跳到了下一节，则不会再重复点击，避免跳漏课件；
  * 遇到「我知道了 / 继续学习」类的弹窗会尝试点掉，让视频继续；
  * 全部课件学完后自动结束（或加 --keep-open 保持浏览器打开）。

首次运行会打开一个独立的 Edge 窗口（配置保存在 .browser-profile 目录），
登录一次后下次不用再登录。登录并进入课件学习页后，脚本会自动开始。
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Optional
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from playwright.sync_api import (
    ElementHandle,
    Frame,
    Page,
    TimeoutError as PWTimeout,
    sync_playwright,
)


# --------------------------------------------------------------------------- #
# 常量与页面脚本
# --------------------------------------------------------------------------- #

DEFAULT_URL = "https://zjy2.icve.com.cn/study/v2/index"
COURSE_INDEX_URL = "https://zjy2.icve.com.cn/study/v2/coursePreview/spoccourseIndex"
SSO_URL = ("https://sso.icve.com.cn/sso/auth_v2?mode=simple"
           "&redirect=https%3A%2F%2Fzjy2.icve.com.cn%2Fadmin%2Fpedding"
           "&source=15")
NEXT_LABEL = "下一个课件"
DEFAULT_ZOOM_RULES = [
    {"match": "courseware", "zoom": 0.33},
    {"match": "spoccourseIndex", "zoom": 1.0},
    {"match": "coursePreview", "zoom": 1.0},
    {"match": "login", "zoom": 1.0},
    {"match": "passport", "zoom": 1.0},
    {"match": "study/v2/index", "zoom": 1.0},
    {"match": "study", "zoom": 0.33},
    {"match": "zjy2.icve.com.cn", "zoom": 1.0},
]
LAST_TEXTS = {"无", "暂无", "没有", "没有了", "已学完", "已全部学完", "-", "—", "－"}
DIALOG_TEXTS = ["继续学习", "我知道了", "知道了"]
UMOOC_LOGIN_URL = "https://umooc.ulearning.cn/pc.html#/login"
UMOOC_COURSE_PREFIX = "https://ua.ulearning.cn/learnCourse/learnCourse.html"
UMOOC_COURSE_LIST_URL = "https://courseweb.ulearning.cn/ulearning/index.html#/index/courseList"
UMOOC_PROFILE_URL = "https://courseweb.ulearning.cn/ulearning/index.html#/user/personalInfo"
UMOOC_TEXTBOOK_URL = "https://courseweb.ulearning.cn/ulearning/index.html#/course/textbook?courseId="
UMOOC_HOME_URL = "https://courseweb.ulearning.cn/ulearning/index.html#/index/courseList"
DEFAULT_AI_CUSTOM_PROMPT = "仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里"

# 在页面里找「下一个课件：」右边那个可点击控件。
# 兼容真实页面结构： <div class="next">下一个课件：<a class="el-link"><span>下一节名字</span></a></div>
JS_FIND_NEXT = r"""
({labelText, selectors}) => {
  const norm = t => (t || '').replace(/\s+/g, '');
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    if (parseFloat(s.opacity || '1') <= 0.05) return false;
    return true;
  };
  const clickable = el =>
    el && visible(el) &&
    !el.hasAttribute('disabled') &&
    el.getAttribute('aria-disabled') !== 'true' &&
    !el.classList.contains('is-disabled');

  // 1) 用户自己指定的选择器（应对改版）
  for (const sel of (selectors || [])) {
    try {
      for (const el of document.querySelectorAll(sel)) {
        if (clickable(el)) return el;
      }
    } catch (e) { /* 忽略非法选择器 */ }
  }

  // 2) 站点自带的 .next 容器
  for (const box of document.querySelectorAll('.next')) {
    if (!clickable(box)) continue;
    if (!norm(box.textContent).includes(labelText)) continue;
    for (const el of box.querySelectorAll('a, button')) {
      if (clickable(el)) return el;
    }
    // 有些版本把整块做成可点击
    if (clickable(box) && norm(box.textContent) !== labelText) return box;
  }

  // 3) 紧跟在「下一个课件：」文字后面的链接
  const controls = [...document.querySelectorAll('a, button')].filter(clickable);
  for (const el of controls) {
    let node = el.previousSibling;
    while (node) {
      const t = norm(node.textContent);
      if (t) {
        if (t.includes(labelText)) return el;
        break;
      }
      node = node.previousSibling;
    }
    const parent = el.parentElement;
    if (parent && norm(parent.textContent).startsWith(labelText) &&
        parent.children.length <= 8) {
      return el;
    }
  }

  // 4) 控件文字本身包含「下一个课件」
  for (const el of controls) {
    if (norm(el.textContent).includes(labelText)) return el;
  }
  return null;
}
"""

# 判断页脚是否已经显示「下一个课件：无」之类的结束标记
JS_END_MARKER = r"""
(labelText) => {
  const norm = t => (t || '').replace(/\s+/g, '');
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    return r.width > 2 && r.height > 2;
  };
  const lastSet = new Set(%s);
  for (const box of document.querySelectorAll('.next')) {
    if (!visible(box)) continue;
    const t = norm(box.textContent);
    if (!t.includes(labelText)) continue;
    let rest = t.replace(labelText, '').replace(/^[:：]/, '');
    if (lastSet.has(rest)) return true;
  }
  return false;
}
""" % (repr(list(LAST_TEXTS)).replace("'", '"'),)

# --------------------------------------------------------------------------- #
# 在「学习空间」首页按课程名 + 班级选中课程卡片，点击「学习」进入课程
JS_SELECT_COURSE_CARD = r"""
(payload) => {
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  const targetName = norm(payload.name || '');
  const targetClass = norm(payload.cls || '');
  const cards = Array.from(document.querySelectorAll('.course_mask'));
  let best = null, bestScore = -1;
  for (let i = 0; i < cards.length; i++) {
    const card = cards[i];
    const nameEl = card.querySelector('.course_name');
    const name = norm(nameEl ? nameEl.textContent : '');
    const text = norm(card.innerText || card.textContent || '');
    let score = 0;
    if (targetName && name === targetName) score += 6;
    else if (targetName && name.includes(targetName)) score += 3;
    if (targetClass && text.includes(targetClass)) score += 4;
    if (score > bestScore) { bestScore = score; best = card; }
  }
  if (!best || bestScore <= 0) {
    return {
      ok: false,
      count: cards.length,
      names: cards.map(c => norm((c.querySelector('.course_name') || {}).textContent)).slice(0, 20)
    };
  }
  const btn = best.querySelector('.course_btn') || best;
  btn.click();
  const pickedName = best.querySelector('.course_name');
  return {ok: true, name: norm(pickedName ? pickedName.textContent : ''), index: cards.indexOf(best), count: cards.length};
}
"""

# 自动选择下一个未完成模块（课程首页 spoccourseIndex）
# --------------------------------------------------------------------------- #
# 模块行：.list > .listItem[id$="_fm"]，进度在 [role=progressbar][aria-valuenow] 或「已学：x%」
JS_AUTO_MODULE_LIST = r"""
() => {
  const rows = Array.from(document.querySelectorAll('.list > .listItem[id$="_fm"]'));
  const parse = (el) => {
    const bar = el.querySelector(':scope > .items [role="progressbar"]');
    if (bar) {
      const value = parseInt(bar.getAttribute('aria-valuenow'), 10);
      if (!Number.isNaN(value)) return value;
    }
    const texts = Array.from(el.querySelectorAll(':scope > .items .el-progress__text'));
    for (const node of texts) {
      const m = /(\d+)\s*%/.exec(node.textContent || '');
      if (m) return parseInt(m[1], 10);
    }
    return null;
  };
  return rows.map((el) => {
    const titleEl = el.querySelector(':scope > .items .tit');
    return {
      id: el.id,
      title: (titleEl ? titleEl.textContent : '').trim(),
      value: parse(el),
      expanded: Array.from(el.children).some((child) => child.id && child.querySelector('.iChild')),
    };
  });
}
"""

# 点击模块行展开小节
JS_AUTO_MODULE_EXPAND = r"""
(moduleId) => new Promise((resolve) => {
  const row = document.getElementById(moduleId);
  if (!row) return resolve(false);
  const hasSections = () => Array.from(row.children).some((child) => child.id && child.querySelector('.iChild'));
  if (hasSections()) return resolve(true);
  const targets = [
    row.querySelector(':scope > .items .tit'),
    row.querySelector(':scope > .items'),
    row,
  ].filter(Boolean);
  let index = 0;
  const attempt = () => {
    if (hasSections()) return resolve(true);
    if (index >= targets.length) return resolve(false);
    const target = targets[index++];
    try { target.click(); } catch (e) {}
    let waited = 0;
    const timer = setInterval(() => {
      waited += 150;
      if (hasSections()) {
        clearInterval(timer);
        resolve(true);
        return;
      }
      if (waited >= 2600) {
        clearInterval(timer);
        setTimeout(attempt, 100);
      }
    }, 150);
  };
  attempt();
})
"""

# 逐个小节展开（懒加载 .fList），按 DOM 顺序收集课件叶子与进度
JS_AUTO_MODULE_LEAVES = r"""
async ({moduleId, skipPattern}) => {
  const row = document.getElementById(moduleId);
  if (!row) return {ok: false, reason: 'missing', leaves: []};
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let skip = null;
  try { skip = new RegExp(skipPattern, 'i'); } catch (e) { skip = null; }
  const percentOf = (el) => {
    if (!el) return null;
    const m = /(\d+)\s*%/.exec(el.textContent || '');
    return m ? parseInt(m[1], 10) : null;
  };
  const sections = Array.from(row.children).filter((c) => c.id && c.querySelector('.iChild'));
  const leaves = [];
  const walk = (parent, sectionTitle, groupTitle) => {
    Array.from(parent.children).forEach((el) => {
      if (!el.id) return;
      if (el.classList.contains('fItem')) {
        const nameNode = el.querySelector('.fIteml .name') || el.querySelector('.name');
        leaves.push({
          id: el.id,
          name: nameNode ? nameNode.textContent.trim() : '',
          section: sectionTitle,
          group: groupTitle,
          percent: percentOf(el.querySelector('.ziProgress')),
        });
      } else if (el.classList.contains('fwenjianjia')) {
        const nameNode = el.querySelector(':scope > .fwi .name') || el.querySelector('.name');
        const name = nameNode ? nameNode.textContent.trim() : '';
        const ownProgress = el.querySelector(':scope > .fwi .ziProgress');
        const hasChildren = !!el.querySelector('.fItem[id], .fwenjianjia[id]');
        if (!hasChildren) {
          leaves.push({
            id: el.id,
            name,
            section: sectionTitle,
            group: groupTitle,
            percent: percentOf(ownProgress || el.querySelector('.ziProgress')),
          });
        } else {
          walk(el, sectionTitle, groupTitle ? (groupTitle + ' / ' + name) : name);
        }
      }
    });
  };
  for (const sec of sections) {
    const secTitleEl = sec.querySelector(':scope > .items .tit');
    const secTitle = (secTitleEl ? secTitleEl.textContent : '').trim();
    if (skip && skip.test(secTitle)) continue;
    const fList = sec.querySelector(':scope > .fList');
    if (!fList) continue;
    if (!fList.children.length) {
      const target = secTitleEl || sec.querySelector(':scope > .items');
      if (target) {
        try { target.click(); } catch (e) {}
      }
      let waited = 0;
      while (waited < 5000 && !fList.children.length) {
        await sleep(200);
        waited += 200;
      }
    }
    if (!fList.children.length) continue;
    walk(fList, secTitle, '');
  }
  return {
    ok: true,
    title: ((row.querySelector(':scope > .items .tit') || {}).textContent || '').trim(),
    sections: sections.map((s) => ((s.querySelector(':scope > .items .tit') || {}).textContent || '').trim()),
    leaves,
  };
}
"""

# 点击课件叶子（先点内部行，再退回点容器本身）
JS_AUTO_CLICK_LEAF = r"""
({leafId, mode}) => {
  const el = document.getElementById(leafId);
  if (!el) return false;
  let target = el;
  if (mode !== 'self') {
    target = el.classList.contains('fwenjianjia')
      ? (el.querySelector(':scope > .fwi') || el)
      : (el.querySelector('.fIteml') || el);
  }
  try {
    target.click();
    return true;
  } catch (e) {
    return false;
  }
}
"""

# 读取 <video> 的状态（可见性、进度、是否结束、播放速率）
JS_VIDEO_INFO = r"""
v => {
  const r = v.getBoundingClientRect();
  const s = getComputedStyle(v);
  const num = x => (typeof x === 'number' && isFinite(x)) ? x : 0;
  return {
    visible: r.width > 20 && r.height > 20 && s.display !== 'none' &&
             s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05,
    paused: !!v.paused,
    ended: !!v.ended,
    t: num(v.currentTime),
    d: num(v.duration),
    ready: num(v.readyState),
    rate: num(v.playbackRate),
    src: v.currentSrc || v.src || '',
    area: r.width * r.height,
  };
}
"""

# 在弹窗里找「继续学习 / 我知道了」按钮
JS_DIALOG_BUTTON = r"""
(texts) => {
  const norm = t => (t || '').replace(/\s+/g, '');
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s.display !== 'none' && s.visibility !== 'hidden';
  };
  const wanted = new Set(texts);
  const dialogs = [...document.querySelectorAll(
    '.el-dialog, .el-message-box, .el-drawer, [role="dialog"], .ant-modal, .modal, .v-modal'
  )].filter(visible);
  for (const dlg of dialogs) {
    for (const el of dlg.querySelectorAll('button, .el-button, a')) {
      if (visible(el) && wanted.has(norm(el.textContent))) return el;
    }
  }
  return null;
}
"""

# 页面上是否含有「下一个课件」这几个字（包括暂时被隐藏的元素）
JS_HAS_NEXT_LABEL = r"""
(labelText) => {
  try {
    const text = (document.body ? document.body.textContent : '') ||
                 (document.documentElement ? document.documentElement.textContent : '') || '';
    return text.includes(labelText);
  } catch (e) {
    return false;
  }
}
"""

# 主文档还能滚多少
JS_SCROLL_METRICS = r"""
() => {
  const doc = document.scrollingElement || document.documentElement;
  return {
    max: Math.max(0, doc.scrollHeight - doc.clientHeight),
    height: doc.clientHeight || window.innerHeight || 800,
    y: window.scrollY || doc.scrollTop || 0,
  };
}
"""

# 把主文档（以及一个较大的内部滚动容器）滚到指定比例
JS_SCROLL_FRACTION = r"""
(f) => {
  const doc = document.scrollingElement || document.documentElement;
  const max = Math.max(0, doc.scrollHeight - doc.clientHeight);
  doc.scrollTop = max * f;
  let used = 0;
  for (const el of document.querySelectorAll('div, main, section, article')) {
    if (used >= 3) break;
    const m = el.scrollHeight - el.clientHeight;
    if (m < 120 || el.clientHeight < 160) continue;
    const s = getComputedStyle(el);
    if (!/(auto|scroll|overlay)/.test(s.overflowY)) continue;
    el.scrollTop = m * f;
    used += 1;
  }
  return { max };
}
"""

# 按文字、正则和位置查找元素；优先选内容更小、更靠内的节点
JS_FIND_TEXT = r"""
({text, pattern, contains, minWidth, yMin, yMax, preferProgress, preferTop}) => {
  const norm = t => (t || '').replace(/\s+/g, '');
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    if (parseFloat(s.opacity || '1') <= 0.05) return false;
    return true;
  };
  const needle = norm(text || '');
  const re = pattern ? new RegExp(pattern) : null;
  let best = null;
  let bestScore = -Infinity;
  const nodes = document.querySelectorAll(
    'div, span, a, li, p, h1, h2, h3, h4, strong, button, label'
  );
  for (const el of nodes) {
    if (!visible(el)) continue;
    const own = norm(el.textContent);
    if (!own) continue;
    if (re) {
      if (!re.test(own)) continue;
    } else if (contains ? !own.includes(needle) : own !== needle) {
      continue;
    }
    const r = el.getBoundingClientRect();
    if (r.width < (minWidth || 0)) continue;
    if (yMin != null && r.top < yMin) continue;
    if (yMax != null && r.top > yMax) continue;

    let score = 0;
    score -= r.width * r.height * 0.0002;
    score -= own.length * 0.12;
    if (preferTop) score -= r.top * 0.5;
    if (preferProgress) {
      let p = el.parentElement;
      for (let i = 0; i < 4 && p; i += 1, p = p.parentElement) {
        if (norm(p.textContent).includes('已学')) {
          score += 220;
          break;
        }
      }
    }
    if (score > bestScore) {
      best = el;
      bestScore = score;
    }
  }
  return best;
}
"""

# 从标题往上找“行”容器
JS_ROW_OF = r"""
(el) => {
  const norm = t => (t || '').replace(/\s+/g, '');
  let node = el;
  for (let i = 0; i < 5 && node.parentElement; i += 1) {
    node = node.parentElement;
    const text = norm(node.textContent);
    const children = node.children ? node.children.length : 0;
    if (text.includes('已学') || children >= 2) {
      const r = node.getBoundingClientRect();
      if (r.height > 8 && r.height < 160) return node;
    }
  }
  return el.parentElement;
}
"""

# 在行容器里找左侧的小箭头 / 展开图标
JS_FIND_ARROW = r"""
(row) => {
  const r = row.getBoundingClientRect();
  const candidates = [...row.querySelectorAll('i, span, div, svg, button, img')];
  const cls = el => String(el.className && el.className.baseVal !== undefined
    ? el.className.baseVal : (el.className || ''));
  for (const el of candidates) {
    const c = cls(el);
    if (/arrow|caret|expand|toggle|fold|switch|icon/i.test(c)) {
      const b = el.getBoundingClientRect();
      if (b.width > 1 && b.height > 1) return el;
    }
  }
  let best = null;
  let bestX = Infinity;
  for (const el of candidates) {
    const b = el.getBoundingClientRect();
    if (b.width < 2 || b.height < 2) continue;
    if (b.width > 50 || b.height > 50) continue;
    if (b.left - r.left > 80) continue;
    if (b.left < bestX) {
      best = el;
      bestX = b.left;
    }
  }
  return best;
}
"""

JS_HAS_TEXT = r"""
(text) => {
  const norm = t => (t || '').replace(/\s+/g, '');
  try {
    const body = document.body ? document.body.textContent : '';
    return norm(body).includes(norm(text));
  } catch (e) {
    return false;
  }
}
"""

# 找 PPT/文档里的「下一页」按钮；要求附近有页码 x/y 或「上一页」，避免误点别的控件
JS_FIND_PAGE_NEXT = r"""
() => {
  const norm = t => (t || '').replace(/\s+/g, '');
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    if (parseFloat(s.opacity || '1') <= 0.05) return false;
    return true;
  };
  const usable = el => {
    if (!visible(el)) return false;
    if (el.hasAttribute('disabled')) return false;
    if (el.getAttribute('aria-disabled') === 'true') return false;
    if (el.classList.contains('is-disabled')) return false;
    return true;
  };
  const label = el => norm(el.getAttribute('aria-label') || el.getAttribute('title') || el.textContent);
  const candidates = [...document.querySelectorAll('button, a, span, div, li, i')].filter(usable);
  for (const el of candidates) {
    const text = label(el);
    if (!/^(下一页|下页)/.test(text)) continue;
    let ctx = false;
    let node = el;
    for (let i = 0; i < 8 && node; i += 1, node = node.parentElement) {
      const boxText = node.textContent || '';
      if (/(\d+)\s*[/／]\s*(\d+)/.test(boxText) || /上一页|前一页/.test(boxText)) {
        ctx = true;
        break;
      }
    }
    if (ctx) return el;
  }
  return null;
}
"""

# 读取「下一页」附近的页码，如 0/14、第 3 页 / 共 14 页
JS_PAGE_INFO = r"""
(el) => {
  const compact = t => (t || '').replace(/\s+/g, '');
  const patterns = [
    /(\d+)\s*[/／]\s*(\d+)/,
    /第\s*(\d+)\s*页\s*[/／]?\s*共?\s*(\d+)\s*页/,
  ];
  let node = el;
  for (let i = 0; i < 8 && node; i += 1, node = node.parentElement) {
    const text = compact(node.textContent);
    for (const re of patterns) {
      const m = text.match(re);
      if (m) {
        return {
          current: parseInt(m[1], 10),
          total: parseInt(m[2], 10),
          text: text.slice(0, 80),
        };
      }
    }
  }
  return null;
}
"""


# 在扩展后台 Service Worker 里把 SpeedPilot 的全局倍速改成指定值
JS_SET_EXTENSION_SPEED = r"""
async (speed) => {
  const data = await chrome.storage.local.get(null);
  const settings = Object.assign({}, data.settings || {}, {
    enabled: true,
    globalSpeed: speed,
    lockSpeed: true,
    rememberPerSite: true,
  });
  const patch = { settings };
  for (const key of Object.keys(data)) {
    if (key.startsWith('site:')) patch[key] = speed;
  }
  await chrome.storage.local.set(patch);
  return settings.globalSpeed;
}
"""


class PageClosed(Exception):
    """浏览器页面被用户关掉了。"""


class CourseFinished(Exception):
    """所有课件都学完了。"""


class StopRequested(Exception):
    """用户点了「停止」。"""


class ModuleSwitchFailed(Exception):
    """配置了课程模块，但后退/查找/展开失败。"""


class FileStopFlag:
    """跨进程停止标记：GUI 里创建 stop.flag，子进程看到就退出。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def is_set(self) -> bool:
        return self.path.exists()


_stop_event = None


def request_stop() -> None:
    """GUI 调用：请求停止当前运行。"""
    if _stop_event is not None:
        _stop_event.set()


# --------------------------------------------------------------------------- #
# 日志
# --------------------------------------------------------------------------- #

log = logging.getLogger("zjy")


def setup_logging(verbose: bool, log_file: Optional[Path]) -> None:
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    handlers: list[logging.Handler] = []
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    if log_file:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
        except Exception as exc:  # 日志文件写不了不影响主流程
            print(f"无法写入日志文件 {log_file}: {exc}")

    if not handlers:
        handlers = [logging.NullHandler()]

    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s  %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #

def norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def pause(page: Page, seconds: float) -> None:
    """等待若干秒，同时让 Playwright 处理弹窗等事件。"""
    end = time.time() + max(0.0, seconds)
    while True:
        if _stop_event is not None and _stop_event.is_set():
            raise StopRequested()
        if page.is_closed():
            raise PageClosed()
        remain = end - time.time()
        if remain <= 0:
            return
        page.wait_for_timeout(int(min(remain, 0.5) * 1000))


def element_text(el: ElementHandle) -> str:
    try:
        value = el.evaluate("e => (e.innerText || e.textContent || '').trim()")
        if value:
            return value
    except Exception:
        pass
    try:
        return (el.text_content() or "").strip()
    except Exception:
        return ""


def is_last(text: str) -> bool:
    t = norm(text)
    if not t:
        return False
    t = re.sub(r"^下一个课件[:：]?", "", t).strip("：: ")
    return t in LAST_TEXTS


def video_key(video) -> tuple[str, str]:
    frame, _el, info = video
    try:
        frame_url = frame.url
    except Exception:
        frame_url = ""
    return (frame_url, info.get("src", ""))


# --------------------------------------------------------------------------- #
# 页面查找
# --------------------------------------------------------------------------- #

def find_next(page: Page, selectors: list[str]) -> Optional[tuple[Frame, ElementHandle, str]]:
    """在所有 frame 里找「下一个课件」控件，返回 (frame, handle, 文本)。"""
    for frame in page.frames:
        try:
            handle = frame.evaluate_handle(
                JS_FIND_NEXT, {"labelText": NEXT_LABEL, "selectors": selectors}
            )
            el = handle.as_element()
            if el is None:
                continue
            text = element_text(el)
            return frame, el, text
        except Exception:
            continue
    return None


def find_end_marker(page: Page) -> bool:
    for frame in page.frames:
        try:
            if frame.evaluate(JS_END_MARKER, NEXT_LABEL):
                return True
        except Exception:
            continue
    return False


def find_video(page: Page) -> Optional[tuple[Frame, ElementHandle, dict]]:
    """找到面积最大的可见 <video>。"""
    best = None
    for frame in page.frames:
        try:
            handles = frame.query_selector_all("video")
        except Exception:
            continue
        for handle in handles:
            try:
                info = handle.evaluate(JS_VIDEO_INFO)
            except Exception:
                continue
            if not info or not info.get("visible"):
                continue
            if best is None or info["area"] > best[2]["area"]:
                best = (frame, handle, info)
    return best


def signature(page: Page, selectors: list[str]) -> tuple[str, str]:
    """页面状态指纹：URL + 页脚「下一个课件」的名字。

    不用视频源做指纹：播放器在结束时可能会改写 currentSrc，容易被误判成
    「页面已经自动跳到下一节」。
    """
    nxt = find_next(page, selectors)
    next_text = norm(nxt[2]) if nxt else ""
    try:
        url = page.url
    except Exception:
        url = ""
    return (url, next_text)


def find_dialog_button(page: Page) -> Optional[ElementHandle]:
    for frame in page.frames:
        try:
            handle = frame.evaluate_handle(JS_DIALOG_BUTTON, DIALOG_TEXTS)
            el = handle.as_element()
            if el is not None:
                return el
        except Exception:
            continue
    return None


def has_next_label(page: Page) -> bool:
    """页面里（包括暂时隐藏的 DOM）是否含有「下一个课件」文字。"""
    for frame in page.frames:
        try:
            if frame.evaluate(JS_HAS_NEXT_LABEL, NEXT_LABEL):
                return True
        except Exception:
            continue
    return False


def _scroll_frame(page: Page, frame: Frame, selectors: list[str]):
    """在单个 frame 里从上到下滚一遍，边滚边找控件。"""
    try:
        metrics = frame.evaluate(JS_SCROLL_METRICS)
        max_scroll = int(metrics.get("max") or 0)
        height = int(metrics.get("height") or 800)
    except Exception:
        max_scroll, height = 0, 800

    if max_scroll > 20:
        step_px = max(260, int(height * 0.75))
        steps = min(14, max(4, (max_scroll + step_px - 1) // step_px + 1))
        for index in range(steps + 1):
            try:
                frame.evaluate(JS_SCROLL_FRACTION, index / steps)
            except Exception:
                break
            pause(page, 0.15 if index == 0 else 0.3)
            found = find_next(page, selectors)
            if found:
                return found
        pause(page, 0.8)
        found = find_next(page, selectors)
        if found:
            return found

    # 页面本身滚不动，或者滚到底还没出现：用鼠标滚轮再兜底几次
    try:
        page.mouse.move(26, 140)
        for _ in range(6):
            page.mouse.wheel(0, 650)
            pause(page, 0.3)
            found = find_next(page, selectors)
            if found:
                return found
    except Exception:
        pass
    return None


def scroll_find(page: Page, selectors: list[str]):
    """当「下一个课件」控件暂时不可见时，滚动页面把它找出来。

    只滚含「下一个课件」文字的 frame；找不到会滚回原来的位置。
    """
    if not has_next_label(page):
        return None
    for frame in page.frames:
        try:
            if not frame.evaluate(JS_HAS_NEXT_LABEL, NEXT_LABEL):
                continue
        except Exception:
            continue
        try:
            start = frame.evaluate("() => ({x: window.scrollX, y: window.scrollY})")
        except Exception:
            start = None

        log.info("滚动页面查找「下一个课件：」…")
        found = _scroll_frame(page, frame, selectors)
        if found:
            log.info("滚动后找到「下一个课件：%s」。", found[2] or "?")
            return found

        if start:
            try:
                frame.evaluate("(p) => window.scrollTo(p.x, p.y)", start)
            except Exception:
                pass
    return None


def find_page_next(page: Page):
    """找文档分页里的「下一页」控件，返回 (frame, handle, 页码信息)。"""
    for frame in page.frames:
        try:
            handle = frame.evaluate_handle(JS_FIND_PAGE_NEXT)
            el = handle.as_element()
            if el is None:
                continue
            info = el.evaluate(JS_PAGE_INFO) or {}
            return frame, el, info
        except Exception:
            continue
    return None


def flip_pages(page: Page, args: argparse.Namespace) -> None:
    """把当前文档/PPT 从第一页翻到最后一页，再让上层去点「下一个课件」。"""
    if not getattr(args, "page_flip", True):
        return

    flips = 0
    unchanged = 0
    last_seen = None

    while flips < args.max_page_flips:
        found = find_page_next(page)
        if not found:
            if flips:
                if last_seen and last_seen.get("current") is not None:
                    log.info("文档已到最后一页（%s/%s）。",
                             last_seen.get("current"), last_seen.get("total"))
                log.info("文档翻页结束（已翻 %d 次）。", flips)
            return

        _frame, el, info = found
        current = info.get("current")
        total = info.get("total")
        if current is not None and total is not None and current >= total:
            log.info("文档已翻到最后一页（%d/%d）。", current, total)
            return

        label = f"{current}/{total}" if current is not None and total is not None else "?"
        log.info("文档翻页：%s → 点击「下一页」…", label)

        try:
            el.scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass

        clicked = False
        try:
            el.click(timeout=5000)
            clicked = True
        except Exception:
            try:
                el.evaluate("e => e.click()")
                clicked = True
            except Exception as exc:
                log.debug("点击「下一页」失败：%s", exc)

        if not clicked:
            log.warning("「下一页」点击失败，停止翻页。")
            return

        flips += 1
        before_key = (current, total)
        # 翻页后按钮可能马上变成 disabled，先从原按钮附近再读一次页码
        try:
            post_info = el.evaluate(JS_PAGE_INFO) or {}
            if post_info.get("current") is not None:
                last_seen = post_info
        except Exception:
            pass

        changed = False
        deadline = time.time() + max(1.5, args.page_flip_wait)
        while time.time() < deadline:
            pause(page, 0.3)
            nxt = find_page_next(page)
            if nxt is None:
                changed = True
                break
            ninfo = nxt[2] or {}
            nkey = (ninfo.get("current"), ninfo.get("total"))
            if nkey != before_key:
                changed = True
                last_seen = ninfo
                break

        if not changed:
            unchanged += 1
            if unchanged >= 3:
                log.info("页码持续没有变化，文档翻页结束。")
                return
        else:
            unchanged = 0

    if last_seen:
        log.info("文档已翻到 %s/%s。", last_seen.get("current"), last_seen.get("total"))
    log.warning("翻页达到上限（%d 次），停止翻页。", args.max_page_flips)


def find_text(page: Page, text: Optional[str] = None, pattern: Optional[str] = None,
              contains: bool = True, min_width: int = 0,
              y_min: Optional[float] = None, y_max: Optional[float] = None,
              prefer_progress: bool = False, prefer_top: bool = False):
    """按文字/正则找元素，返回 (frame, handle)。"""
    for frame in page.frames:
        try:
            handle = frame.evaluate_handle(JS_FIND_TEXT, {
                "text": text or "",
                "pattern": pattern,
                "contains": contains,
                "minWidth": min_width,
                "yMin": y_min,
                "yMax": y_max,
                "preferProgress": prefer_progress,
                "preferTop": prefer_top,
            })
            el = handle.as_element()
            if el is not None:
                return frame, el
        except Exception:
            continue
    return None


def has_text(page: Page, text: str) -> bool:
    for frame in page.frames:
        try:
            if frame.evaluate(JS_HAS_TEXT, text):
                return True
        except Exception:
            continue
    return False


def bounding_box(el: ElementHandle) -> dict:
    try:
        return el.bounding_box() or {}
    except Exception:
        return {}


def click_element(page: Page, el: ElementHandle, label: str = "") -> bool:
    try:
        el.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass
    try:
        el.click(timeout=4000)
        if label:
            log.info("点击「%s」。", label)
        return True
    except Exception:
        try:
            el.evaluate("e => e.click()")
            if label:
                log.info("点击「%s」（JS）。", label)
            return True
        except Exception as exc:
            log.debug("点击失败 %s：%s", label, exc)
            return False


def row_of(el: ElementHandle) -> ElementHandle:
    try:
        row = el.evaluate_handle(JS_ROW_OF).as_element()
        return row or el
    except Exception:
        return el


def arrow_of(row: ElementHandle) -> Optional[ElementHandle]:
    try:
        arrow = row.evaluate_handle(JS_FIND_ARROW).as_element()
        return arrow
    except Exception:
        return None


def is_course_page(page: Page) -> bool:
    return has_text(page, "教学内容") or has_text(page, "课程导学")


def is_courseware_page(page: Page) -> bool:
    try:
        return bool(find_next(page, []) or find_video(page))
    except Exception:
        return False


def wait_for_courseware(page: Page, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if find_next(page, []):
            return True
        if find_video(page):
            return True
        pause(page, 0.5)
    return False


def back_to_course(page: Page, args: argparse.Namespace) -> bool:
    """从课件页用浏览器后退回到课程内容页。"""
    if is_course_page(page):
        return True

    for attempt in range(4):
        try:
            page.go_back(wait_until="domcontentloaded", timeout=12000)
            log.info("浏览器后退，返回课程页…（%d/4）", attempt + 1)
        except Exception as exc:
            log.debug("浏览器后退失败：%s", exc)
        pause(page, 1.2)
        apply_zoom_for_url(page, args)
        if is_course_page(page):
            return True
        if has_text(page, "我的课程") and not is_courseware_page(page):
            log.info("当前已在我的课程页面，尝试查找课程内容…")
    return is_course_page(page)


def next_module_top(page: Page, after_y: float) -> Optional[float]:
    found = find_text(page, pattern=r"^(模块|课程导学|课程测试)",
                      y_min=after_y + 2, prefer_top=True)
    if not found:
        return None
    box = bounding_box(found[1])
    return box.get("y")


def expand_row(page: Page, title: ElementHandle, child_pattern: str,
               y_min: float, y_max: Optional[float], label: str) -> bool:
    """点箭头/标题/整行，直到子项出现。"""
    child = find_text(page, pattern=child_pattern, y_min=y_min, y_max=y_max,
                      prefer_top=True)
    if child:
        return True

    row = row_of(title)
    targets: list[tuple[Optional[ElementHandle], str]] = [
        (arrow_of(row), "展开箭头"),
        (title, "标题"),
        (row, "整行"),
    ]
    seen: set[int] = set()
    for target, what in targets:
        if target is None:
            continue
        try:
            key = int(target.evaluate("e => { if (!e.__dshId) e.__dshId = Math.random(); return e.__dshId * 1e9; }"))
        except Exception:
            key = id(target)
        if key in seen:
            continue
        seen.add(key)
        log.debug("尝试点击%s：%s", what, label)
        click_element(page, target)
        pause(page, 0.7)
        child = find_text(page, pattern=child_pattern, y_min=y_min, y_max=y_max,
                          prefer_top=True)
        if child:
            return True
        if is_courseware_page(page):
            return True
    return False


def click_first_course(page: Page, y_min: float, y_max: Optional[float]) -> bool:
    """在章节范围内点「课件 / 学习任务」，再等课件页。"""
    for exact in ("课件", "学习任务", "知识测试"):
        found = find_text(page, text=exact, contains=False, y_min=y_min, y_max=y_max,
                          prefer_top=True)
        if not found:
            continue
        el = found[1]
        box = bounding_box(el)
        click_element(page, el, exact)
        pause(page, 1.0)
        if wait_for_courseware(page, 15):
            return True

        # 有些页面点「课件」后先出现课件列表，需要再点第一个课件
        list_item = find_text(
            page, pattern=r"(\.mp4|视频|PPT|ppt|文档|第[一二三四五六七八九十0-9]+[讲节]|^\d+[\.、]\d+)",
            y_min=box.get("y", y_min) + 4, prefer_top=True)
        if list_item:
            click_element(page, list_item[1], "第一个课件")
            pause(page, 1.0)
            if wait_for_courseware(page, 15):
                return True
    return False


def start_first_course(page: Page, module_top: float,
                       next_top: Optional[float]) -> bool:
    section = find_text(page, pattern=r"^\d+\.\d+", y_min=module_top + 2,
                        y_max=next_top, prefer_top=True)
    if section:
        sec_el = section[1]
        sec_box = bounding_box(sec_el)
        sec_top = sec_box.get("y", module_top + 4)

        # 先把章节展开（子项出现后，后面的章节会整体下移，需要重新取边界）
        expand_row(page, sec_el, r"^(学习任务|知识测试|课件)$",
                   sec_top + 2, next_top, "章节")
        if is_courseware_page(page):
            return True

        # 章节展开会把后面的内容整体推下去，重新找下一个模块的边界
        upper = next_module_top(page, sec_top) or (sec_top + 1200)
        next_sec = find_text(page, pattern=r"^\d+\.\d+", y_min=sec_top + 2,
                             y_max=upper, prefer_top=True)
        sec_bottom = upper
        if next_sec:
            nxt = bounding_box(next_sec[1]).get("y")
            if nxt is not None:
                sec_bottom = nxt
        if sec_bottom is None:
            sec_bottom = sec_top + 900

        if click_first_course(page, sec_top + 2, sec_bottom):
            return True
        if is_courseware_page(page):
            return True

    # 模块下没有数字子章节：直接找模块下的课件
    log.info("模块下没有找到数字子章节，尝试直接点击「课件」…")
    return click_first_course(page, module_top + 2, next_top)


def select_module_and_start(page: Page, name: str, args: argparse.Namespace) -> bool:
    log.info("查找课程模块：%s", name)
    found = find_text(page, text=name, contains=True, prefer_progress=True)
    if not found:
        found = find_text(page, text=name, contains=True, prefer_top=True)
    if not found:
        log.warning("页面上没有找到课程模块「%s」。", name)
        return False

    _frame, title = found
    box = bounding_box(title)
    log.info("找到「%s」，位置 y=%s。", name, box.get("y"))
    try:
        title.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass

    row = row_of(title)
    row_box = bounding_box(row)
    module_top = row_box.get("y", box.get("y", 0))
    row_bottom = module_top + row_box.get("height", 0)
    next_top = next_module_top(page, row_bottom)

    section = find_text(page, pattern=r"^\d+\.\d+", y_min=module_top + 2,
                        y_max=next_top, prefer_top=True)
    if not section:
        log.info("模块未展开，尝试展开「%s」…", name)
        expand_row(page, title, r"^\d+\.\d+", module_top + 2, next_top, "课程模块")
        if is_courseware_page(page):
            return True
        next_top = next_module_top(page, row_bottom)

    if start_first_course(page, module_top, next_top):
        log.info("已进入模块「%s」的第一门课程。", name)
        return True

    if wait_for_courseware(page, 5):
        return True
    log.warning("模块「%s」已展开，但没有找到可进入的第一门课程。", name)
    return False


def dump_module_debug(page: Page, args: argparse.Namespace) -> None:
    try:
        base = Path(args.profile).expanduser().parent
        base.mkdir(parents=True, exist_ok=True)
        png = base / "module-fail.png"
        html = base / "module-fail.html"
        page.screenshot(path=str(png), full_page=False)
        html.write_text(page.content(), encoding="utf-8")
        log.warning("已保存模块切换失败现场：%s / %s", png, html)
    except Exception:
        pass


def advance_to_next_module(page: Page, args: argparse.Namespace) -> bool:
    queue: list[str] = getattr(args, "module_queue", [])
    if not queue:
        return False
    if not back_to_course(page, args):
        log.warning("无法通过浏览器后退回到课程内容页，停止切换模块。")
        dump_module_debug(page, args)
        return False

    for name in list(queue):
        if select_module_and_start(page, name, args):
            queue.remove(name)
            log.info("已切换到课程模块「%s」，继续学习。", name)
            return True
        log.warning("切换课程模块失败：%s", name)

    dump_module_debug(page, args)
    return False


# --------------------------------------------------------------------------- #
# 等待
# --------------------------------------------------------------------------- #

def wait_next(page: Page, selectors: list[str], timeout: Optional[float] = None,
              scroll_search: bool = True):
    """等待学习页出现「下一个课件」控件；返回控件、'END' 或 None（超时）。"""
    deadline = None if timeout is None else time.time() + timeout
    last_note = 0.0
    last_scan = 0.0
    while True:
        if page.is_closed():
            raise PageClosed()
        found = find_next(page, selectors)
        if found:
            return found
        if find_end_marker(page):
            return "END"
        now = time.time()
        if deadline and now >= deadline:
            return None

        # 控件在 DOM 里但不可见（被折叠 / 在长页面底部）时，滚动页面找一遍
        if scroll_search and now - last_scan >= 6:
            last_scan = now
            found = scroll_find(page, selectors)
            if found:
                return found
            if find_end_marker(page):
                return "END"
            now = time.time()

        if now - last_note > 60:
            last_note = now
            try:
                log.info("仍在等待课件学习页……当前页面：%s", page.url)
            except Exception:
                pass
        pause(page, 0.8)


def wait_content(page: Page, video_grace: float):
    """等新课件加载，判断是视频还是文档。返回 ('video', video) 或 ('other', None)。"""
    start = time.time()
    while True:
        video = find_video(page)
        now = time.time()
        if video:
            info = video[2]
            if info["ready"] >= 1 and info["d"] > 0:
                return ("video", video)
            if now - start > max(video_grace, 15):
                # 有视频元素但元数据一直没准备好，按视频处理，避免误点下一节
                log.warning("视频加载较慢，仍然按视频课件处理…")
                return ("video", video)
        elif now - start >= video_grace:
            return ("other", None)

        pause(page, 0.4)


def wait_change(page: Page, before: tuple[str, str], selectors: list[str],
                timeout: float) -> bool:
    """等页面真正换到下一节（URL 或页脚里的下一节名字发生变化）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.is_closed():
            raise PageClosed()
        try:
            now = signature(page, selectors)
        except Exception:
            now = before
        if now[0] != before[0]:
            return True
        if now[1] and now[1] != before[1]:
            return True
        pause(page, 0.5)
    return False


def wait_new_media(page: Page, prev_key: Optional[tuple[str, str]], settle: float,
                   timeout: float = 20.0) -> None:
    """点击后确保旧的 <video> 已经被换掉，避免把上一个视频当成新课件。"""
    if prev_key:
        deadline = time.time() + timeout
        while time.time() < deadline:
            video = find_video(page)
            if video is None or video_key(video) != prev_key:
                break
            pause(page, 0.3)
        else:
            log.warning("新课件加载较慢，继续等待…")
    pause(page, settle)


# --------------------------------------------------------------------------- #
# 视频播放
# --------------------------------------------------------------------------- #

def ensure_playing(video: ElementHandle, rate: float) -> None:
    try:
        video.evaluate(
            """(v, r) => {
                try { v.playbackRate = r; } catch (e) {}
                if (v.paused && !v.ended) {
                    const p = v.play();
                    if (p && p.catch) p.catch(() => {});
                }
            }""",
            rate,
        )
    except Exception:
        pass


def watch_video(page: Page, video: tuple[Frame, ElementHandle, dict],
                before: tuple[str, str], next_text: str,
                args: argparse.Namespace, click_after: bool = True) -> str:
    """看视频直到结束。返回 ended / changed / closed。"""
    _frame, el, info = video
    duration = info["d"]

    if click_after:
        log.info(
            "检测到视频课件（时长 %s），播完后将点击「下一个课件：%s」…",
            fmt_time(duration) if duration else "未知", next_text or "?",
        )
    else:
        log.info(
            "最后一个视频课件（时长 %s），播放完毕后结束。",
            fmt_time(duration) if duration else "未知",
        )
    ensure_playing(el, args.rate)

    started = time.time()
    last_log = 0.0
    last_sig_check = 0.0
    paused_since: Optional[float] = None
    resume_attempts = 0
    last_dialog_try = 0.0

    while True:
        if page.is_closed():
            raise PageClosed()

        try:
            info = el.evaluate(JS_VIDEO_INFO)
        except Exception:
            log.info("视频元素已从页面移除，重新检测…")
            return "changed"

        if not info.get("visible"):
            return "changed"

        now = time.time()
        d = info["d"]
        t = info["t"]

        if info["ended"] or (d > 0 and t >= d - 0.5):
            log.info("视频播放完毕（%s）。", fmt_time(d or t))
            return "ended"

        # 页面自己跳走了（某些站点会自动下一节）
        if now - last_sig_check >= 1.0:
            last_sig_check = now
            try:
                if signature(page, args.next_selector) != before:
                    log.info("页面已自动切换到下一节，无需点击。")
                    return "changed"
            except Exception:
                pass

        # 进度日志
        if now - last_log >= args.progress_every:
            last_log = now
            if d > 0:
                log.info("视频进度：%s / %s（%d%%）",
                         fmt_time(t), fmt_time(d), int(t * 100 / d))
            else:
                log.info("视频加载中…（已等待 %s）", fmt_time(now - started))

        # 暂停自动恢复
        if info["paused"]:
            if paused_since is None:
                paused_since = now
            elif now - paused_since >= 5:
                resume_attempts += 1
                if resume_attempts <= 2 or resume_attempts % 10 == 0:
                    log.info("视频被暂停，尝试恢复播放…（第 %d 次）", resume_attempts)
                ensure_playing(el, args.rate)
                paused_since = now

                # 顺便尝试关掉「继续学习 / 我知道了」弹窗
                if now - last_dialog_try > 15:
                    last_dialog_try = now
                    dialog_btn = find_dialog_button(page)
                    if dialog_btn is not None:
                        try:
                            dialog_btn.click(timeout=2000)
                            log.info("检测到学习弹窗，已点击「继续学习 / 我知道了」。")
                        except Exception:
                            pass
        else:
            paused_since = None

        pause(page, args.poll)
        if now - started > args.max_watch_hours * 3600:
            log.warning("单个视频已等待超过 %.1f 小时，跳过。", args.max_watch_hours)
            return "ended"


# --------------------------------------------------------------------------- #
# 点击下一节
# --------------------------------------------------------------------------- #

def click_next(page: Page, selectors: list[str]) -> tuple[bool, str]:
    found = find_next(page, selectors)
    if not found:
        return False, ""
    _frame, el, text = found
    try:
        el.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass

    try:
        el.click(timeout=5000)
        return True, text
    except Exception:
        # 被遮罩挡住、元素在 iframe 里等情况，用 JS 点击兜底
        try:
            el.evaluate("e => e.click()")
            return True, text
        except Exception as exc:
            log.debug("点击控件失败：%s", exc)
            return False, text


def advance(page: Page, before: tuple[str, str], selectors: list[str],
            args: argparse.Namespace) -> str:
    """点击下一个课件，并确认页面已经切换。返回 changed / gone / stuck。"""
    for attempt in range(1, args.click_retries + 1):
        found = find_next(page, selectors)
        if not found:
            return "gone"
        text = found[2]
        log.info("点击「下一个课件：%s」…", text)
        ok, _text = click_next(page, selectors)
        if not ok:
            log.warning("控件点击失败，重试…")
            pause(page, 1.5)
            continue

        if wait_change(page, before, selectors, args.change_timeout):
            log.info("已切换到下一个课件。")
            return "changed"

        log.warning("点击后页面没有变化（第 %d/%d 次），稍后重试…",
                    attempt, args.click_retries)
        pause(page, 2.0)

    log.warning("连续点击没有反应：可能遇到作业、测验、弹窗或网络问题。")
    log.warning("请在弹出的浏览器里手动处理，脚本会等待页面变化后继续…")
    if wait_change(page, before, selectors, 600):
        log.info("页面已变化，继续。")
        return "changed"
    return "stuck"


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #

def wait_for_course_cards(page: Page, timeout: float = 15.0) -> int:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.is_closed():
            raise PageClosed()
        try:
            count = int(page.evaluate("() => document.querySelectorAll('.course_mask').length") or 0)
        except Exception:
            count = 0
        if count > 0:
            return count
        pause(page, 0.5)
    return 0


def selected_course_active(page: Page, args: argparse.Namespace) -> bool:
    target_id = str(getattr(args, "selected_course_id", "") or "").strip()
    try:
        state = page.evaluate("""() => {
          let info = null;
          try { info = JSON.parse(sessionStorage.getItem('courseInfo') || 'null'); } catch (e) {}
          return {
            href: location.href,
            courseInfoId: info ? String(info.courseInfoId || info.id || '') : '',
          };
        }""")
    except Exception:
        return False
    if not isinstance(state, dict):
        return False
    href = str(state.get("href") or "")
    course_info_id = str(state.get("courseInfoId") or "")
    if "coursePreview/spoccourse" not in href and not course_info_id:
        return False
    if target_id and course_info_id and course_info_id != target_id:
        return False
    return True


def enter_selected_course(page: Page, args: argparse.Namespace) -> bool:
    """在首页点击已选课程的「学习」，进入教学内容并尝试自动进入首个未完成模块。"""
    name = str(getattr(args, "selected_course", "") or "").strip()
    if not name:
        return False
    class_name = str(getattr(args, "selected_course_class", "") or "").strip()
    log.info("准备进入已选课程：%s%s", name, f"（{class_name}）" if class_name else "")
    try:
        count = wait_for_course_cards(page, 15.0)
        current = (page.url or "").split("?")[0].rstrip("/")
        if count == 0 and current != DEFAULT_URL.rstrip("/"):
            log.info("当前不在学习空间首页，打开首页查找已选课程…")
            try:
                page.goto(DEFAULT_URL, wait_until="domcontentloaded", timeout=60000)
            except PWTimeout:
                log.warning("打开学习空间首页超时，仍尝试查找课程卡片…")
            apply_zoom_for_url(page, args)
            count = wait_for_course_cards(page, 15.0)
        if count == 0:
            log.warning("学习空间首页未找到课程卡片，无法自动进入已选课程。")
            return False

        payload = {"name": name, "cls": class_name}
        result = None
        deadline = time.time() + 12.0
        while time.time() < deadline:
            if page.is_closed():
                raise PageClosed()
            try:
                result = page.evaluate(JS_SELECT_COURSE_CARD, payload)
            except Exception:
                result = None
            if isinstance(result, dict) and result.get("ok"):
                break
            pause(page, 0.5)
        if not (isinstance(result, dict) and result.get("ok")):
            names = ""
            if isinstance(result, dict) and result.get("names"):
                names = "、".join(str(item) for item in result["names"][:6] if item)
            log.warning("未在课程卡片中找到「%s」%s，将改为手动选择课程。",
                        name, f"（当前课程：{names}）" if names else "")
            return False
        log.info("已点击课程「%s」的「学习」按钮。", result.get("name") or name)

        entered = False
        deadline = time.time() + 15.0
        while time.time() < deadline:
            if page.is_closed():
                raise PageClosed()
            if selected_course_active(page, args):
                entered = True
                break
            pause(page, 0.4)
        if not entered:
            log.warning("点击课程后未检测到课程页面，将改为手动选择课程。")
            return False
        pause(page, 1.5)

        teaching_clicked = "spoccourseIndex" in (page.url or "")
        deadline = time.time() + 15.0
        while not teaching_clicked and time.time() < deadline:
            if page.is_closed():
                raise PageClosed()
            found = find_text(page, text="教学内容", contains=False, prefer_top=True)
            if found and click_element(page, found[1], "教学内容"):
                teaching_clicked = True
                break
            pause(page, 0.5)
        if not teaching_clicked:
            log.warning("未能进入「教学内容」页面，将改为手动选择课程。")
            return False

        deadline = time.time() + 15.0
        while time.time() < deadline:
            if page.is_closed():
                raise PageClosed()
            if "spoccourseIndex" in (page.url or ""):
                break
            pause(page, 0.4)
        apply_zoom_for_url(page, args)
        pause(page, 1.5)

        picked = auto_start_next_module(page, args)
        if picked:
            log.info("已进入已选课程的下一模块课件：%s", picked)
        else:
            log.info("已进入已选课程「%s」，等待手动选择模块/课件。", name)
        return True
    except PageClosed:
        raise
    except Exception as exc:
        log.warning("自动进入已选课程失败：%s", exc)
        return False


def prepare_session(page: Page, args: argparse.Namespace) -> None:
    """等待用户在浏览器里选择课程；进入课件页后返回。"""
    log.info("请在浏览器里选择要学习的课程；进入课件后脚本会自动接管。")
    last_url: Optional[str] = None
    last_zoom: Optional[float] = None
    teaching_url: Optional[str] = None
    login_noted_at = 0.0

    while True:
        if page.is_closed():
            raise PageClosed()

        current_url = page.url
        if current_url != last_url:
            last_url = current_url
            zoom = apply_zoom_for_url(page, args)
            if zoom != last_zoom:
                last_zoom = zoom
                log.info("网址缩放：%s → %.0f%%", current_url, zoom * 100)

        if is_courseware_page(page):
            zoom = apply_zoom_for_url(page, args)
            log.info("检测到课件页，页面缩放 %.0f%%。", zoom * 100)
            return

        now = time.time()
        if has_text(page, "登录|注册"):
            if now - login_noted_at > 30:
                login_noted_at = now
                log.warning("当前未登录，请先在「账号」里完成登录再启动。")
        else:
            found = find_text(page, text="教学内容", contains=False, prefer_top=True)
            if found and teaching_url != page.url:
                if click_element(page, found[1], "教学内容"):
                    teaching_url = page.url
                    log.info("已进入「教学内容」，请选择章节/课件…")

        apply_zoom_for_url(page, args)
        pause(page, 1.0)


COURSEWARE_ID_RE = re.compile(r"/courseware\?(?:[^#]*&)?id=([^&#]+)")
AUTO_MODULE_SKIP_PATTERN = r"测验|测试|考试|作业|讨论|问卷|投票"


def courseware_id_from_url(url: str) -> str:
    match = COURSEWARE_ID_RE.search(url or "")
    return match.group(1) if match else ""


def wait_course_modules(page: Page, timeout: float = 15.0) -> list[dict]:
    """等待课程首页的模块列表加载（模块行 + 进度）。"""
    deadline = time.time() + timeout
    last: list[dict] = []
    while time.time() < deadline:
        if page.is_closed():
            raise PageClosed()
        rows: list[dict] = []
        for frame in page.frames:
            try:
                found = frame.evaluate(JS_AUTO_MODULE_LIST) or []
            except Exception:
                found = []
            if found:
                rows = found
                break
        if rows:
            last = rows
            if any(row.get("value") is not None for row in rows):
                return rows
        pause(page, 0.4)
    return last


def expand_module_row(page: Page, module_id: str) -> bool:
    for frame in page.frames:
        try:
            if frame.evaluate(JS_AUTO_MODULE_EXPAND, module_id):
                return True
        except Exception:
            continue
    return False


def collect_module_leaves(page: Page, module_id: str) -> list[dict]:
    for frame in page.frames:
        try:
            result = frame.evaluate(JS_AUTO_MODULE_LEAVES, {
                "moduleId": module_id,
                "skipPattern": AUTO_MODULE_SKIP_PATTERN,
            })
        except Exception:
            continue
        if isinstance(result, dict) and result.get("ok"):
            return [leaf for leaf in result.get("leaves") or [] if leaf.get("id")]
    return []


def click_module_leaf(page: Page, leaf_id: str, mode: str = "inner") -> bool:
    before = page.url
    for frame in page.frames:
        try:
            if frame.evaluate(JS_AUTO_CLICK_LEAF, {"leafId": leaf_id, "mode": mode}):
                return True
        except Exception:
            # 点击触发了同步跳转时上下文会被销毁
            if page.is_closed() or page.url != before:
                return True
            continue
    return False


def wait_courseware_or_nav(page: Page, old_url: str, timeout: float = 8.0) -> str:
    """轮询等待：进入课件页返回 courseware；地址变了返回 nav；回到课程首页返回 index。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.is_closed():
            raise PageClosed()
        if is_courseware_page(page):
            return "courseware"
        if page.url != old_url:
            if is_course_page(page):
                return "index"
            return "nav"
        pause(page, 0.4)
    return ""


def leaf_is_candidate(leaf: dict, skip_pattern: str, last_id: str) -> bool:
    name = str(leaf.get("name") or "")
    if re.search(skip_pattern, name, re.I):
        return False
    leaf_id = str(leaf.get("id") or "")
    if last_id and leaf_id == last_id:
        return False
    percent = leaf.get("percent")
    if percent is None:
        return True
    try:
        return float(percent) < 100.0
    except (TypeError, ValueError):
        return True


def leaf_description(module_title: str, leaf: dict) -> str:
    parts = [module_title]
    section = str(leaf.get("section") or "").strip()
    group = str(leaf.get("group") or "").strip()
    name = str(leaf.get("name") or "").strip()
    if section:
        parts.append(section)
    if group:
        parts.append(group)
    if name:
        parts.append(name)
    return " / ".join(parts)


def auto_start_next_module(page: Page, args: argparse.Namespace) -> Optional[str]:
    """在课程首页自动选中第一个未完成模块，并进入其中第一个未完成普通课件。

    返回进入的课件描述；没有可自动进入的课返回 None（由调用方退回手动等待）。
    """
    if getattr(args, "no_auto_module", False):
        return None
    try:
        # 刚回到课程首页时 SPA 还没渲染出「教学内容」和模块列表，
        # 这里直接等模块列表出现，避免页面未加载完就跳过自动选择。
        rows = wait_course_modules(page, 15.0)
        if not rows:
            log.info("课程首页未找到模块列表，跳过自动选择。")
            return None
        pause(page, 1.2)  # 等进度数字渲染稳定
        try:
            refreshed = wait_course_modules(page, 4.0)
            if refreshed:
                rows = refreshed
        except Exception:
            pass
        last_id = (courseware_id_from_url(page.url)
                   or str(getattr(args, "_last_courseware_id", "") or ""))
        incomplete = [
            row for row in rows
            if row.get("value") is None or float(row.get("value") or 0) < 100.0
        ]
        if not incomplete:
            log.info("所有模块进度均为 100%%，没有需要自动进入的模块。")
            return None
        shown = "、".join(
            f"{row.get('title') or '?'}（{'已学 ' + str(row.get('value')) + '%' if row.get('value') is not None else '进度未知'}）"
            for row in incomplete[:4]
        )
        log.info("检测到未完成模块：%s", shown)

        for row in incomplete:
            module_id = str(row.get("id") or "")
            title = str(row.get("title") or module_id)
            if not module_id:
                continue
            log.info("自动展开模块「%s」…", title)
            if not expand_module_row(page, module_id):
                log.warning("模块「%s」展开失败，尝试下一个模块。", title)
                continue
            leaves = collect_module_leaves(page, module_id)
            if not leaves:
                log.warning("模块「%s」没有可进入的课件，尝试下一个模块。", title)
                continue
            candidates = [
                leaf for leaf in leaves
                if leaf_is_candidate(leaf, AUTO_MODULE_SKIP_PATTERN, last_id)
            ]
            if not candidates:
                log.info("模块「%s」只剩已完成课件或测验/考试，跳过。", title)
                continue
            for leaf in candidates:
                desc = leaf_description(title, leaf)
                percent = leaf.get("percent")
                log.info("自动进入课件：%s%s", desc,
                         f"（已学 {percent}%）" if percent is not None else "")
                for mode in ("inner", "self"):
                    before_url = page.url
                    clicked = click_module_leaf(page, leaf["id"], mode)
                    if not clicked and page.url == before_url and is_course_page(page):
                        continue
                    status = wait_courseware_or_nav(page, before_url, 8.0 if mode == "inner" else 14.0)
                    if status == "courseware":
                        try:
                            setattr(args, "_last_courseware_id", leaf["id"])
                        except Exception:
                            pass
                        return desc
                    if status == "nav":
                        if wait_for_courseware(page, 12.0):
                            try:
                                setattr(args, "_last_courseware_id", leaf["id"])
                            except Exception:
                                pass
                            return desc
                        break
                    if status == "index":
                        break
                log.warning("点击「%s」后未进入课件页，尝试下一个候选。", leaf.get("name") or leaf["id"])
                if not is_course_page(page):
                    break
        log.info("自动选择下一模块未成功，改为等待手动选择。")
        return None
    except PageClosed:
        raise
    except Exception as exc:
        log.warning("自动选择下一模块失败：%s", exc)
        return None


def go_course_index(page: Page, args: argparse.Namespace) -> None:
    index = getattr(args, "course_index_url", None) or COURSE_INDEX_URL
    previous_id = courseware_id_from_url(page.url)
    if previous_id:
        try:
            setattr(args, "_last_courseware_id", previous_id)
        except Exception:
            pass
    log.info("当前章节已学完，返回课程首页：%s", index)
    try:
        page.goto(index, wait_until="domcontentloaded", timeout=60000)
    except Exception as exc:
        log.warning("打开课程首页失败：%s", exc)
    apply_zoom_for_url(page, args)
    log.info("已返回课程首页，正在查找可进入的下一模块…")


def notify_message(args: argparse.Namespace, text: str,
                   title: str = "猫猫网课助手 - 课程提醒") -> None:
    """播放提示音并弹出系统消息框，不阻塞自动化主流程。"""
    if getattr(args, "headless", False) or getattr(args, "no_notify", False):
        return

    def worker() -> None:
        try:
            if os.name == "nt":
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                    winsound.Beep(880, 220)
                    winsound.Beep(1175, 320)
                except Exception:
                    try:
                        import ctypes
                        ctypes.windll.kernel32.Beep(880, 220)
                        ctypes.windll.kernel32.Beep(1175, 320)
                    except Exception:
                        pass
                try:
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(
                        None, text, title,
                        0x00000040 | 0x00001000 | 0x00010000 | 0x00040000,
                    )
                except Exception as exc:
                    log.debug("系统弹窗失败：%s", exc)
        except Exception as exc:
            log.debug("系统提示失败：%s", exc)

    threading.Thread(target=worker, daemon=True).start()


def end_of_course(page: Page, args: argparse.Namespace) -> bool:
    """暂无下一课件：回到课程首页，优先自动进入下一个未完成模块；返回 True 表示已进入新课件。"""
    if getattr(args, "finish_on_end", False):
        return False
    go_course_index(page, args)
    picked = auto_start_next_module(page, args)
    if picked:
        apply_zoom_for_url(page, args)
        log.info("已自动进入下一模块课件：%s", picked)
        return True
    prepare_session(page, args)
    log.info("检测到新的课件，继续学习。")
    return True


def complete_last(page: Page, args: argparse.Namespace) -> bool:
    """最后一节没有「下一个课件」可点：处理完后回课程首页等待下一节。"""
    log.info("已到当前章节的最后一个课件，先处理完当前内容。")
    kind, video = wait_content(page, args.video_grace)
    if kind == "video" and video is not None:
        before = signature(page, args.next_selector)
        watch_video(page, video, before, "无", args, click_after=False)
    else:
        if args.non_video_wait > 0:
            log.info("最后一个课件不是视频，等待 %.1f 秒后结束。", args.non_video_wait)
            pause(page, args.non_video_wait)
        flip_pages(page, args)

    if args.end_confirm_wait > 0:
        pause(page, args.end_confirm_wait)
        try:
            confirmed = signature(page, args.next_selector)
        except Exception:
            confirmed = ("", "")
        if confirmed[1] and not is_last(confirmed[1]):
            log.info("确认时页面已有下一节，取消返回课程首页。")
            return True
    return end_of_course(page, args)


def monitor(page: Page, args: argparse.Namespace) -> None:
    prepare_session(page, args)
    log.info("已进入课件学习页：%s", page.url)

    while True:
        target = wait_next(page, args.next_selector, scroll_search=args.scroll_search)
        apply_zoom_for_url(page, args)
        if target == "END":
            if complete_last(page, args):
                continue
            raise CourseFinished()

        _frame, _el, next_text = target

        # 先看内容再判断页脚：页脚里的下一节名字有时比内容晚一点才出现
        kind, video = wait_content(page, args.video_grace)
        before = signature(page, args.next_selector)
        displayed_next = before[1] or next_text

        if is_last(displayed_next):
            log.info("页脚显示「下一个课件：%s」，当前章节的课件已学完。", displayed_next)
            if kind == "video" and video is not None:
                watch_video(page, video, before, displayed_next, args, click_after=False)
            else:
                if args.non_video_wait > 0:
                    log.info("最后一个课件不是视频，等待 %.1f 秒后结束。", args.non_video_wait)
                    pause(page, args.non_video_wait)
                flip_pages(page, args)

            if args.end_confirm_wait > 0:
                pause(page, args.end_confirm_wait)
                try:
                    confirmed = signature(page, args.next_selector)
                except Exception:
                    confirmed = ("", "")
                if confirmed[1] and not is_last(confirmed[1]):
                    log.info("确认时页面已有下一节，取消返回课程首页。")
                    continue

            if end_of_course(page, args):
                continue
            raise CourseFinished()

        prev_video_key: Optional[tuple[str, str]] = None

        if kind == "video" and video is not None:
            prev_video_key = video_key(video)
            result = watch_video(page, video, before, displayed_next, args)
            if result != "ended":
                # 视频元素消失 / 页面自己跳转：等新课件稳定后再重新判断
                wait_new_media(page, prev_video_key, args.settle)
                continue

            if args.post_video_delay > 0:
                pause(page, args.post_video_delay)

            # 视频结束后站点可能自己跳了，避免多点一次
            try:
                if signature(page, args.next_selector) != before:
                    log.info("站点已自动进入下一节，跳过点击。")
                    wait_new_media(page, prev_video_key, args.settle)
                    continue
            except Exception:
                pass
        else:
            before = signature(page, args.next_selector)
            log.info("非视频课件，等待 %.1f 秒加载后点击下一个课件…", args.non_video_wait)
            pause(page, args.non_video_wait)
            try:
                if signature(page, args.next_selector) != before:
                    log.info("站点已自动进入下一节，跳过点击。")
                    pause(page, args.settle)
                    continue
            except Exception:
                pass
            # 文档/PPT：先把内置的「下一页」翻到最后一页，再去点下一个课件
            flip_pages(page, args)

        before_click = signature(page, args.next_selector)
        result = advance(page, before_click, args.next_selector, args)

        if result == "gone":
            log.info("页面上已经找不到「下一个课件」控件，结束。")
            raise CourseFinished()
        if result == "stuck":
            # 留给用户处理；循环会重新判断当前页面
            pause(page, 5)

        wait_new_media(page, prev_video_key, args.settle)


# --------------------------------------------------------------------------- #
# 启动浏览器
# --------------------------------------------------------------------------- #

def resource_root() -> Path:
    """打包后的资源目录（PyInstaller one-folder 的 _internal）；源码运行时是脚本目录。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def bundled_extension_dir() -> Optional[Path]:
    ext = resource_root() / "extensions" / "speedpilot-extension"
    return ext if (ext / "manifest.json").is_file() else None


def install_extension_zip(zip_path: Path, target: Path) -> Optional[Path]:
    """把 SpeedPilot 的 zip 解压到 target（target 下直接是 manifest.json）。"""
    if (target / "manifest.json").is_file():
        return target
    if not zip_path.is_file():
        log.warning("扩展压缩包不存在：%s", zip_path)
        return None

    temp_dir = Path(tempfile.mkdtemp(prefix="speedpilot-zip-"))
    try:
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(temp_dir)
        manifests = sorted(
            temp_dir.rglob("manifest.json"),
            key=lambda p: len(p.relative_to(temp_dir).parts),
        )
        if not manifests:
            log.error("扩展压缩包里没找到 manifest.json：%s", zip_path)
            return None
        source = manifests[0].parent
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
        log.info("已从压缩包安装扩展：%s", target)
        return target
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def resolve_extensions(args: argparse.Namespace) -> list[Path]:
    if getattr(args, "no_extension", False):
        return []

    explicit = getattr(args, "extension_dir", None) or []
    if isinstance(explicit, (str, Path)):
        explicit = [explicit]
    found: list[Path] = []
    for item in explicit:
        path = Path(item).expanduser().resolve()
        if (path / "manifest.json").is_file():
            found.append(path)
        else:
            log.warning("扩展目录无效（缺少 manifest.json）：%s", path)
    if found:
        return found

    zip_arg = getattr(args, "extension_zip", None)
    if zip_arg:
        target = Path(args.profile).expanduser().resolve().parent / "extensions" / "speedpilot-extension"
        installed = install_extension_zip(Path(zip_arg).expanduser(), target)
        if installed:
            return [installed]

    bundled = bundled_extension_dir()
    return [bundled] if bundled else []


def load_modules(args: argparse.Namespace) -> list[str]:
    """读取课程模块列表：--module-file 一行一个，或重复 --module。"""
    names: list[str] = []
    module_file = getattr(args, "module_file", None)
    if module_file:
        path = Path(module_file).expanduser()
        try:
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip().lstrip("\ufeff")
                if line and not line.startswith("#"):
                    names.append(line)
        except OSError as exc:
            log.warning("读取课程模块文件失败：%s", exc)
    for item in getattr(args, "module", None) or []:
        item = item.strip()
        if item:
            names.append(item)
    return names


def apply_zoom(page: Page, zoom: float) -> None:
    try:
        value = "" if not zoom or abs(float(zoom) - 1.0) < 0.01 else str(float(zoom))
        page.evaluate("z => { try { document.documentElement.style.zoom = z; } catch (e) {} }",
                      value)
    except Exception:
        pass


INDEX_ZOOM_URL = "https://zjy2.icve.com.cn/study/v2/index"


def migrate_zoom_rules(rules: list[dict]) -> list[dict]:
    """旧配置没有 study/v2/index 规则时补一条 100%，放在会命中它的规则前面。"""
    items = [dict(rule) for rule in (rules or [])]
    if not items:
        return items
    first_match = None
    effective = None
    for index, rule in enumerate(items):
        match = str(rule.get("match", "")).strip().lower()
        if not match:
            continue
        if "study/v2/index" in match:
            return items  # 已经单独配置过该页面，保留用户设置
        if first_match is None and match in INDEX_ZOOM_URL:
            first_match = index
            try:
                effective = float(rule.get("zoom", 1.0))
            except (TypeError, ValueError):
                effective = None
    if effective is not None and abs(effective - 1.0) < 0.01:
        return items
    items.insert(first_match if first_match is not None else 0,
                 {"match": "study/v2/index", "zoom": 1.0})
    return items


def load_zoom_rules(path: Optional[str]) -> list[dict]:
    """读取网址缩放规则；文件不存在时使用默认规则。规则按顺序匹配。"""
    if not path:
        return [dict(rule) for rule in DEFAULT_ZOOM_RULES]
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        return [dict(rule) for rule in DEFAULT_ZOOM_RULES]
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        log.warning("读取网址缩放规则失败：%s", exc)
        return [dict(rule) for rule in DEFAULT_ZOOM_RULES]
    if not isinstance(raw, list):
        return [dict(rule) for rule in DEFAULT_ZOOM_RULES]
    rules: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        match = str(item.get("match", "")).strip()
        try:
            zoom = float(item.get("zoom", 1.0))
        except (TypeError, ValueError):
            continue
        if not match:
            continue
        zoom = min(2.0, max(0.1, zoom))
        rules.append({"match": match, "zoom": zoom})
    return migrate_zoom_rules(rules)


def zoom_for_url(page: Page, args: argparse.Namespace) -> float:
    base = float(getattr(args, "zoom", 1.0) or 1.0)
    try:
        url = page.url.lower()
    except Exception:
        url = ""
    for rule in getattr(args, "zoom_rules", None) or []:
        match = str(rule.get("match", "")).strip().lower()
        if match and match in url:
            try:
                return float(rule.get("zoom", base))
            except (TypeError, ValueError):
                continue
    return base


def apply_zoom_for_url(page: Page, args: argparse.Namespace) -> float:
    zoom = zoom_for_url(page, args)
    apply_zoom(page, zoom)
    return zoom


def configure_extension(context, speed: float, wait_seconds: float = 8.0) -> bool:
    """通过扩展 Service Worker 写入全局倍速（SpeedPilot 的 storage）。"""
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        for worker in list(context.service_workers):
            if not worker.url.startswith("chrome-extension://"):
                continue
            if not worker.url.endswith("/src/background.js"):
                continue
            try:
                value = worker.evaluate(JS_SET_EXTENSION_SPEED, speed)
                log.info("SpeedPilot 已加载，全局倍速已设为 %.2f×。", float(value))
                return True
            except Exception as exc:
                log.debug("写入扩展倍速失败：%s", exc)
        time.sleep(0.4)
    log.warning("未检测到 SpeedPilot 扩展后台进程；将由脚本直接设置视频倍速为 %.2f×。", speed)
    return False


def apply_session_cookies(context, cookies_file: Optional[str]) -> int:
    """把登录助手导出的 Cookie 注入自动化浏览器（包含会话 Cookie）。"""
    if not cookies_file:
        return 0
    path = Path(cookies_file).expanduser()
    if not path.is_file():
        return 0
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        log.warning("读取登录 Cookie 文件失败：%s", exc)
        return 0
    if not isinstance(raw, list) or not raw:
        return 0
    cookies: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        domain = str(item.get("domain") or "").strip()
        if not name or not domain:
            continue
        cookie = {
            "name": name,
            "value": str(item.get("value") or ""),
            "domain": domain,
            "path": str(item.get("path") or "/") or "/",
            "httpOnly": bool(item.get("httpOnly")),
            "secure": bool(item.get("secure")),
        }
        try:
            expires = float(item.get("expires"))
            if expires > 0:
                cookie["expires"] = expires
        except (TypeError, ValueError):
            pass
        cookies.append(cookie)
    if not cookies:
        return 0
    try:
        context.add_cookies(cookies)
        log.info("已注入本机保存的登录 Cookie（%d 个）。", len(cookies))
        return len(cookies)
    except Exception as exc:
        log.warning("注入登录 Cookie 失败：%s", exc)
        return 0


def launch_context(playwright, args: argparse.Namespace,
                   extension_dirs: Optional[list[Path]] = None):
    profile = Path(args.profile).expanduser().resolve()
    profile.mkdir(parents=True, exist_ok=True)

    launch_args = [
        "--autoplay-policy=no-user-gesture-required",
        "--disable-blink-features=AutomationControlled",
        "--start-maximized",
        "--mute-audio",
    ]
    dirs = [Path(item).resolve() for item in (extension_dirs or [])
            if (Path(item) / "manifest.json").is_file()]
    if dirs:
        joined = ",".join(str(item) for item in dirs)
        launch_args.extend([
            f"--disable-extensions-except={joined}",
            f"--load-extension={joined}",
        ])

    kwargs = dict(
        user_data_dir=str(profile),
        headless=args.headless,
        no_viewport=True,
        args=launch_args,
        ignore_default_args=["--enable-automation"],
    )
    if args.browser != "chromium":
        kwargs["channel"] = args.browser

    try:
        context = playwright.chromium.launch_persistent_context(**kwargs)
    except Exception as exc:
        log.error("启动浏览器失败：%s", exc)
        log.error("提示：默认使用本机 Edge。若没装 Edge，可加 --browser chrome；")
        log.error("      若要用 Playwright 自带 Chromium，请先执行：python -m playwright install chromium")
        raise SystemExit(2)

    context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
    )
    apply_session_cookies(context, getattr(args, "session_cookies_file", None))
    return context


def _run(args: argparse.Namespace) -> int:
    platform = getattr(args, "platform", "zjy")
    if platform == "umooc":
        return _umooc_run(args)
    if platform == "unipus":
        import unipus_auto
        return unipus_auto.run(args)
    extension_dirs = resolve_extensions(args)
    if extension_dirs:
        log.info("加载扩展（%d 个）：%s", len(extension_dirs),
                 " / ".join(str(item) for item in extension_dirs))
    else:
        log.info("未加载扩展，将直接设置视频倍速。")
    args.zoom_rules = load_zoom_rules(getattr(args, "zoom_rules_file", None))
    if args.zoom_rules:
        log.info("网址缩放规则：%d 条", len(args.zoom_rules))

    with sync_playwright() as playwright:
        context = launch_context(playwright, args, extension_dirs)
        try:
            return _session(context, args, extension_dirs)
        finally:
            # 显式关闭浏览器；只依赖 sync_playwright 退出时清理偶尔会卡住
            try:
                context.close()
            except Exception:
                pass


def _session(context, args: argparse.Namespace, extension_dirs: list[Path]) -> int:
    pages = context.pages
    page = pages[0] if pages else context.new_page()

    def on_dialog(dialog):
        try:
            message = re.sub(r"\s+", " ", dialog.message or "")[:120]
            log.warning("页面弹窗：%s（已自动确认）", message)
            dialog.accept()
        except Exception:
            pass

    page.on("dialog", on_dialog)
    context.on("page", lambda p: log.info("打开了新标签页：%s", p.url))

    try:
        page.bring_to_front()
    except Exception:
        pass

    if args.url:
        try:
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        except PWTimeout:
            log.warning("打开页面超时，但会继续等待……")
        except Exception as exc:
            log.error("打开页面失败：%s", exc)

    if extension_dirs:
        page.wait_for_timeout(800)
        configure_extension(context, args.rate)

    if getattr(args, "selected_course", ""):
        if not enter_selected_course(page, args):
            log.warning("未能自动进入已选课程「%s」，请在浏览器中手动选择课程。", args.selected_course)

    if not args.headless:
        log.info("请在浏览器里登录并选择课程；登录状态已保存在本机。")
        log.info("登录状态会保存在：%s", Path(args.profile).resolve())

    try:
        monitor(page, args)
    except CourseFinished:
        pass
    except ModuleSwitchFailed:
        log.error("课程模块切换失败，已停止。请查看 module-fail.png / module-fail.html。")
        return 1
    except StopRequested:
        log.info("已停止。")
        return 130
    except PageClosed:
        log.info("浏览器页面已关闭，脚本退出（任务未完成）。")
        return 3
    except KeyboardInterrupt:
        log.info("已手动停止。")
        return 130
    except Exception as exc:
        message = str(exc).lower()
        if "closed" in message or "target page" in message:
            log.info("浏览器已关闭，脚本退出（任务未完成）。")
            return 3
        log.exception("运行出错，脚本退出。")
        return 1

    log.info("=" * 56)
    log.info("全部课件已处理完毕。")
    if args.keep_open:
        log.info("浏览器保持打开；点「停止」可结束。")
        while _stop_event is None or not _stop_event.is_set():
            time.sleep(0.3)
        log.info("已退出。")
    return 0


def run(args: argparse.Namespace, stop_event=None) -> int:
    global _stop_event
    _stop_event = stop_event
    try:
        return _run(args)
    finally:
        _stop_event = None


# --------------------------------------------------------------------------- #
# 优学院（UMOOC）专用流程
# --------------------------------------------------------------------------- #

def load_umooc_credentials(path: str | Path) -> Optional[dict]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    username = str(raw.get("username", "")).strip()
    password = ""
    if raw.get("password_b64"):
        try:
            password = base64.b64decode(str(raw["password_b64"])).decode("utf-8")
        except Exception:
            password = ""
    if not password:
        password = str(raw.get("password", ""))
    if not username or not password:
        return None
    return {"username": username, "password": password}


def _umooc_stage(log_sink, message: str, level: str = "info") -> None:
    """输出优学院同步阶段日志，并同步给页面运行日志。"""
    text = str(message)
    if level == "error":
        log.error("%s", text)
    elif level == "warning":
        log.warning("%s", text)
    elif level == "debug":
        log.debug("%s", text)
    else:
        log.info("%s", text)
    if log_sink is not None:
        try:
            log_sink(text)
        except Exception:
            pass


def _umooc_js_click_text(page: Page, texts: list[str], exact: bool = False,
                         mark_prompt: bool = False,
                         skip_marked_prompt: bool = False) -> str:
    script = r"""
    ({texts, exact, markPrompt, skipMarked}) => {
      const norm = s => (s || '').replace(/\s+/g, '').trim();
      const visible = el => {
        if (!el || !el.getBoundingClientRect) return false;
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        return r.width > 2 && r.height > 2 && s.display !== 'none' &&
               s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
      };
      const all = [];
      if (skipMarked) {
        for (const marked of document.querySelectorAll('[data-maomao-prompt="1"]')) {
          if (!visible(marked)) marked.removeAttribute('data-maomao-prompt');
        }
      }
      for (const el of document.querySelectorAll('button,a,[role="button"],div,span')) {
        if (!visible(el)) continue;
        if (skipMarked && (el.getAttribute('data-maomao-prompt') === '1' ||
            (el.closest && el.closest('[data-maomao-prompt="1"]')))) continue;
        const t = norm(el.innerText || el.textContent);
        if (!t || t.length > 80) continue;
        if (texts.some(x => exact ? t === x : t.includes(x))) {
          const r = el.getBoundingClientRect();
          all.push({el, t, area: r.width * r.height});
        }
      }
      all.sort((a, b) => a.area - b.area);
      for (const item of all) {
        try {
          item.el.scrollIntoView({block: 'center'});
          if (markPrompt) {
            const root = item.el.closest('button,a,[role="button"]') || item.el;
            root.setAttribute('data-maomao-prompt', '1');
          }
          item.el.click();
          return item.t;
        } catch (e) {}
      }
      return '';
    }
    """
    for frame in page.frames:
        try:
            result = frame.evaluate(script, {
                "texts": texts,
                "exact": exact,
                "markPrompt": mark_prompt,
                "skipMarked": skip_marked_prompt,
            })
            if result:
                return str(result)
        except Exception:
            continue
    return ""


def _umooc_find_label(page: Page, texts: list[str]) -> tuple[str, str]:
    """返回页面上包含指定文字的最小控件文本和父元素文本。"""
    script = r"""
    (texts) => {
      const norm = s => (s || '').replace(/\s+/g, '').trim();
      const visible = el => {
        if (!el || !el.getBoundingClientRect) return false;
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        return r.width > 2 && r.height > 2 && s.display !== 'none' &&
               s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
      };
      const all = [];
      for (const el of document.querySelectorAll('button,a,[role="button"],div,span')) {
        if (!visible(el)) continue;
        const t = norm(el.innerText || el.textContent);
        if (!t || t.length > 120) continue;
        if (texts.some(x => t.includes(x))) {
          const r = el.getBoundingClientRect();
          all.push({t, parent: norm(el.parentElement ? el.parentElement.innerText : ''),
                    area: r.width * r.height});
        }
      }
      all.sort((a, b) => a.area - b.area);
      return all.length ? {text: all[0].t, parent: all[0].parent.slice(0, 160)} : null;
    }
    """
    for frame in page.frames:
        try:
            info = frame.evaluate(script, texts)
            if isinstance(info, dict):
                return str(info.get("text", "")), str(info.get("parent", ""))
        except Exception:
            continue
    return "", ""


def _umooc_prompt(page: Page) -> None:
    """识别到「知道了 / 我知道了 / 跳过所有提示」就自动点击，不限次数。"""
    skip_texts = ["跳过所有提示", "跳过所有教程", "跳过全部教程", "跳过所以教程", "跳过教程"]
    know_texts = ["我知道了", "知道了", "已知"]
    for _ in range(8):
        clicked = _umooc_js_click_text(
            page, skip_texts, exact=True,
            mark_prompt=True, skip_marked_prompt=True)
        if not clicked:
            clicked = _umooc_js_click_text(
                page, know_texts, exact=True,
                mark_prompt=True, skip_marked_prompt=True)
        if not clicked:
            break
        log.info("已点击提示「%s」。", clicked)
        pause(page, 0.4)


def _umooc_page_inputs(page: Page):
    for frame in page.frames:
        try:
            inputs = frame.locator("input")
            for index in range(inputs.count()):
                item = inputs.nth(index)
                try:
                    if not item.is_visible():
                        continue
                    kind = (item.get_attribute("type") or "text").lower()
                    placeholder = item.get_attribute("placeholder") or ""
                    yield item, kind, placeholder
                except Exception:
                    continue
        except Exception:
            continue


def _umooc_login(page: Page, args: argparse.Namespace, error_out: Optional[dict] = None,
                 log_sink=None) -> bool:
    creds = load_umooc_credentials(args.credentials_file) if args.credentials_file else None
    if not creds:
        log.error("未找到优学院账号密码，请先在程序「账号」里保存。")
        if error_out is not None:
            error_out["error"] = "未找到优学院账号密码，请先保存账号密码"
        return False

    login_url = getattr(args, "url", "") or UMOOC_LOGIN_URL
    login_started = time.time()
    _umooc_stage(log_sink, "打开优学院登录页…")
    try:
        page.goto(login_url, wait_until="domcontentloaded", timeout=60000)
    except Exception as exc:
        log.error("打开优学院登录页失败：%s", exc)
        _umooc_stage(log_sink, "打开登录页失败，请检查网络", "error")
        if error_out is not None:
            error_out["error"] = "无法打开优学院登录页，请检查网络"
        return False
    _umooc_stage(log_sink, f"登录页加载完成（{time.time() - login_started:.1f}s）")
    _umooc_prompt(page)

    # 等登录表单出现：就绪就立即继续，不再固定空等
    form_started = time.time()
    username_input = None
    password_input = None
    while True:
        for item, kind, placeholder in _umooc_page_inputs(page):
            if kind == "password" and password_input is None:
                password_input = item
            elif kind != "password" and username_input is None and (
                    any(word in placeholder for word in ("用户名", "手机", "邮箱", "账号", "帐号"))
                    or "password" not in placeholder.lower()):
                username_input = item
        if username_input is not None and password_input is not None:
            break
        if time.time() - form_started > 8.0:
            break
        pause(page, 0.25)

    if username_input is None or password_input is None:
        _umooc_prompt(page)
        log.info("登录页没有找到账号密码输入框，可能已经登录，继续。")
        _umooc_stage(log_sink, "未找到账号密码输入框，可能已处于登录状态")
        if error_out is not None:
            error_out.pop("error", None)
        return True
    _umooc_stage(log_sink, f"登录表单已就绪（{time.time() - login_started:.1f}s），正在填写…")

    try:
        username_input.fill(creds["username"])
        password_input.fill(creds["password"])
        log.info("已填入优学院账号密码，准备点击登录。")
        _umooc_stage(log_sink, "已填入账号密码")
    except Exception as exc:
        log.error("填写优学院账号失败：%s", exc)
        _umooc_stage(log_sink, "填写账号密码失败", "error")
        if error_out is not None:
            error_out["error"] = "填写优学院账号失败"
        return False

    clicked = ""
    for frame in page.frames:
        try:
            buttons = frame.locator("button.btn-submit:visible")
            for index in range(buttons.count()):
                button = buttons.nth(index)
                text = (button.inner_text() or "").strip()
                if "登录" in text:
                    button.click(timeout=4000)
                    clicked = text
                    break
        except Exception:
            continue
        if clicked:
            break
    if not clicked:
        clicked = _umooc_js_click_text(page, ["登录"], exact=True)
    if not clicked:
        clicked = _umooc_js_click_text(page, ["登录"], exact=False)
    if clicked:
        log.info("已点击「%s」。", clicked)
        _umooc_stage(log_sink, f"已点击「{clicked}」，等待登录结果…")
    else:
        _umooc_stage(log_sink, "未找到登录按钮，继续等待页面跳转…")

    deadline = time.time() + 60
    clicked_at = time.time()
    last_note = 0.0
    last_error = ""
    while time.time() < deadline:
        _umooc_prompt(page)
        try:
            current_url = page.url
        except Exception:
            current_url = ""
        body = ""
        try:
            body = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            pass
        error_match = re.search(
            r"(账号或密码错误|用户名或密码错误|密码错误|账号不存在|用户不存在|请输入验证码|验证失败)",
            body)
        if error_match:
            last_error = error_match.group(1)
            break
        try:
            password_visible = any(
                kind == "password" for _item, kind, _ph in _umooc_page_inputs(page))
        except Exception:
            password_visible = True
        if not password_visible or ("login" not in current_url.lower() and current_url):
            log.info("优学院登录成功：%s", current_url)
            _umooc_stage(log_sink, f"登录成功（{time.time() - login_started:.1f}s）")
            pause(page, 0.4)
            _umooc_prompt(page)
            return True
        waited = time.time() - clicked_at
        if waited - last_note >= 5.0:
            last_note = waited
            _umooc_stage(log_sink, f"等待登录结果（已等待 {waited:.0f}s）…")
        pause(page, 0.4)

    if last_error:
        log.error("优学院登录失败：%s（请检查账号密码）", last_error)
        _umooc_stage(log_sink, f"登录失败：{last_error}，请检查账号密码", "error")
        if error_out is not None:
            error_out["error"] = f"登录失败：{last_error}，请检查账号密码"
        notify_message(args, f"优学院登录失败：{last_error}\n\n请到程序「账号」里检查账号密码后重新启动。",
                       "猫猫网课助手 - 优学院登录")
    else:
        log.error("优学院登录超时，请检查账号密码或网络。")
        _umooc_stage(log_sink, f"登录超时（已等待 {time.time() - login_started:.0f}s），请检查账号密码或网络", "error")
        if error_out is not None:
            error_out["error"] = "登录超时，请检查账号密码或网络"
    return False


UMOOC_FETCH_COURSES_JS = r"""
async () => {
  const base = (typeof API_SERVER_HOST !== 'undefined' && API_SERVER_HOST) ? API_SERVER_HOST : 'https://courseapi.ulearning.cn';
  const rows = [];
  const seen = new Set();
  let total = 0;
  let auth = '';
  try {
    if (typeof getCookie === 'function') auth = getCookie('AUTHORIZATION') || '';
  } catch (e) {}
  if (!auth && window.Authorization) auth = String(window.Authorization);
  const baseHeaders = {'Accept': 'application/json, text/javascript, */*; q=0.01'};
  if (auth) baseHeaders['Authorization'] = auth;
  for (let pn = 1; pn <= 30; pn++) {
    const url = base + '/courses/students?keyword=&publishStatus=1&type=1&pn=' + pn + '&ps=50&lang=zh';
    let res;
    try {
      res = await fetch(url, {credentials: 'include', headers: baseHeaders});
    } catch (e) {
      return {ok: false, error: 'network', rows: rows, total: total};
    }
    if (!res.ok) return {ok: false, error: 'http ' + res.status, rows: rows, total: total};
    let data;
    try {
      data = await res.json();
    } catch (e) {
      return {ok: false, error: 'json', rows: rows, total: total};
    }
    let list = [];
    if (Array.isArray(data)) list = data;
    else if (data && typeof data === 'object') {
      list = data.courseList || data.rows || (data.data && (data.data.courseList || data.data.rows || data.data)) || [];
    }
    if (!Array.isArray(list)) list = [];
    if (data && typeof data === 'object' && typeof data.total !== 'undefined') {
      total = Number(data.total) || total;
    }
    let added = 0;
    for (const row of list) {
      const id = String((row && (row.id || row.courseId || row.ocId)) || '');
      const key = id || JSON.stringify(row).slice(0, 120);
      if (seen.has(key)) continue;
      seen.add(key);
      rows.push(row);
      added++;
    }
    if (!list.length || added === 0) break;
    if (total && rows.length >= total) break;
    if (!total && list.length < 50) break;
  }
  return {ok: true, rows: rows, total: total};
}
"""

UMOOC_COURSE_DOM_JS = r"""
() => {
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const pickText = (card, prefixes, classes) => {
    const nodes = Array.from(card.querySelectorAll(classes));
    for (const el of nodes) {
      const t = norm(el.innerText || el.textContent);
      for (const pre of prefixes) {
        if (t.indexOf(pre) === 0) return norm(t.slice(pre.length));
      }
    }
    return '';
  };
  const percent = (card) => {
    const nodes = Array.from(card.querySelectorAll('.learning-progress span, .course-info span'));
    for (const el of nodes) {
      const m = norm(el.innerText || el.textContent).match(/(\d+(?:\.\d+)?)\s*%/);
      if (m) return Number(m[1]);
    }
    return null;
  };
  return Array.from(document.querySelectorAll('.course-item')).filter(visible).map((card) => {
    const idAttr = card.id || '';
    const id = idAttr.indexOf('courseCard') === 0 ? idAttr.slice('courseCard'.length) : '';
    const titleEl = card.querySelector('.title, .course-name, h3');
    const img = card.querySelector('.course-cover img.cover, .cover-wrapper img.cover, img.cover, img');
    let teacher = pickText(card, ['教师：', '教师:', '讲师：', '讲师:'], '.student-num, .learning-progress, .course-info div');
    let className = pickText(card, ['班级：', '班级:'], '.learning-progress, .student-num, .course-info div');
    let fallbackClass = '';
    const progEl = card.querySelector('.learning-progress');
    if (!className && progEl) {
      const t = norm(progEl.innerText || progEl.textContent);
      if (t && t.indexOf('%') === -1 && t.indexOf('班级') === -1) fallbackClass = t;
    }
    const org = pickText(card, ['学校：', '学校:', '机构：', '机构:'], '.student-num, .course-info div');
    return {
      id: id,
      name: titleEl ? norm(titleEl.innerText || titleEl.textContent) : '',
      cover: img ? (img.currentSrc || img.src || '') : '',
      teacher: teacher,
      class_name: className || fallbackClass,
      org_name: org,
      progress: percent(card),
      text: norm(card.innerText || '').slice(0, 300),
    };
  });
}
"""

UMOOC_USER_BASIC_JS = r"""
() => {
  const out = {};
  try {
    if (typeof getCookie === 'function') {
      const raw = getCookie('USER_INFO');
      if (raw) out.info = JSON.parse(raw);
    }
  } catch (e) {}
  const nameEl = document.querySelector('.user-menu-component .user-info .name, .user-control .user-info .name, .user-info .name');
  const img = document.querySelector('.user-menu-component .user-info img.avator, .user-control .user-info img.avator, .user-info img.avator, .user-info img.avatar');
  out.menuName = nameEl ? (nameEl.textContent || '').trim() : '';
  out.menuAvatar = img ? (img.currentSrc || img.src || '') : '';
  return out;
}
"""

UMOOC_PERSONAL_CENTER_JS = r"""
() => {
  const img = document.querySelector('.user-page img.avatar, .avatar-container img.avatar, img.avatar');
  const input = document.querySelector('input[name="name"]');
  return {
    url: location.href,
    img: img ? (img.currentSrc || img.src || '') : '',
    name: input ? String(input.value || '').trim() : '',
    hasPassword: !!document.querySelector('input[type="password"]'),
    text: (document.body ? document.body.innerText : '').slice(0, 300),
  };
}
"""


def _umooc_first(*values) -> str:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _strip_url_query(url: str) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    except Exception:
        return text.split("?")[0].split("#")[0]


def _absolute_umooc_url(url: str) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("http://"):
        return "https://" + text[7:]
    if text.startswith("https://"):
        return text
    if text.startswith("/"):
        return "https://courseweb.ulearning.cn" + text
    return "https://courseweb.ulearning.cn/" + text


def _absolute_umooc_cover(url: str) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if text.startswith("http://") or text.startswith("https://") or text.startswith("//"):
        return _absolute_umooc_url(text)
    return "https://leicloud.ulearning.cn/" + text.lstrip("/")


def _parse_progress_int(value) -> int:
    if isinstance(value, (int, float)):
        try:
            return max(0, min(100, int(round(float(value)))))
        except Exception:
            return 0
    text = str(value or "")
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return 0
    try:
        return max(0, min(100, int(round(float(m.group(1))))))
    except Exception:
        return 0


def decode_umooc_text(value) -> str:
    """还原优学院 Cookie / 接口里旧式 %uXXXX 或 URL 编码的中文。"""
    text = str(value or "").strip()
    if not text or "%" not in text:
        return text
    for _ in range(2):
        if "%u" in text or "%U" in text:
            text = re.sub(r"%[uU]([0-9a-fA-F]{4})",
                          lambda m: chr(int(m.group(1), 16)), text)
            try:
                text = text.encode("utf-16", "surrogatepass").decode("utf-16")
            except Exception:
                pass
        if "%" not in text:
            break
        try:
            decoded = unquote(text)
        except Exception:
            decoded = text
        if decoded == text:
            break
        text = decoded
    return text.strip()


def _normalize_umooc_course(raw: dict, dom: Optional[dict] = None, index: int = 0) -> Optional[dict]:
    raw = raw if isinstance(raw, dict) else {}
    dom = dom if isinstance(dom, dict) else {}
    cid = _umooc_first(raw.get("id"), raw.get("courseId"), raw.get("ocId"), dom.get("id"))
    name = decode_umooc_text(_umooc_first(raw.get("name"), raw.get("courseName"),
                                          raw.get("title"), dom.get("name")))
    if not cid and not name:
        return None
    teacher = decode_umooc_text(_umooc_first(raw.get("teacherName"), raw.get("teacher"),
                                             raw.get("teachers"), dom.get("teacher")))
    class_name = _umooc_first(raw.get("className"), raw.get("classNames"), raw.get("class_name"),
                              dom.get("class_name"))
    if not class_name:
        class_name = _umooc_first(raw.get("creatorOrgName"), raw.get("orgName"),
                                  raw.get("schoolName"), raw.get("org_name"), dom.get("org_name"))
    class_name = decode_umooc_text(class_name)
    cover = _umooc_first(dom.get("cover"), raw.get("cover"), raw.get("coverUrl"),
                         raw.get("img"), raw.get("imageUrl"))
    if cover:
        cover = _absolute_umooc_cover(cover)
    progress = raw.get("learnProgress")
    if progress is None:
        progress = raw.get("progress")
    if progress is None:
        progress = dom.get("progress")
    term = decode_umooc_text(_umooc_first(raw.get("termName"), raw.get("term"), raw.get("termNum")))
    unique_id = cid or ("course-" + str(index))
    return {
        "id": unique_id,
        "course_info_id": unique_id,
        "course_id": cid or unique_id,
        "class_id": _umooc_first(raw.get("classId")),
        "name": name or ("课程 " + str(index + 1)),
        "class_name": class_name,
        "teacher": teacher,
        "term": term,
        "cover": cover,
        "progress": _parse_progress_int(progress),
    }


def _merge_umooc_courses(api_rows: list, dom_rows: list) -> list[dict]:
    dom_by_id: dict[str, dict] = {}
    dom_order: list[str] = []
    dom_only: list[dict] = []
    for item in dom_rows or []:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or "").strip()
        if cid:
            dom_by_id[cid] = item
            dom_order.append(cid)
        else:
            dom_only.append(item)
    courses: list[dict] = []
    seen: set[str] = set()
    api_by_id: dict[str, dict] = {}
    for row in api_rows or []:
        if not isinstance(row, dict):
            continue
        cid = _umooc_first(row.get("id"), row.get("courseId"), row.get("ocId"))
        dom = dom_by_id.get(cid) if cid else None
        item = _normalize_umooc_course(row, dom, len(courses))
        if not item:
            continue
        key = item["id"]
        if key in seen:
            continue
        seen.add(key)
        api_by_id[key] = item
        courses.append(item)
    for item in dom_only:
        normalized = _normalize_umooc_course({}, item, len(courses))
        if normalized and normalized["id"] not in seen:
            seen.add(normalized["id"])
            courses.append(normalized)
    if dom_order:
        rank = {cid: idx for idx, cid in enumerate(dom_order)}
        courses.sort(key=lambda c: (rank.get(str(c.get("id") or ""), 10 ** 6)
                                    + (0 if str(c.get("id") or "") in api_by_id else 1000)))
    return courses


def _umooc_cookie_value(context, name: str) -> str:
    try:
        for cookie in context.cookies():
            if cookie.get("name") == name:
                value = str(cookie.get("value") or "")
                if value:
                    return unquote(value) if "%" in value else value
    except Exception:
        pass
    return ""


def _umooc_cookie_json(context, name: str) -> dict:
    raw = _umooc_cookie_value(context, name)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return {}


def _umooc_fetch_courses_api(context, auth: str) -> list:
    """用当前登录 Cookie 直接分页读取课程接口，避免依赖页面渲染。"""
    base = "https://courseapi.ulearning.cn"
    headers = {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Referer": UMOOC_COURSE_LIST_URL,
        "Origin": "https://courseweb.ulearning.cn",
    }
    if auth:
        headers["Authorization"] = auth
    rows: list = []
    seen: set = set()
    total = 0
    for pn in range(1, 31):
        url = (f"{base}/courses/students?keyword=&publishStatus=1&type=1"
               f"&pn={pn}&ps=50&lang=zh")
        try:
            resp = context.request.get(url, headers=headers, timeout=12000)
        except Exception as exc:
            log.debug("优学院课程接口请求失败：%s", type(exc).__name__)
            break
        if resp.status != 200:
            log.debug("优学院课程接口状态码异常：%s", resp.status)
            break
        try:
            data = resp.json()
        except Exception:
            break
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = data.get("courseList") or data.get("rows")
            if not items and isinstance(data.get("data"), dict):
                items = (data["data"].get("courseList") or data["data"].get("rows")
                         or data["data"])
            try:
                total = int(data.get("total") or total or 0)
            except Exception:
                pass
        else:
            items = []
        if not isinstance(items, list) or not items:
            break
        added = 0
        for row in items:
            if not isinstance(row, dict):
                continue
            cid = _umooc_first(row.get("id"), row.get("courseId"), row.get("ocId"))
            key = cid or json.dumps(row, ensure_ascii=False, sort_keys=True)[:120]
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
            added += 1
        if added == 0:
            break
        if total and len(rows) >= total:
            break
        if not total and len(items) < 50:
            break
    return rows


def fast_close_browser(context, log_sink=None) -> None:
    """尽快关闭当前 Playwright 浏览器上下文。

    Windows 下 Edge 优雅关闭偶尔要 6~30 秒；这里只针对程序自己创建的无界面浏览器，
    取到浏览器进程后强制结束进程树，再让 Playwright 收尾，不影响用户正常浏览器。
    """
    if os.name == "nt":
        try:
            browser = context.browser
            if browser is not None:
                cdp = browser.new_browser_cdp_session()
                try:
                    info = cdp.send("SystemInfo.getProcessInfo")
                finally:
                    try:
                        cdp.detach()
                    except Exception:
                        pass
                procs = info.get("processInfo", []) if isinstance(info, dict) else []
                pids = [int(item.get("id")) for item in procs
                        if str(item.get("type")) == "browser" and item.get("id")]
                if pids:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pids[0])],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        timeout=5,
                    )
        except Exception as exc:
            log.debug("优学院后台浏览器快速结束失败：%s", type(exc).__name__)
    try:
        context.close()
    except Exception:
        pass


def capture_umooc_snapshot(profile_dir, credentials_file, log_sink=None) -> dict:
    """静默打开优学院登录页填账号密码，读取个人中心头像/姓名与课程列表（只返回数据）。"""
    started_total = time.time()
    creds = load_umooc_credentials(credentials_file) if credentials_file else None
    if not creds:
        raise RuntimeError("未找到优学院账号密码，请先保存账号密码")
    profile = Path(profile_dir).expanduser().resolve()
    profile.mkdir(parents=True, exist_ok=True)
    args = argparse.Namespace(
        url=UMOOC_LOGIN_URL,
        credentials_file=str(credentials_file),
        headless=True,
        no_notify=True,
    )
    captured = {"rows": [], "total": 0}

    _umooc_stage(log_sink, "启动后台浏览器…")
    with sync_playwright() as playwright:
        launch_started = time.time()
        context = playwright.chromium.launch_persistent_context(
            str(profile),
            channel="msedge",
            headless=True,
            viewport={"width": 1366, "height": 900},
            args=["--disable-blink-features=AutomationControlled", "--mute-audio"],
            ignore_default_args=["--enable-automation"],
        )
        _umooc_stage(log_sink, f"后台浏览器已启动（{time.time() - launch_started:.1f}s）")
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        clear_started = time.time()
        try:
            context.clear_cookies()
        except Exception:
            pass
        _umooc_stage(log_sink, f"已清理旧会话（{time.time() - clear_started:.1f}s）")
        page = context.pages[0] if context.pages else context.new_page()

        def _accept_dialog(dialog):
            try:
                dialog.accept()
            except Exception:
                pass

        page.on("dialog", _accept_dialog)
        try:
            context.on("page", lambda p: p.on("dialog", _accept_dialog))
        except Exception:
            pass

        def _on_response(resp):
            try:
                if "/courses/students" in resp.url and resp.status == 200:
                    data = resp.json()
                    if isinstance(data, dict):
                        rows = data.get("courseList")
                        if isinstance(rows, list) and rows:
                            captured["rows"] = rows
                        try:
                            captured["total"] = int(data.get("total") or captured["total"] or 0)
                        except Exception:
                            pass
            except Exception:
                pass

        page.on("response", _on_response)
        closed = {"done": False}
        try:
            login_error: dict = {}
            if not _umooc_login(page, args, error_out=login_error, log_sink=log_sink):
                raise RuntimeError(login_error.get("error") or "优学院登录失败，请检查账号或密码")
            log.info("优学院静默登录成功，正在读取个人中心与课程列表…")
            _umooc_stage(log_sink, "开始读取课程列表与个人中心资料…")

            # 登录后先取 Cookie 里的账户信息（姓名/头像/学校），作为个人中心资料的兜底
            auth_token = _umooc_cookie_value(context, "AUTHORIZATION")
            cookie_info = _umooc_cookie_json(context, "USER_INFO")

            _umooc_stage(log_sink, "打开课程列表页面…")
            list_started = time.time()
            try:
                page.goto(UMOOC_COURSE_LIST_URL, wait_until="domcontentloaded", timeout=45000)
            except Exception as exc:
                log.debug("打开优学院课程列表失败：%s", exc)
                _umooc_stage(log_sink, f"打开课程列表页面较慢或失败（{time.time() - list_started:.1f}s）", "warning")
            else:
                _umooc_stage(log_sink, f"课程列表页面已打开（{time.time() - list_started:.1f}s）")

            # 优先用带鉴权的接口直接分页读取课程，不依赖页面是否渲染出卡片
            api_started = time.time()
            api_rows: list[dict] = []
            if not auth_token:
                auth_token = _umooc_cookie_value(context, "AUTHORIZATION")
            if auth_token:
                api_rows = _umooc_fetch_courses_api(context, auth_token)
                _umooc_stage(log_sink, f"课程接口读取：{len(api_rows)} 门（{time.time() - api_started:.1f}s）")
            else:
                _umooc_stage(log_sink, "未读取到登录令牌，改用页面接口读取课程…", "warning")

            # 页面 DOM / 网络响应只用于补充封面与排序；接口成功时最多等 2.5 秒
            dom_rows: list[dict] = []
            started = time.time()
            max_wait = 2.5 if api_rows else 10.0
            deadline = started + max_wait
            wait_note = 0.0
            while time.time() < deadline:
                _umooc_prompt(page)
                try:
                    dom_rows = page.evaluate(UMOOC_COURSE_DOM_JS) or []
                except Exception:
                    dom_rows = []
                if dom_rows:
                    break
                if not api_rows and captured["rows"]:
                    break
                if not api_rows:
                    try:
                        body_text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
                    except Exception:
                        body_text = ""
                    if body_text and any(word in body_text for word in ("暂无", "还没有", "没有课程", "暂无课程", "未找到课程")):
                        break
                    if time.time() - started > 3 and "登录" in body_text and ("密码" in body_text or "扫码" in body_text) \
                            and "课程" not in body_text:
                        raise RuntimeError("优学院登录状态未保持，请重试")
                    waited = time.time() - started
                    if waited - wait_note >= 5.0:
                        wait_note = waited
                        _umooc_stage(log_sink, f"等待课程卡片加载（已等待 {waited:.0f}s）…")
                pause(page, 0.4)
            _umooc_stage(log_sink, f"课程页扫描：卡片 {len(dom_rows)} 个，捕获接口 {len(captured['rows'])} 条（{time.time() - started:.1f}s）")

            if not api_rows:
                api_started = time.time()
                try:
                    fetched = page.evaluate(UMOOC_FETCH_COURSES_JS)
                    if isinstance(fetched, dict) and isinstance(fetched.get("rows"), list):
                        api_rows = fetched["rows"]
                except Exception as exc:
                    log.debug("读取优学院课程接口失败：%s", exc)
                if not api_rows and captured["rows"]:
                    api_rows = captured["rows"]
                _umooc_stage(log_sink, f"页面接口读取：{len(api_rows)} 门（{time.time() - api_started:.1f}s）")
            elif not dom_rows:
                try:
                    dom_rows = page.evaluate(UMOOC_COURSE_DOM_JS) or []
                except Exception:
                    pass
            courses = _merge_umooc_courses(api_rows, dom_rows if isinstance(dom_rows, list) else [])
            _umooc_stage(log_sink, f"课程列表整理完成：共 {len(courses)} 门")

            user_basic: dict = {}
            try:
                user_basic = page.evaluate(UMOOC_USER_BASIC_JS) or {}
            except Exception:
                user_basic = {}
            info = user_basic.get("info") if isinstance(user_basic.get("info"), dict) else {}
            base_name = decode_umooc_text(_umooc_first(
                cookie_info.get("name"), cookie_info.get("realName"), cookie_info.get("userName"),
                cookie_info.get("loginName"),
                user_basic.get("menuName"),
                info.get("name"), info.get("realName"), info.get("loginName"),
            ))
            base_avatar = _umooc_first(
                cookie_info.get("avatar"), cookie_info.get("headimage"), cookie_info.get("headImage"),
                cookie_info.get("avatarUrl"), cookie_info.get("img"),
                user_basic.get("menuAvatar"),
                info.get("avatar"), info.get("headimage"),
            )
            if base_avatar:
                base_avatar = _absolute_umooc_url(base_avatar)

            pc_info: dict = {}
            _umooc_stage(log_sink, "读取个人中心姓名与头像…")
            profile_started = time.time()
            try:
                page.goto(UMOOC_PROFILE_URL, wait_until="domcontentloaded", timeout=30000)
            except Exception as exc:
                log.debug("打开优学院个人中心失败：%s", exc)
                _umooc_stage(log_sink, f"打开个人中心较慢或失败（{time.time() - profile_started:.1f}s）", "warning")
            deadline = time.time() + 5.0
            profile_note = 0.0
            while time.time() < deadline:
                _umooc_prompt(page)
                try:
                    pc_info = page.evaluate(UMOOC_PERSONAL_CENTER_JS) or {}
                except Exception:
                    pc_info = {}
                if isinstance(pc_info, dict):
                    if pc_info.get("name") and pc_info.get("img"):
                        break
                    if pc_info.get("hasPassword"):
                        break
                waited = time.time() - profile_started
                if waited - profile_note >= 3.0:
                    profile_note = waited
                    _umooc_stage(log_sink, f"等待个人中心资料渲染（已等待 {waited:.0f}s）…")
                pause(page, 0.3)
            _umooc_stage(log_sink, f"个人中心资料读取完成（{time.time() - profile_started:.1f}s）")
            if not (isinstance(pc_info, dict) and (pc_info.get("name") or pc_info.get("img"))):
                if base_name or base_avatar:
                    _umooc_stage(log_sink, "个人中心未读取到资料，使用账户信息兜底")
                else:
                    _umooc_stage(log_sink, "未读取到个人中心资料，继续使用账户信息", "warning")

            name = decode_umooc_text(_umooc_first(
                pc_info.get("name") if isinstance(pc_info, dict) else "",
                base_name,
            )) or creds.get("username", "")
            avatar_src = _umooc_first(
                pc_info.get("img") if isinstance(pc_info, dict) else "",
                base_avatar,
            )
            if avatar_src:
                avatar_src = _absolute_umooc_url(avatar_src)
            avatar_remote = _strip_url_query(avatar_src)
            org_name = _umooc_first(
                cookie_info.get("orgName"), cookie_info.get("schoolName"), cookie_info.get("org_name"),
                info.get("orgName"), info.get("schoolName"), info.get("org_name"),
                user_basic.get("orgName"),
            )
            if not org_name and courses:
                org_name = _umooc_first(api_rows[0].get("creatorOrgName") if api_rows and isinstance(api_rows[0], dict) else "")
            org_name = decode_umooc_text(org_name)

            avatar_bytes = b""
            avatar_mime = ""
            avatar_started = time.time()
            if avatar_src:
                _umooc_stage(log_sink, "下载头像…")
                for attempt in range(2):
                    try:
                        resp = context.request.get(avatar_src, timeout=8000,
                                                   headers={"Referer": "https://courseweb.ulearning.cn/"})
                        if resp.status == 200:
                            blob = resp.body()
                            if blob and len(blob) <= 2 * 1024 * 1024:
                                avatar_bytes = blob
                                avatar_mime = str(resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                                break
                    except Exception as exc:
                        log.debug("读取优学院头像失败：%s", type(exc).__name__)
                    if attempt == 0:
                        time.sleep(0.4)
                if avatar_bytes:
                    _umooc_stage(log_sink, f"头像已获取（{len(avatar_bytes) // 1024} KB，{time.time() - avatar_started:.1f}s）")
                else:
                    _umooc_stage(log_sink, f"头像下载失败，将使用远程地址（{time.time() - avatar_started:.1f}s）", "warning")
            close_started = time.time()
            _umooc_stage(log_sink, "关闭后台浏览器…")
            fast_close_browser(context, log_sink=log_sink)
            closed["done"] = True
            _umooc_stage(log_sink, f"后台浏览器已关闭（{time.time() - close_started:.2f}s）")
            _umooc_stage(log_sink, f"登录数据抓取完成（总用时 {time.time() - started_total:.1f}s）")
            return {
                "profile": {
                    "name": name,
                    "avatar_remote": avatar_remote,
                    "org_name": org_name,
                },
                "courses": courses,
                "avatar_bytes": avatar_bytes,
                "avatar_mime": avatar_mime,
            }
        finally:
            if not closed["done"]:
                close_started = time.time()
                _umooc_stage(log_sink, "关闭后台浏览器…")
                fast_close_browser(context, log_sink=log_sink)
                _umooc_stage(log_sink, f"后台浏览器已关闭（{time.time() - close_started:.2f}s）")


def _umooc_is_player(page: Page) -> bool:
    text, _parent = _umooc_find_label(page, ["下一页", "上一页"])
    if text:
        return True
    return _umooc_video_count(page) > 0


def _umooc_is_course_page(page: Page) -> bool:
    try:
        return str(page.url).startswith(UMOOC_COURSE_PREFIX)
    except Exception:
        return False


def _umooc_find_course_page(context, current: Page, args: argparse.Namespace) -> Optional[Page]:
    """等待用户选课后打开的 ua.ulearning.cn/learnCourse 标签页。"""
    try:
        pages = [p for p in context.pages if not p.is_closed()]
    except Exception:
        pages = []
    for candidate in reversed(pages):
        if _umooc_is_course_page(candidate):
            try:
                candidate.bring_to_front()
            except Exception:
                pass
            return candidate
    if _umooc_is_course_page(current):
        return current
    return None


def _umooc_new_page(context, known_ids: set[int], current: Page) -> Page:
    """只切到操作后新开的标签页，不再在已有课程页/学习页之间来回切。"""
    try:
        pages = [p for p in context.pages if not p.is_closed()]
    except Exception:
        return current
    for candidate in reversed(pages):
        if id(candidate) in known_ids:
            continue
        try:
            url = candidate.url or ""
        except Exception:
            url = ""
        if "login" in url.lower():
            known_ids.add(id(candidate))
            continue
        known_ids.add(id(candidate))
        try:
            candidate.bring_to_front()
        except Exception:
            pass
        log.info("切换到新打开的标签页：%s", url)
        return candidate
    if current.is_closed() and pages:
        return pages[-1]
    return current


def _umooc_pick_page(context, current: Page, args: argparse.Namespace) -> Page:
    try:
        pages = [p for p in context.pages if not p.is_closed()]
    except Exception:
        return current
    if not pages:
        return current
    if current.is_closed():
        current = pages[-1]
    for candidate in reversed(pages):
        if candidate is current:
            continue
        try:
            url = candidate.url or ""
        except Exception:
            url = ""
        if "login" in url.lower():
            continue
        log.info("检测到新的浏览器窗口，切换到：%s", url)
        try:
            candidate.bring_to_front()
        except Exception:
            pass
        return candidate
    try:
        current.bring_to_front()
    except Exception:
        pass
    return current


def _umooc_video_status(page: Page, rate: float) -> list[dict]:
    script = r"""
    (rate) => {
      const visible = el => {
        if (!el || !el.getBoundingClientRect) return false;
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        return r.width > 20 && r.height > 20 && s.display !== 'none' &&
               s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
      };
      const videos = [...document.querySelectorAll('video')].filter(visible);
      videos.forEach(v => {
        try {
          v.muted = true;
          v.playbackRate = rate;
          const p = v.play();
          if (p && p.catch) p.catch(() => {});
        } catch (e) {}
      });
      return videos.map(v => ({
        current: isFinite(v.currentTime) ? v.currentTime : 0,
        duration: isFinite(v.duration) ? v.duration : 0,
        paused: !!v.paused,
        ended: !!v.ended,
        ready: v.readyState || 0
      }));
    }
    """
    result = []
    for frame in page.frames:
        try:
            items = frame.evaluate(script, rate)
            if isinstance(items, list):
                result.extend([item for item in items if isinstance(item, dict)])
        except Exception:
            continue
    return result


def _umooc_video_count(page: Page) -> int:
    script = r"""
    () => [...document.querySelectorAll('video')].filter(v => {
      const r = v.getBoundingClientRect();
      const s = getComputedStyle(v);
      return r.width > 20 && r.height > 20 && s.display !== 'none' &&
             s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
    }).length
    """
    count = 0
    for frame in page.frames:
        try:
            count += int(frame.evaluate(script) or 0)
        except Exception:
            continue
    return count


UMOOC_VIDEO_INFO_JS = r"""
({index, rate}) => {
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 20 && r.height > 20 && s.display !== 'none' &&
           s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
  };
  const videos = [...document.querySelectorAll('video')].filter(visible);
  const v = videos[index];
  if (!v) return null;
  videos.forEach((item, itemIndex) => {
    if (itemIndex !== index) {
      try { item.pause(); } catch (e) {}
    }
  });
  let completed = false;
  let node = v;
  for (let depth = 0; depth < 6 && node; depth += 1, node = node.parentElement) {
    const text = (node.innerText || '') + ' ' +
      [...node.querySelectorAll('img')].map(img => (img.alt || img.title || '')).join(' ') +
      ' ' + (node.getAttribute ? (node.getAttribute('aria-label') || '') : '');
    if (/已看完|已完成|已学完/.test(text) && node.querySelectorAll('video').length <= 1) {
      completed = true;
      break;
    }
  }
  if (!completed) {
    const vr = v.getBoundingClientRect();
    for (const el of document.querySelectorAll('span,div,p,em,strong,label,li,a')) {
      if (!visible(el)) continue;
      const t = (el.innerText || '').trim();
      if (!t || t.length > 24 || !/已看完|已完成|已学完/.test(t)) continue;
      const r = el.getBoundingClientRect();
      const below = r.top >= vr.bottom - 32 && r.top <= vr.bottom + 260;
      const overlap = r.right > vr.left - 40 && r.left < vr.right + 40;
      if (below && overlap) {
        completed = true;
        break;
      }
    }
  }
  if (!completed) {
    try {
      v.muted = true;
      v.playbackRate = rate;
      const p = v.play();
      if (p && p.catch) p.catch(() => {});
    } catch (e) {}
  }
  return {
    count: videos.length,
    completed,
    current: isFinite(v.currentTime) ? v.currentTime : 0,
    duration: isFinite(v.duration) ? v.duration : 0,
    ended: !!v.ended,
    paused: !!v.paused
  };
}
"""


def _umooc_marker_count(page: Page) -> int:
    """统计当前页所有 frame 里可见的「已看完 / 已完成 / 已学完」标识。"""
    script = r"""
    () => {
      const visible = el => {
        if (!el || !el.getBoundingClientRect) return false;
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        return r.width > 2 && r.height > 2 && s.display !== 'none' &&
               s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
      };
      const core = t => (t || '').replace(/[^\u4e00-\u9fa5]/g, '');
      const wanted = ['已看完', '已完成', '已学完'];
      let count = 0;
      for (const el of document.querySelectorAll('span,div,p,em,strong,label,li,a')) {
        if (!visible(el)) continue;
        const text = core((el.innerText || '').trim());
        if (!wanted.includes(text)) continue;
        const childSame = [...el.children].some(child =>
          core((child.innerText || '').trim()) === text);
        if (!childSame) count += 1;
      }
      if (count === 0 && document.body) {
        const matches = (document.body.innerText || '').match(/已看完|已完成|已学完/g);
        count = matches ? matches.length : 0;
      }
      return count;
    }
    """
    total = 0
    for frame in page.frames:
        try:
            total += int(frame.evaluate(script) or 0)
        except Exception:
            continue
    return total


def _umooc_pause_videos(page: Page) -> None:
    for frame in page.frames:
        try:
            frame.evaluate(
                "() => { for (const v of document.querySelectorAll('video')) {"
                " try { v.pause(); } catch (e) {} } }")
        except Exception:
            continue


def _umooc_watch_videos(page: Page, args: argparse.Namespace) -> int:
    total = 0
    global_total = _umooc_video_count(page)
    if global_total <= 0:
        return 0
    initial_markers = _umooc_marker_count(page)
    log.info("全页检测到 %d 个视频、%d 个「已看完」标识。", global_total, initial_markers)
    global_index = 0
    for frame in list(page.frames):
        try:
            count = int(frame.evaluate(
                "() => [...document.querySelectorAll('video')].filter(v => {"
                " const r=v.getBoundingClientRect(); const s=getComputedStyle(v);"
                " return r.width>20 && r.height>20 && s.display!=='none' &&"
                " s.visibility!=='hidden' && parseFloat(s.opacity||'1')>0.05; }).length"
            ) or 0)
        except Exception:
            continue
        if count <= 0:
            continue
        index = 0
        while index < count:
            page_markers = _umooc_marker_count(page)
            if page_markers > global_index:
                log.info("全页已有 %d 个「已看完」标识，跳过第 %d 个视频。",
                         page_markers, global_index + 1)
                _umooc_pause_videos(page)
                global_index += 1
                index += 1
                continue
            try:
                info = frame.evaluate(
                    UMOOC_VIDEO_INFO_JS,
                    {"index": index, "rate": float(args.rate)})
            except Exception:
                break
            if not isinstance(info, dict):
                break
            count = int(info.get("count") or count)
            if info.get("completed"):
                log.info("第 %d 个视频下方已有「已看完」标识，直接看下一个。",
                         global_index + 1)
                index += 1
                global_index += 1
                continue
            log.info("开始播放第 %d/%d 个视频，等待看完标识或播放结束…",
                     global_index + 1, global_total)
            total += 1
            started = time.time()
            baseline_markers = _umooc_marker_count(page)
            while True:
                _umooc_prompt(page)
                try:
                    info = frame.evaluate(
                        UMOOC_VIDEO_INFO_JS,
                        {"index": index, "rate": float(args.rate)})
                except Exception:
                    info = None
                if not isinstance(info, dict):
                    break
                if info.get("completed"):
                    log.info("第 %d 个视频已出现「已看完」标识。", global_index + 1)
                    break
                current_markers = _umooc_marker_count(page)
                if current_markers > baseline_markers:
                    log.info("全页「已看完」标识增加到 %d 个，当前视频完成。",
                             current_markers)
                    break
                duration = float(info.get("duration") or 0)
                current = float(info.get("current") or 0)
                if info.get("ended") or (duration > 0 and current >= duration - 0.8):
                    log.info("第 %d 个视频播放完毕。", global_index + 1)
                    break
                if time.time() - started > max(0.5, float(args.max_watch_hours)) * 3600:
                    log.warning("第 %d 个视频等待超时，继续下一个。", global_index + 1)
                    break
                pause(page, 1.0)
            index += 1
            global_index += 1
            pause(page, 0.8)
    if total <= 0:
        return global_total
    pause(page, max(0.5, float(args.post_video_delay)))
    return total


def _umooc_scroll_bottom(page: Page) -> None:
    for frame in page.frames:
        try:
            frame.evaluate(
                "() => { window.scrollTo(0, document.body ? document.body.scrollHeight : 999999);"
                " if (document.documentElement) document.documentElement.scrollTop = 999999; }")
        except Exception:
            continue
    pause(page, 1.5)


def _umooc_page_text(page: Page) -> str:
    chunks = []
    for frame in page.frames:
        try:
            chunks.append(str(frame.evaluate(
                "() => document.body ? document.body.innerText : ''")))
        except Exception:
            continue
    return "\n".join(chunks)


def _umooc_skip_quiz_dialogs(context, page: Page, args: argparse.Namespace,
                             known_ids: set[int]) -> Page:
    """跳过单元小测：确认离开未完成页面，再点继续下一章。"""
    started = time.time()
    acted = False
    deadline = started + 2.0
    for _ in range(14):
        page = _umooc_new_page(context, known_ids, page)
        _umooc_prompt(page)
        text = ""
        for candidate in context.pages:
            if candidate.is_closed():
                continue
            candidate_text = _umooc_page_text(candidate)
            if ("本页面还有题目没有完成" in candidate_text
                    or "确定要切换页面吗" in candidate_text
                    or "本章有部分页面未完成学习" in candidate_text):
                page = candidate
                text = candidate_text
                try:
                    page.bring_to_front()
                except Exception:
                    pass
                break
        if not text:
            text = _umooc_page_text(page)

        if ("本页面还有题目没有完成" in text or "确定要切换页面吗" in text):
            clicked = _umooc_js_click_text(page, ["确定离开", "确认离开"], exact=True)
            if not clicked:
                clicked = _umooc_js_click_text(page, ["确定离开", "确认离开"], exact=False)
            if clicked:
                log.info("检测到未完成题目提示，已点击「%s」。", clicked)
                acted = True
                deadline = time.time() + 7.0
                pause(page, 1.0)
                continue

        if "本章有部分页面未完成学习" in text:
            clicked = _umooc_js_click_text(page, ["继续下一章"], exact=True)
            if not clicked:
                clicked = _umooc_js_click_text(page, ["继续下一章"], exact=False)
            if clicked:
                log.info("已点击「%s」，跳过单元小测。", clicked)
                acted = True
                deadline = time.time() + 5.0
                pause(page, 1.2)
                continue

        if acted:
            if time.time() > deadline:
                break
        elif time.time() - started > 3.0:
            break
        pause(page, 0.5)
    return page


UMOOC_QUIZ_SYSTEM_PROMPT = """你是一个严谨的课程答题助手。请只返回一个 JSON 对象，不要输出 Markdown 代码块或任何额外解释。
输入会给出优学院练习页的若干题目（id、type、type_title、prompt、choices、blanks、blank_choices 等）。
输出格式固定为：
{"answers":[{"id":"题目id","choices":["A"],"texts":["答案1"],"truth":true,"order":["A","B"]}]}
规则：
1. 单选题（type=1）在 choices 中填 1 个正确选项字母；多选题（type=2）在 choices 中按字母顺序列出所有正确选项。
2. 判断题（type=4）：正确填 truth=true，错误填 truth=false。
3. 填空题（type=3）：在 texts 中按题目中 [[1]]、[[2]] ... 的顺序给出每个空应填的内容，保持正确的大小写、时态和单复数。
4. 完形/选词填空（type=11/17/23）：blank_choices 按 [[1]]、[[2]] ... 的顺序列出每个空的候选项；在 choices 中按顺序给出每个空应选的选项字母（如 ["A","B"]）。
5. 排序题（type=12）：在 order 中按正确顺序给出选项字母（如 ["A","C","B"]）。
6. 简答/翻译/写作（type=5/9/10）：在 texts[0] 中给出完整答案。
7. 综合题的子题会分别列出，请为每个子题 id 单独作答。
8. 必须为每个 id 返回答案，不要遗漏；只输出一个合法 JSON 对象。"""

UMOOC_TYPE_NAMES = {
    1: "单选题", 2: "多选题", 3: "填空题", 4: "判断题", 5: "简答题",
    6: "匹配题", 7: "阅读题", 8: "听力题", 9: "写作题", 10: "翻译题",
    11: "完形填空", 12: "排序题", 13: "说明模块", 14: "语法模块",
    15: "词汇模块", 16: "口语题", 17: "选词填空", 18: "附件上传题",
    23: "完形填空", 24: "综合题",
}

JS_UMOOC_QUIZ_STATE = r"""
() => {
  const norm = s => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  const stripHtml = (html) => {
    try {
      const d = document.createElement('div');
      d.innerHTML = String(html || '');
      return norm(d.innerText || d.textContent || '');
    } catch (e) {
      return norm(String(html || '').replace(/<[^>]*>/g, ' '));
    }
  };
  let page = null;
  try {
    const vm = window.koLearnCourseViewModel || window.test || null;
    page = vm && vm.currentPage ? vm.currentPage() : null;
  } catch (e) { page = null; }
  const view = document.querySelector('.page-scroller .question-view, .question-view');
  const viewInModal = !!(view && view.closest && view.closest('.video-question-modal'));
  function stemText(q) {
    try {
      const root = document.querySelector('#question' + q.id());
      if (root) {
        const el = root.querySelector('.question-title-html') || root.querySelector('.question-title-text');
        if (el) {
          const clone = el.cloneNode(true);
          clone.querySelectorAll('.select2-container, .custom-select').forEach(n => { if (n.parentNode) n.parentNode.removeChild(n); });
          const blanks = clone.querySelectorAll('input.blank-input, select.cloze-input');
          let bi = 0;
          blanks.forEach(node => {
            bi += 1;
            const span = document.createElement('span');
            span.textContent = '[[' + bi + ']]';
            if (node.parentNode) node.parentNode.replaceChild(span, node);
          });
          const t = norm(clone.textContent || clone.innerText || '');
          if (t) return t;
        }
      }
    } catch (e) {}
    return stripHtml(q && q.title ? q.title() : '');
  }
  function choicesOf(q) {
    try {
      return (q && q.choices ? q.choices() : []).map(c => ({
        option: norm(c && c.option ? c.option() : ''),
        text: stripHtml(c && c.title ? c.title() : '')
      }));
    } catch (e) { return []; }
  }
  function blankCount(q) {
    try {
      const root = document.querySelector('#question' + q.id());
      if (root) {
        const count = root.querySelectorAll('input.blank-input, select.cloze-input').length;
        if (count) return count;
      }
    } catch (e) {}
    try { if (q && q.blankNum) return Number(q.blankNum) || 0; } catch (e) {}
    const matches = stemText(q).match(/\[\[\d+\]\]/g);
    return matches ? matches.length : 0;
  }
  function extractQuestion(q, contextTitle) {
    const type = Number(q && q.type ? q.type() : 0);
    const item = {
      id: String(q && q.id ? q.id() : ''),
      sort: Number(q && q.sort ? q.sort() : 0) || 0,
      type: type,
      type_title: norm(q && q.typeTitle ? q.typeTitle() : ''),
      prompt: stemText(q),
      status: !!(q && q.status ? q.status() : false)
    };
    const choices = choicesOf(q);
    if (choices.length) item.choices = choices;
    if (contextTitle) item.context = contextTitle;
    if (type === 3) {
      item.blanks = blankCount(q);
    } else if (type === 11 || type === 17 || type === 23) {
      let subs = [];
      try { subs = q.subQuestions ? q.subQuestions() : []; } catch (e) {}
      item.blanks = subs.length || blankCount(q);
      item.blank_choices = subs.map((sq, idx) => ({ index: idx + 1, choices: choicesOf(sq) }));
    } else if (type === 12) {
      item.order_choices = true;
    } else if (type === 24) {
      let subs = [];
      try { subs = q.subQuestions ? q.subQuestions() : []; } catch (e) {}
      item.sub_questions = subs.map(sq => extractQuestion(sq, stripHtml(q.title ? q.title() : '')));
    }
    return item;
  }
  const elements = [];
  try {
    const pes = page && page.pageElements ? page.pageElements() : [];
    for (const pe of pes) {
      if (!pe || !pe.type || pe.type() !== 6) continue;
      let qs = [];
      try { qs = pe.questions ? pe.questions() : []; } catch (e) { qs = []; }
      const complete = !!(pe.isQuestionComplete && pe.isQuestionComplete());
      elements.push({
        id: String(pe.id ? pe.id() : ''),
        complete: complete,
        ko_ready: !!(pe.koModel && typeof pe.koModel.submitQuiz === 'function'),
        total_score: Number(pe.getQuestionTotalScore ? pe.getQuestionTotalScore() : 0) || 0,
        user_score: Number(pe.getQuestionUserScore ? pe.getQuestionUserScore() : 0) || 0,
        question_count: qs.length,
        questions: qs.map(q => extractQuestion(q))
      });
    }
  } catch (e) {}
  return {
    has_quiz: !!(elements.length || (view && !viewInModal)),
    has_elements: !!elements.length,
    page_name: page && page.name ? norm(page.name()) : '',
    content_type: page && page.contentType ? Number(page.contentType() || 0) || 0 : 0,
    complete: elements.length > 0 && elements.every(el => el.complete),
    elements: elements
  };
}
"""

JS_UMOOC_QUIZ_APPLY = r"""
(payload) => {
  const answers = payload && payload.answers ? payload.answers : {};
  const norm = s => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  const normOpt = s => String(s == null ? '' : s).trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
  function truthValue(v) {
    if (typeof v === 'boolean') return v;
    const s = String(v == null ? '' : v).trim().toLowerCase();
    if (['true', 't', '1', 'yes', 'y', '对', '正确', '√'].indexOf(s) >= 0) return true;
    if (['false', 'f', '0', 'no', 'n', '错', '错误', '×'].indexOf(s) >= 0) return false;
    return null;
  }
  function answerText(ans) {
    if (!ans || typeof ans !== 'object') return '';
    if (Array.isArray(ans.texts) && ans.texts.length) return String(ans.texts[0] == null ? '' : ans.texts[0]);
    if (ans.text != null) return String(ans.text);
    if (typeof ans.answer === 'string') return ans.answer;
    return '';
  }
  function answerArray(ans) {
    if (!ans || typeof ans !== 'object') return [];
    if (Array.isArray(ans.texts)) return ans.texts.map(x => String(x == null ? '' : x));
    if (Array.isArray(ans.choices)) return ans.choices.map(x => String(x == null ? '' : x));
    if (Array.isArray(ans.answer)) return ans.answer.map(x => String(x == null ? '' : x));
    if (typeof ans.answer === 'string') return [ans.answer];
    if (ans.text != null) return [String(ans.text)];
    return [];
  }
  function applyChoice(q, ans) {
    const choices = q.choices ? q.choices() : [];
    if (!choices.length) return false;
    let picks = Array.isArray(ans.choices) ? ans.choices.map(normOpt) : [];
    if (!picks.length) picks = answerArray(ans).map(normOpt);
    picks = picks.filter(Boolean);
    if (!picks.length) return false;
    const set = {};
    picks.forEach(p => { set[p] = true; });
    let selected = 0;
    for (const c of choices) {
      const opt = normOpt(c.option ? c.option() : '');
      const on = !!set[opt];
      if (c.isSelected) c.isSelected(on);
      if (on) selected++;
    }
    if (!selected) {
      const lower = picks.map(p => p.toLowerCase());
      for (const c of choices) {
        const title = norm(c.title ? c.title() : '').toLowerCase();
        if (title && lower.indexOf(title) >= 0 && c.isSelected) { c.isSelected(true); selected++; }
      }
    }
    return selected > 0;
  }
  function applyFill(q, ans) {
    const root = document.querySelector('#question' + q.id());
    if (!root) return false;
    const inputs = Array.from(root.querySelectorAll('input.blank-input'));
    if (!inputs.length) return false;
    const vals = answerArray(ans);
    let filled = 0;
    inputs.forEach((inp, i) => {
      const val = vals[i] != null ? String(vals[i]) : '';
      inp.value = val;
      try { inp.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) {}
      try { inp.dispatchEvent(new Event('change', { bubbles: true })); } catch (e) {}
      if (val !== '') filled++;
    });
    return filled > 0;
  }
  function applyCloze(q, ans) {
    const root = document.querySelector('#question' + q.id());
    if (!root) return false;
    const selects = Array.from(root.querySelectorAll('select.cloze-input'));
    if (!selects.length) return false;
    let picks = Array.isArray(ans.choices) ? ans.choices.map(normOpt) : answerArray(ans).map(normOpt);
    picks = picks.filter(Boolean);
    let filled = 0;
    selects.forEach((sel, i) => {
      const val = picks[i];
      if (!val) return;
      const opts = Array.from(sel.options || []);
      const hit = opts.find(o => normOpt(o.value) === val) || opts.find(o => normOpt(o.textContent || '') === val);
      if (hit) {
        sel.value = hit.value;
        try { if (window.jQuery) window.jQuery(sel).trigger('change'); } catch (e) {}
        filled++;
      }
    });
    return filled > 0;
  }
  function applyJudge(q, ans) {
    let raw = ans.truth != null ? ans.truth : ans.answer;
    if (raw == null && Array.isArray(ans.choices) && ans.choices.length) {
      const opt = normOpt(ans.choices[0]);
      raw = opt === 'A' ? true : (opt === 'B' ? false : ans.choices[0]);
    }
    const val = truthValue(raw);
    if (val === null) return false;
    try { q.answer(val); } catch (e) { return false; }
    return true;
  }
  function applyText(q, ans) {
    const val = answerText(ans) || answerArray(ans)[0] || '';
    if (!val) return false;
    try { q.answer(val); } catch (e) { return false; }
    try {
      const root = document.querySelector('#question' + q.id());
      const ta = root && root.querySelector('textarea');
      if (ta) { ta.value = val; ta.dispatchEvent(new Event('input', { bubbles: true })); }
    } catch (e) {}
    return true;
  }
  function applySorting(q, ans) {
    let order = [];
    if (Array.isArray(ans.order)) order = ans.order.map(normOpt);
    else if (Array.isArray(ans.choices)) order = ans.choices.map(normOpt);
    else order = answerArray(ans).map(normOpt);
    order = order.filter(Boolean);
    if (!order.length) return false;
    const root = document.querySelector('#question' + q.id());
    if (!root) return false;
    const area = root.querySelector('.drag-choice-area');
    if (area) {
      const items = Array.from(area.querySelectorAll('.choice-item'));
      const map = {};
      items.forEach(it => {
        const cs = it.querySelector('.choice-sort');
        if (cs) map[normOpt(cs.textContent || '')] = it;
      });
      const ordered = order.map(o => map[o]).filter(Boolean);
      if (ordered.length === items.length && ordered.length === order.length) {
        ordered.forEach(it => area.appendChild(it));
      }
    }
    const blanks = Array.from(root.querySelectorAll('.answer-blank'));
    blanks.forEach((b, i) => { if (order[i]) b.textContent = order[i]; });
    try { q.answer(order); } catch (e) {}
    return blanks.length > 0 || order.length > 0;
  }
  function applyOne(q, ans) {
    if (!ans || typeof ans !== 'object') return false;
    const type = Number(q.type ? q.type() : 0);
    if (type === 1 || type === 2) return applyChoice(q, ans);
    if (type === 3) return applyFill(q, ans);
    if (type === 4) return applyJudge(q, ans);
    if (type === 11 || type === 17 || type === 23) return applyCloze(q, ans);
    if (type === 12) return applySorting(q, ans);
    if (type === 5 || type === 9 || type === 10) return applyText(q, ans);
    if (type === 24) return false;
    if (q.choices && q.choices().length && (Array.isArray(ans.choices) || ans.answer != null)) {
      if (applyChoice(q, ans)) return true;
    }
    if (ans.texts || ans.text != null || typeof ans.answer === 'string') return applyText(q, ans);
    return false;
  }
  let page = null;
  try {
    const vm = window.koLearnCourseViewModel || window.test || null;
    page = vm && vm.currentPage ? vm.currentPage() : null;
  } catch (e) { page = null; }
  if (!page || !page.pageElements) return { ok: false, error: 'no-page-model' };
  const pes = page.pageElements().filter(pe => pe && pe.type && pe.type() === 6);
  if (!pes.length) return { ok: false, error: 'no-question-elements' };
  const applied = [];
  const skipped = [];
  for (const pe of pes) {
    let wasComplete = false;
    try { wasComplete = !!(pe.isQuestionComplete && pe.isQuestionComplete()); } catch (e) { wasComplete = false; }
    if (wasComplete) continue;
    try {
      const model = pe.koModel;
      if (model && model.showLimitTimeMask && model.showLimitTimeMask() && typeof model.startQuizTimer === 'function') {
        model.startQuizTimer();
      }
    } catch (e) {}
    let qs = [];
    try { qs = pe.questions ? pe.questions() : []; } catch (e) { qs = []; }
    for (const q of qs) {
      const type = Number(q.type ? q.type() : 0);
      if (type === 24) {
        let subs = [];
        try { subs = q.subQuestions ? q.subQuestions() : []; } catch (e) { subs = []; }
        for (const sq of subs) {
          const sid = String(sq.id ? sq.id() : '');
          const ok = applyOne(sq, answers[sid]);
          if (ok) applied.push(sid); else skipped.push(sid);
        }
      } else {
        const qid = String(q.id ? q.id() : '');
        const ok = applyOne(q, answers[qid]);
        if (ok) applied.push(qid); else skipped.push(qid);
      }
    }
    try {
      const model = pe.koModel;
      if (model && typeof model.submitQuiz === 'function') {
        model.submitQuiz();
      } else {
        const root = document.querySelector('#pageElement' + (pe.id ? pe.id() : ''));
        const btn = root && root.querySelector('.question-operation-area .btn-submit, .question-view .btn-submit');
        if (btn) btn.click();
      }
    } catch (e) {
      skipped.push('submit:' + String(e).slice(0, 100));
    }
  }
  return { ok: true, applied: applied, skipped: skipped };
}
"""


def _umooc_ai_config(args):
    ext_dir = getattr(args, "ai_extensions_dir", None)
    if not ext_dir:
        return None
    try:
        import unipus_auto
    except Exception as exc:
        log.warning("加载 AI 答题模块失败：%s", str(exc)[:120])
        return None
    try:
        ai_cfg = unipus_auto.load_ai_extension(ext_dir, str(getattr(args, "ai_extension_id", "") or ""))
    except Exception as exc:
        log.warning("AI 答题模型不可用：%s", str(exc)[:160])
        return None
    web_profile = str(getattr(args, "ai_web_profile_dir", "") or "").strip()
    if web_profile:
        ai_cfg["web_profile_dir"] = web_profile
    else:
        try:
            ai_cfg["web_profile_dir"] = str(Path(ext_dir).expanduser().resolve().parent)
        except Exception:
            pass
    log.info("优学院答题模型：%s（%s）", ai_cfg.get("name") or "AI 模型", ai_cfg.get("model") or ai_cfg.get("vendor") or "网页版")
    return ai_cfg


def _umooc_quiz_state(page: Page) -> dict:
    try:
        frames = list(page.frames)
    except Exception:
        frames = [page]
    if not frames:
        frames = [page]
    ordered = [page] + [f for f in frames if f is not page]
    for frame in ordered:
        try:
            data = frame.evaluate(JS_UMOOC_QUIZ_STATE)
        except Exception:
            continue
        if isinstance(data, dict) and (data.get("elements") or data.get("has_quiz")):
            return data
    return {}


def _umooc_quiz_ready(page: Page, timeout: float = 10.0) -> dict:
    deadline = time.time() + max(0.5, float(timeout))
    last = {}
    while time.time() < deadline:
        _umooc_prompt(page)
        last = _umooc_quiz_state(page)
        elements = last.get("elements") if isinstance(last, dict) else None
        if isinstance(elements, list) and elements:
            ready = True
            for el in elements:
                if el.get("complete"):
                    continue
                if not el.get("questions") or not el.get("ko_ready"):
                    ready = False
                    break
            if ready:
                return last
        pause(page, 0.4)
    return last if isinstance(last, dict) else {}


def _umooc_collect_quiz_questions(state: dict) -> list[dict]:
    items = []
    for pe in state.get("elements") or []:
        if pe.get("complete"):
            continue
        for q in pe.get("questions") or []:
            qtype = int(q.get("type") or 0)
            if qtype == 24 and q.get("sub_questions"):
                for sq in q["sub_questions"]:
                    item = dict(sq)
                    if q.get("prompt"):
                        item["context"] = q.get("prompt")
                    if not item.get("type_title"):
                        item["type_title"] = UMOOC_TYPE_NAMES.get(int(item.get("type") or 0), "")
                    items.append(item)
            else:
                item = dict(q)
                if not item.get("type_title"):
                    item["type_title"] = UMOOC_TYPE_NAMES.get(qtype, "")
                items.append(item)
    return items


def _umooc_rate_limit_notice(page: Page) -> str:
    """检测优学院页面上的操作频率提示。"""
    try:
        text = page.evaluate(r"""() => {
          const vis = el => {
            if (!el || !el.getBoundingClientRect) return false;
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
          };
          const re = /(操作[^。！!\n]{0,6}频繁|太频繁|过于频繁|频繁操作|请求被?限流|请求过于频繁|访问过于频繁)/;
          const selectors = '.el-message, .el-notification, .ant-message, .ant-message-notice, .layui-layer, .toast, .toast-message, [role=alert], .ui-dialog, .modal';
          const nodes = Array.from(document.querySelectorAll(selectors)).filter(vis);
          for (const el of nodes) {
            const t = String(el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
            const m = t.match(re);
            if (m) return m[0].slice(0, 60);
          }
          const body = document.body ? String(document.body.innerText || '') : '';
          const m2 = body.match(re);
          return m2 ? m2[0].slice(0, 60) : '';
        }""")
        return str(text or "").strip()
    except Exception:
        return ""


def _umooc_wait_rate_limit(page: Page, notice: str = "", max_wait: float = 30.0) -> bool:
    """出现平台频率提示时暂停等待，降低连续触发限流的概率。"""
    detected = str(notice or "").strip() or _umooc_rate_limit_notice(page)
    if not detected:
        return False
    log.warning("检测到平台操作频率提示「%s」，暂停等待限流解除…", detected)
    started = time.time()
    quiet = 0
    while time.time() - started < max_wait:
        pause(page, 1.0)
        if time.time() - started < 5.0:
            continue
        if not _umooc_rate_limit_notice(page):
            quiet += 1
            if quiet >= 2:
                break
        else:
            quiet = 0
    log.info("已等待约 %.0f 秒，继续操作。", time.time() - started)
    return True


def _umooc_ai_answers(ai_cfg: dict, page_name: str, questions: list[dict]) -> dict:
    import unipus_auto
    batches = []
    cur = []
    cur_len = 0
    for q in questions:
        clean = {k: v for k, v in q.items() if v not in (None, "", [], {}, False) or k == "id"}
        size = len(json.dumps(clean, ensure_ascii=False)) + 60
        if cur and cur_len + size > 7000:
            batches.append(cur)
            cur = []
            cur_len = 0
        cur.append(clean)
        cur_len += size
    if cur:
        batches.append(cur)
    all_answers = {}
    for index, batch in enumerate(batches, 1):
        log.info("请求 AI 作答（第 %d/%d 组，%d 题）…", index, len(batches), len(batch))
        prompt = json.dumps({"page_title": page_name or "练习", "questions": batch}, ensure_ascii=False)
        last_error = None
        text = ""
        attempt = 0
        while True:
            attempt += 1
            try:
                text = unipus_auto.call_ai(ai_cfg, UMOOC_QUIZ_SYSTEM_PROMPT, prompt)
                break
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                if any(key in msg for key in ("真人验证", "需要先登录", "登录状态已失效")):
                    raise
                lowered = msg.lower()
                rate_limited = any(key in lowered for key in ("429", "too many", "rate limit", "rate_limit", "频繁", "限流", "请稍后", "try again later"))
                max_attempts = 3 if rate_limited else 2
                if attempt >= max_attempts:
                    raise RuntimeError(msg)
                wait = 2.5 * attempt if rate_limited else 1.0
                log.warning("AI 请求失败，准备重试：%s", msg[:120])
                time.sleep(wait)
        parsed = unipus_auto._parse_ai_json(text)
        if not isinstance(parsed, dict) or not isinstance(parsed.get("answers"), list):
            raise RuntimeError("AI 返回的答案不是约定的 JSON 格式")
        found = {}
        for entry in parsed.get("answers") or []:
            if isinstance(entry, dict):
                qid = str(entry.get("id") or "").strip()
                if qid:
                    found[qid] = entry
        for pos, q in enumerate(batch):
            qid = str(q.get("id") or "")
            raw = found.get(qid)
            if raw is None and pos < len(parsed.get("answers") or []) and isinstance(parsed["answers"][pos], dict):
                raw = parsed["answers"][pos]
            if isinstance(raw, dict):
                all_answers[qid] = raw
        missing = [str(q.get("id")) for q in batch if str(q.get("id")) not in all_answers]
        if missing:
            log.warning("AI 答案缺少题目：%s", ", ".join(missing)[:160])
    log.info("AI 已返回 %d 道题答案。", len(all_answers))
    return all_answers


def _umooc_quiz_all_done(elements: list[dict]) -> bool:
    if not elements:
        return False
    for el in elements:
        if not el.get("complete"):
            return False
        for q in el.get("questions") or []:
            if not q.get("status"):
                return False
            for sq in q.get("sub_questions") or []:
                if not sq.get("status"):
                    return False
    return True


def _umooc_answer_quiz(page: Page, args: argparse.Namespace, timeout: float = 10.0) -> bool:
    state = _umooc_quiz_ready(page, timeout=timeout)
    if not state.get("has_quiz") or not state.get("elements"):
        return False
    elements = state.get("elements") or []
    if all(el.get("complete") for el in elements):
        log.info("当前练习页面已完成，无需重复作答。")
        return True
    ai_cfg = getattr(args, "ai_cfg", None)
    if not ai_cfg:
        log.warning("未配置 AI 答题模型，无法自动完成练习页面。请在「设置 → 扩展 → AI 扩展」配置，并在账号页选择 AI 答题模型。")
        return False
    questions = _umooc_collect_quiz_questions(state)
    if not questions:
        log.warning("练习页面没有可自动作答的题目。")
        return False
    log.info("检测到练习页面「%s」，共 %d 道题，开始自动答题…", state.get("page_name") or "练习", len(questions))
    try:
        answers = _umooc_ai_answers(ai_cfg, str(state.get("page_name") or ""), questions)
    except Exception as exc:
        log.warning("AI 答题失败：%s", str(exc)[:160])
        return False
    if not answers:
        log.warning("AI 未返回有效答案。")
        return False
    try:
        applied = page.evaluate(JS_UMOOC_QUIZ_APPLY, {"answers": answers})
    except Exception as exc:
        log.warning("填写答案失败：%s", str(exc)[:160])
        return False
    if not isinstance(applied, dict) or not applied.get("ok"):
        log.warning("填写答案失败：%s", str((applied or {}).get("error") if isinstance(applied, dict) else applied)[:120])
        return False
    skipped = applied.get("skipped") or []
    if skipped:
        log.warning("有 %d 道题未填入答案（可能为 AI 漏答或暂不支持的题型）。", len(skipped))
    log.info("已填入 %d 道题答案，正在提交并等待评分…", len(applied.get("applied") or []))
    deadline = time.time() + 25.0
    last = state
    while time.time() < deadline:
        _umooc_prompt(page)
        last = _umooc_quiz_state(page)
        now_elements = last.get("elements") or []
        if _umooc_quiz_all_done(now_elements):
            total = sum(float(el.get("total_score") or 0) for el in now_elements)
            user = sum(float(el.get("user_score") or 0) for el in now_elements)
            percent = int(round(100.0 * user / total)) if total > 0 else 100
            log.info("练习页面自动答题完成：得分 %s / %s（%d%%）。", round(user, 1), round(total, 1), percent)
            return True
        pause(page, 0.5)
    log.warning("练习页面已提交，但暂未检测到全部题目完成。")
    return False


def _umooc_close_learning_tab(context, page: Page, args: argparse.Namespace) -> None:
    """所有专题完成：关闭 UA 学习标签页，保留 courseweb 课程页。"""
    try:
        page.close()
    except Exception:
        pass
    remaining = [p for p in context.pages if not p.is_closed()]
    course_pages = [p for p in remaining if "courseweb.ulearning.cn" in (p.url or "")]
    log.info("所有专题学习完成，已关闭学习标签页。")
    if not course_pages:
        return
    target = course_pages[-1]
    try:
        target.bring_to_front()
    except Exception:
        pass
    log.info("课程页保留：%s", target.url)
    log.info("所有学习已完成；课程页可继续查看，关闭课程页或点「停止」结束程序。")
    while not target.is_closed():
        pause(target, 1.0)


def _umooc_player_loop(context, page: Page, args: argparse.Namespace) -> tuple[str, Page]:
    log.info("已进入学习页面，开始检查视频 / 下一页。")
    while True:
        _umooc_prompt(page)
        _umooc_wait_rate_limit(page)
        try:
            apply_zoom_for_url(page, args)
        except Exception:
            pass

        page_text = _umooc_page_text(page)
        quiz_state = _umooc_quiz_state(page)
        quiz_like = bool(quiz_state.get("has_quiz")) or int(quiz_state.get("content_type") or 0) == 7
        practice = quiz_like or ("练习" in page_text and _umooc_video_count(page) <= 0)
        if practice:
            answered = _umooc_answer_quiz(page, args, timeout=12.0 if quiz_like else 3.0)
            if not answered:
                log.warning("练习页面未能自动完成，将尝试跳过本页。")
                _umooc_scroll_bottom(page)
            pause(page, 0.8)
        else:
            videos = _umooc_watch_videos(page, args)
            if videos <= 0:
                log.info("当前页没有视频，滚到页面底部。")
                _umooc_scroll_bottom(page)
                pause(page, max(0.5, min(float(args.non_video_wait), 3.0)))

        _umooc_prompt(page)
        next_text, next_parent = _umooc_find_label(page, ["下一页"])
        if not next_text:
            for _ in range(2):
                pause(page, 1.2)
                next_text, next_parent = _umooc_find_label(page, ["下一页"])
                if next_text:
                    break
        if not next_text:
            log.info("没有找到「下一页」，本专题已结束，请选择下一个学习专题。")
            return "end", page

        known_ids = {id(item) for item in context.pages}
        clicked = _umooc_js_click_text(page, ["下一页"], exact=False)
        if not clicked:
            log.warning("找到了「下一页」但点击失败，请手动点击。")
            pause(page, 2.0)
            continue
        log.info("点击「%s」。", clicked)
        page = _umooc_new_page(context, known_ids, page)
        page = _umooc_skip_quiz_dialogs(context, page, args, known_ids)


def _umooc_wait_player_after_topic(context, page: Page, args: argparse.Namespace,
                                   previous_url: str = "") -> Optional[Page]:
    log.info("请在浏览器里选择学习专题；进入学习页面后会自动开始。")
    last_hint = 0.0
    started = time.time()

    def body_signature() -> str:
        try:
            return str(page.evaluate(
                "() => (document.body ? document.body.innerText : '').slice(0, 1500)"))
        except Exception:
            return ""

    baseline_body = body_signature()
    known_ids = {id(item) for item in context.pages}
    while True:
        page = _umooc_new_page(context, known_ids, page)
        _umooc_prompt(page)
        if _umooc_is_player(page):
            try:
                current_url = page.url
            except Exception:
                current_url = ""
            body_changed = time.time() - started > 4 and body_signature() != baseline_body
            if (not previous_url or current_url != previous_url or
                    _umooc_video_count(page) > 0 or body_changed):
                log.info("已进入学习专题：%s", current_url)
                return page
        now = time.time()
        if now - last_hint > 60:
            last_hint = now
            log.info("仍在等待选择学习专题……")
        pause(page, 1.0)


JS_UMOOC_FIND_COURSE_CARD = r"""
(payload) => {
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  const cards = Array.from(document.querySelectorAll('.course-item'));
  const targetId = norm(payload.id || '');
  const targetName = norm(payload.name || '');
  const targetClass = norm(payload.cls || '');
  let best = null, bestScore = -1;
  for (const card of cards) {
    const cardId = String(card.id || '').replace(/^courseCard/, '');
    let score = 0;
    if (targetId && cardId === targetId) score += 100;
    const titleEl = card.querySelector('.title, .course-name, h3');
    const title = norm(titleEl ? (titleEl.innerText || titleEl.textContent) : '');
    const text = norm(card.innerText || card.textContent || '');
    if (targetName && title === targetName) score += 12;
    else if (targetName && title.indexOf(targetName) !== -1) score += 6;
    else if (targetName && text.indexOf(targetName) !== -1) score += 3;
    if (targetClass && text.indexOf(targetClass) !== -1) score += 5;
    if (score > bestScore) { bestScore = score; best = card; }
  }
  if (!best || bestScore <= 0) return {ok: false, count: cards.length};
  const titleEl = best.querySelector('.title, .course-name, h3');
  const title = norm(titleEl ? (titleEl.innerText || titleEl.textContent) : '');
  try { best.scrollIntoView({block: 'center'}); } catch (e) {}
  best.click();
  return {ok: true, id: String(best.id || '').replace(/^courseCard/, ''), title: title, count: cards.length};
}
"""

JS_UMOOC_UNFINISHED_CHAPTERS = r"""
() => {
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const parseControl = (el) => {
    const t = norm(el.innerText || el.textContent);
    if (!t || t.length > 20) return '';
    if (/^(开始学习|继续学习|去学习|进入学习|学习|开始|继续)$/.test(t)) return t;
    return '';
  };
  const rows = [];
  const seen = new Set();
  const trs = Array.from(document.querySelectorAll('tr[id^="chapterTr"], tr.chapter-item'));
  trs.forEach((tr, idx) => {
    if (!visible(tr)) return;
    const id = String(tr.id || '').replace(/^chapterTr/, '') || ('chapter-' + idx);
    if (seen.has(id)) return;
    seen.add(id);
    const nameEl = tr.querySelector('.tabchapter-name, .chapter-name, .tabchapter');
    let name = nameEl ? norm(nameEl.innerText || nameEl.textContent) : '';
    if (!name) {
      const cell = tr.querySelector('td');
      name = cell ? norm(cell.innerText || cell.textContent) : '';
    }
    let progress = null;
    const pctNodes = Array.from(tr.querySelectorAll('span, div')).map(e => norm(e.innerText || e.textContent));
    for (const t of pctNodes) {
      if (/^\d+(?:\.\d+)?\s*%$/.test(t)) progress = parseFloat(t);
    }
    let control = null;
    for (const el of tr.querySelectorAll('button, a, li, .btn')) {
      const text = parseControl(el);
      if (!text) continue;
      if (!control) control = {text: text, visible: visible(el), dropdown: !!el.closest('.dropdown-menu')};
      if (visible(el) && !el.closest('.dropdown-menu')) { control = {text: text, visible: true, dropdown: false}; break; }
    }
    const unfinished = progress === null ? !!control : progress < 99.5;
    rows.push({
      id: id, name: name, progress: progress, unfinished: unfinished,
      hasControl: !!control, controlText: control ? control.text : '',
      visibleControl: control ? !!control.visible : false,
    });
  });
  if (!rows.length) {
    const items = Array.from(document.querySelectorAll('.chapter-item, .unit-item, [class*="chapter"]')).filter(visible);
    const used = new Set();
    items.forEach((row, idx) => {
      if (row.querySelector('.chapter-item, .unit-item')) return;
      if (used.has(row)) return;
      used.add(row);
      const nameEl = row.querySelector('.chapter-name .text, .chapter-name, .tabchapter-name');
      const name = norm(nameEl ? (nameEl.innerText || nameEl.textContent) : row.innerText).slice(0, 120);
      if (!name) return;
      const rowText = norm(row.innerText || '');
      const m = rowText.match(/进度[^0-9]*?(\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%/);
      const progress = m ? parseFloat(m[1] || m[2]) : null;
      const controls = Array.from(row.querySelectorAll('button, a, li, .btn')).filter(e => parseControl(e));
      const btn = controls.find(e => visible(e)) || controls[0] || null;
      rows.push({
        id: 'item-' + idx, name: name, progress: progress,
        unfinished: progress === null ? !!btn : progress < 99.5,
        hasControl: !!btn, controlText: btn ? norm(btn.innerText) : '',
        visibleControl: btn ? visible(btn) : false,
      });
    });
  }
  return rows;
}
"""

JS_UMOOC_MARK_CHAPTER = r"""
(payload) => {
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  document.querySelectorAll('[data-maomao-study], [data-maomao-study-toggle]').forEach((el) => {
    el.removeAttribute('data-maomao-study');
    el.removeAttribute('data-maomao-study-toggle');
  });
  const targetId = norm(payload.id || '');
  const targetName = norm(payload.name || '');
  let row = null;
  const trs = Array.from(document.querySelectorAll('tr[id^="chapterTr"], tr.chapter-item, .chapter-item'));
  for (const tr of trs) {
    if (!visible(tr)) continue;
    const rid = String(tr.id || '').replace(/^chapterTr/, '');
    if (targetId && rid === targetId) { row = tr; break; }
    const nameEl = tr.querySelector('.tabchapter-name, .chapter-name, .chapter-name .text');
    const nm = norm(nameEl ? (nameEl.innerText || nameEl.textContent) : '');
    if (targetName && nm === targetName) { row = tr; break; }
  }
  if (!row) return {ok: false, error: 'row-not-found'};
  const studyRe = /^(开始学习|继续学习|去学习|进入学习|学习|开始|继续)$/;
  const controls = Array.from(row.querySelectorAll('button, a, li, .btn'));
  const direct = controls.find((el) => visible(el) && !el.closest('.btn-group') &&
      !el.closest('.dropdown-menu') && studyRe.test(norm(el.innerText || el.textContent)));
  if (direct) {
    direct.setAttribute('data-maomao-study', '1');
    try { direct.scrollIntoView({block: 'center'}); } catch (e) {}
    return {ok: true, mode: 'direct', text: norm(direct.innerText || direct.textContent)};
  }
  const toggle = row.querySelector('.btn-group .dropdown-toggle, .dropdown-toggle');
  if (toggle && visible(toggle)) {
    toggle.setAttribute('data-maomao-study-toggle', '1');
    try { toggle.scrollIntoView({block: 'center'}); } catch (e) {}
    return {ok: true, mode: 'dropdown', text: norm(toggle.innerText || toggle.textContent)};
  }
  const hidden = controls.find((el) => /继续学习|开始学习|去学习/.test(norm(el.innerText || el.textContent)));
  if (hidden) {
    hidden.setAttribute('data-maomao-study', '1');
    return {ok: true, mode: 'hidden', text: norm(hidden.innerText || hidden.textContent)};
  }
  return {ok: false, error: 'no-control'};
}
"""

JS_UMOOC_MARK_DROPDOWN_ITEM = r"""
() => {
  const norm = t => (t || '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 2 && r.height > 2 && s.display !== 'none' && s.visibility !== 'hidden';
  };
  document.querySelectorAll('[data-maomao-study]').forEach((el) => el.removeAttribute('data-maomao-study'));
  let toggle = document.querySelector('[data-maomao-study-toggle="1"]');
  const row = toggle ? (toggle.closest('tr') || toggle.closest('.chapter-item')) : null;
  if (!row) return {ok: false, error: 'row-not-found'};
  const menus = Array.from(row.querySelectorAll('.dropdown-menu'));
  let items = [];
  for (const menu of menus) items = items.concat(Array.from(menu.querySelectorAll('li, a, button')));
  if (!items.length) items = Array.from(row.querySelectorAll('li'));
  items = items.filter((el) => el.getAttribute('data-maomao-study-toggle') !== '1');
  const item = items.find((el) => visible(el) && /继续学习|开始学习|去学习/.test(norm(el.innerText || el.textContent))) ||
               items.find((el) => /继续学习|开始学习|去学习/.test(norm(el.innerText || el.textContent)));
  if (!item) return {ok: false, error: 'item-not-found'};
  item.setAttribute('data-maomao-study', '1');
  try { item.scrollIntoView({block: 'center'}); } catch (e) {}
  return {ok: true, text: norm(item.innerText || item.textContent)};
}
"""


def _umooc_hash_param(url: str, key: str) -> str:
    text = str(url or "")
    try:
        if "#" in text:
            text = text.split("#", 1)[1]
        if "?" in text:
            query = text.split("?", 1)[1]
            m = re.search(r"(?:^|&)" + re.escape(key) + r"=([^&]+)", query)
            if m:
                return m.group(1)
    except Exception:
        pass
    return ""


def _umooc_is_textbook_page(page: Page) -> bool:
    try:
        url = page.url or ""
        if "courseweb.ulearning.cn" not in url:
            return False
        if "#/course/textbook" in url:
            return True
        return bool(page.evaluate(
            "() => !!document.querySelector('.textbook-operation-panle, .directory-table, .stu-area-iCourse')"
        ))
    except Exception:
        return False


def _umooc_find_textbook_page(context, current: Page) -> Optional[Page]:
    try:
        pages = [p for p in context.pages if not p.is_closed()]
    except Exception:
        pages = []
    for candidate in reversed(pages):
        if _umooc_is_textbook_page(candidate):
            try:
                candidate.bring_to_front()
            except Exception:
                pass
            return candidate
    return None


def _umooc_wait_textbook_ready(page: Page, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.is_closed():
            return False
        _umooc_prompt(page)
        try:
            info = page.evaluate("""() => ({
              rows: document.querySelectorAll('tr[id^="chapterTr"]').length,
              icourse: !!document.querySelector('.stu-area-iCourse'),
              empty: !!document.querySelector('.seat-wra.empty'),
              loading: !!document.querySelector('.textbook-loading-wrapper .loader'),
              text: (document.body ? document.body.innerText : '').slice(0, 500)
            })""")
        except Exception:
            info = {}
        if not isinstance(info, dict):
            info = {}
        if info.get("rows") or info.get("icourse") or info.get("empty"):
            return True
        pause(page, 0.5)
    return False


def _umooc_scan_chapters(page: Page) -> list[dict]:
    try:
        rows = page.evaluate(JS_UMOOC_UNFINISHED_CHAPTERS) or []
    except Exception:
        rows = []
    return [row for row in rows if isinstance(row, dict) and row.get("name")]


def _umooc_close_learning_tabs(context, keep_page: Page) -> None:
    try:
        pages = list(context.pages)
    except Exception:
        pages = []
    for candidate in pages:
        if candidate is keep_page or candidate.is_closed():
            continue
        try:
            url = candidate.url or ""
        except Exception:
            url = ""
        if "courseweb.ulearning.cn" in url:
            continue
        try:
            candidate.close()
        except Exception:
            pass


def _umooc_mark_chapter_control(page: Page, chapter: dict) -> dict:
    try:
        marked = page.evaluate(JS_UMOOC_MARK_CHAPTER, {
            "id": str(chapter.get("id") or ""),
            "name": str(chapter.get("name") or ""),
        })
    except Exception as exc:
        log.debug("标记专题控件失败：%s", exc)
        return {}
    return marked if isinstance(marked, dict) else {}


def _umooc_click_marked(page: Page, selector: str) -> bool:
    try:
        locator = page.locator(selector).first
        if locator.count() > 0:
            locator.click(timeout=4000)
            return True
    except Exception:
        pass
    try:
        clicked = page.evaluate(
            """(sel) => { const el = document.querySelector(sel); if (!el) return false; el.click(); return true; }""",
            selector,
        )
        return bool(clicked)
    except Exception:
        return False


def _umooc_open_chapter(context, page: Page, chapter: dict) -> Optional[Page]:
    marked = _umooc_mark_chapter_control(page, chapter)
    if not marked.get("ok"):
        log.warning("未找到专题「%s」可点击的学习按钮。", chapter.get("name") or chapter.get("id"))
        return None
    mode = str(marked.get("mode") or "")
    before_ids = {id(item) for item in context.pages}
    before_url = ""
    try:
        before_url = page.url or ""
    except Exception:
        pass
    clicked = False
    if mode == "direct":
        clicked = _umooc_click_marked(page, '[data-maomao-study="1"]')
    elif mode == "dropdown":
        _umooc_click_marked(page, '[data-maomao-study-toggle="1"]')
        pause(page, 0.4)
        try:
            page.evaluate(JS_UMOOC_MARK_DROPDOWN_ITEM)
        except Exception:
            pass
        clicked = _umooc_click_marked(page, '[data-maomao-study="1"]')
        if not clicked:
            clicked = bool(_umooc_js_click_text(page, ["继续学习", "开始学习"], exact=True))
    else:
        clicked = _umooc_click_marked(page, '[data-maomao-study="1"]')
    if not clicked:
        log.warning("点击专题「%s」的学习按钮失败。", chapter.get("name") or chapter.get("id"))
        return None
    log.info("已点击专题「%s」的「%s」。", chapter.get("name") or chapter.get("id"),
             marked.get("text") or "学习")
    deadline = time.time() + 20.0
    while time.time() < deadline:
        for candidate in list(context.pages):
            if candidate.is_closed() or id(candidate) in before_ids:
                continue
            try:
                url = candidate.url or ""
            except Exception:
                url = ""
            if url.startswith("http") and "login" not in url.lower():
                try:
                    candidate.bring_to_front()
                except Exception:
                    pass
                pause(candidate, 0.8)
                return candidate
        try:
            current_url = page.url or ""
        except Exception:
            current_url = ""
        if current_url != before_url and "course/textbook" not in current_url and "login" not in current_url.lower():
            return page
        pause(page, 0.4)
    if _umooc_is_player(page):
        return page
    return None


def _umooc_wait_player_ready(context, page: Page, args: argparse.Namespace,
                             timeout: float = 30.0) -> Optional[Page]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.is_closed():
            try:
                pages = [p for p in context.pages if not p.is_closed()]
            except Exception:
                pages = []
            if not pages:
                return None
            page = pages[-1]
        _umooc_prompt(page)
        if _umooc_is_player(page):
            return page
        try:
            url = page.url or ""
        except Exception:
            url = ""
        if url and "login" in url.lower():
            return None
        pause(page, 0.8)
    return None


def _umooc_auto_chapters(context, page: Page, args: argparse.Namespace) -> Page:
    """自动识别课件页未完成的专题/章节，逐个进入学习，完成后刷新列表继续。"""
    attempted: dict[str, int] = {}
    course_id = _umooc_hash_param(page.url or "", "courseId") or str(getattr(args, "selected_course_id", "") or "")
    for _round in range(1, 81):
        if page.is_closed():
            break
        _umooc_wait_textbook_ready(page, 20.0)
        pause(page, 0.8)
        chapters = _umooc_scan_chapters(page)
        unfinished = [c for c in chapters if c.get("unfinished")]
        log.info("课件页共检测到 %d 个专题/章节，未完成 %d 个。", len(chapters), len(unfinished))
        if not chapters:
            log.info("未找到可识别的专题/章节列表。")
            break
        candidates = []
        for chapter in unfinished:
            key = f"{chapter.get('id')}|{chapter.get('progress')}"
            if attempted.get(key, 0) >= 1:
                continue
            candidates.append((chapter, key))
        if not candidates:
            if unfinished:
                log.info("剩余未完成专题暂时无法进入或进度未变化，停止自动进入。")
            else:
                log.info("所有专题/章节均已完成。")
            break
        chapter, key = candidates[0]
        attempted[key] = attempted.get(key, 0) + 1
        progress = chapter.get("progress")
        progress_text = "进度未知" if progress is None else f"进度 {progress}%"
        log.info("检测到未完成专题：%s（%s）", chapter.get("name") or chapter.get("id"), progress_text)
        opened = _umooc_open_chapter(context, page, chapter)
        if opened is None:
            log.warning("未能进入专题「%s」，跳过。", chapter.get("name") or chapter.get("id"))
            _umooc_close_learning_tabs(context, page)
            continue
        learn_page = opened
        active = _umooc_wait_player_ready(context, learn_page, args, timeout=30.0)
        if active is None:
            log.warning("专题「%s」未检测到学习内容，跳过。", chapter.get("name") or chapter.get("id"))
            _umooc_close_learning_tabs(context, page)
            continue
        learn_page = active
        log.info("已进入学习专题：%s", chapter.get("name") or chapter.get("id"))
        _result, learn_page = _umooc_player_loop(context, learn_page, args)
        log.info("专题「%s」学习结束，返回课件列表继续检查。", chapter.get("name") or chapter.get("id"))
        _umooc_close_learning_tabs(context, page)
        if not page.is_closed():
            try:
                page.bring_to_front()
            except Exception:
                pass
            try:
                page.reload(wait_until="domcontentloaded", timeout=60000)
            except Exception as exc:
                log.debug("刷新课件页失败：%s", exc)
            pause(page, 1.5)
            if not _umooc_is_textbook_page(page):
                cid = _umooc_hash_param(page.url or "", "courseId") or course_id
                if cid:
                    try:
                        page.goto(UMOOC_TEXTBOOK_URL + quote(str(cid)),
                                  wait_until="domcontentloaded", timeout=60000)
                    except Exception:
                        pass
    return page


def _umooc_finish_on_course_page(context, page: Optional[Page], args: argparse.Namespace) -> None:
    if page is not None:
        _umooc_close_learning_tabs(context, page)
    log.info("所有专题学习完成，已关闭学习标签页。")
    if page is None or page.is_closed():
        return
    try:
        page.bring_to_front()
    except Exception:
        pass
    log.info("课程页保留：%s", page.url)
    log.info("所有学习已完成；课程页可继续查看，关闭课程页或点「停止」结束程序。")
    stop_file = getattr(args, "stop_file", None)
    while not page.is_closed():
        if stop_file:
            try:
                if Path(stop_file).is_file():
                    break
            except Exception:
                pass
        pause(page, 1.0)


def _umooc_enter_selected_course(context, page: Page, args: argparse.Namespace) -> Optional[Page]:
    cid = str(getattr(args, "selected_course_id", "") or "").strip()
    name = str(getattr(args, "selected_course", "") or "").strip()
    cls = str(getattr(args, "selected_course_class", "") or "").strip()
    if not cid and not name:
        return None
    log.info("准备进入已选优学院课程：%s%s", name or cid, f"（{cls}）" if cls else "")
    try:
        if "courseweb.ulearning.cn" not in (page.url or ""):
            page.goto(UMOOC_COURSE_LIST_URL, wait_until="domcontentloaded", timeout=60000)
        payload = {"id": cid, "name": name, "cls": cls}
        result = None
        clicked = False
        deadline = time.time() + 20.0
        while time.time() < deadline:
            if page.is_closed():
                break
            _umooc_prompt(page)
            try:
                result = page.evaluate(JS_UMOOC_FIND_COURSE_CARD, payload)
            except Exception:
                result = None
            if isinstance(result, dict) and result.get("ok"):
                clicked = True
                break
            if _umooc_is_textbook_page(page) or _umooc_is_course_page(page):
                return page
            pause(page, 0.5)
        if not clicked:
            log.warning("课程列表未找到「%s」，尝试直接打开课件页…", name or cid)
            if cid:
                try:
                    page.goto(UMOOC_TEXTBOOK_URL + quote(cid), wait_until="domcontentloaded", timeout=60000)
                    return page
                except Exception as exc:
                    log.debug("直接打开课件页失败：%s", exc)
            return None
        log.info("已点击课程「%s」。", result.get("title") or name or cid)
        deadline = time.time() + 18.0
        while time.time() < deadline:
            if page.is_closed():
                break
            _umooc_prompt(page)
            try:
                state = page.evaluate("""() => ({
                  url: location.href,
                  ready: !!document.querySelector('.course-nav, .course-nav-menu, .course-page, .textbook-operation-panle, .directory-table, .course-content-area'),
                  text: (document.body ? document.body.innerText : '').slice(0, 400)
                })""")
            except Exception:
                state = {}
            if isinstance(state, dict) and (state.get("ready") or "courseId=" in str(state.get("url") or "")):
                pause(page, 0.8)
                return page
            pause(page, 0.5)
        return page
    except Exception as exc:
        log.warning("自动进入已选优学院课程失败：%s", exc)
        return None


def _umooc_run(args: argparse.Namespace) -> int:
    extension_dirs = resolve_extensions(args)
    args.zoom_rules = load_zoom_rules(getattr(args, "zoom_rules_file", None))
    args.ai_cfg = _umooc_ai_config(args)
    with sync_playwright() as playwright:
        context = launch_context(playwright, args, extension_dirs)
        try:
            pages = context.pages
            page = pages[0] if pages else context.new_page()
            try:
                def _accept_dialog(dialog):
                    try:
                        dialog.accept()
                    except Exception:
                        pass
                page.on("dialog", _accept_dialog)
                context.on("page", lambda new_page: new_page.on("dialog", _accept_dialog))
            except Exception:
                pass
            if not _umooc_login(page, args):
                return 2

            selected_id = str(getattr(args, "selected_course_id", "") or "").strip()
            selected_name = str(getattr(args, "selected_course", "") or "").strip()
            if selected_id or selected_name:
                entered = _umooc_enter_selected_course(context, page, args)
                if entered is not None:
                    page = entered
                    log.info("已进入已选课程，准备打开「课件」。")
                else:
                    log.warning("未能自动进入已选课程，请在浏览器中手动选择课程。")
            else:
                log.info("请在浏览器里选择课程；进入课程后程序会自动打开「课件」并学习未完成专题。")

            prepared_course_page = False
            textbook_page: Optional[Page] = None
            learning_page: Optional[Page] = None
            known_ids = {id(item) for item in context.pages}
            while True:
                page = _umooc_new_page(context, known_ids, page)
                _umooc_prompt(page)
                if _umooc_is_course_page(page):
                    log.info("已进入 ua.ulearning.cn 学习页：%s", page.url)
                    learning_page = page
                    break
                found_textbook = _umooc_find_textbook_page(context, page)
                if found_textbook is not None:
                    textbook_page = found_textbook
                    log.info("已打开课件章节页：%s", found_textbook.url)
                    break
                courseware_text, _courseware_parent = _umooc_find_label(page, ["课件"])
                if courseware_text and not prepared_course_page:
                    log.info("检测到课程页，等待 2 秒加载，并检查「我知道了」提示…")
                    pause(page, 2.0)
                    page = _umooc_new_page(context, known_ids, page)
                    _umooc_prompt(page)
                    prepared_course_page = True
                    log.info("课程页加载完成，准备进入「课件」。")
                    continue
                if prepared_course_page:
                    clicked = _umooc_js_click_text(page, ["课件"], exact=True)
                    if not clicked:
                        clicked = _umooc_js_click_text(page, ["课件"], exact=False)
                    if clicked:
                        log.info("已点击「课件」，等待章节列表加载…")
                        pause(page, 1.5)
                        deadline = time.time() + 15.0
                        while time.time() < deadline:
                            page = _umooc_new_page(context, known_ids, page)
                            _umooc_prompt(page)
                            found = _umooc_find_textbook_page(context, page)
                            if found is not None:
                                textbook_page = found
                                break
                            pause(page, 0.5)
                        if textbook_page is not None:
                            break
                        prepared_course_page = False
                _umooc_prompt(page)
                pause(page, 1.0)

            if learning_page is not None:
                # 手动直接进入学习页时沿用单专题流程
                page = learning_page
                log.info("已进入学习专题标签页：%s", page.url)
                while True:
                    page = _umooc_wait_player_after_topic(
                        context, page, args,
                        previous_url=page.url if page else "") or page
                    result, page = _umooc_player_loop(context, page, args)
                    if result == "end":
                        log.info("所有专题学习完成，准备关闭 UA 学习标签页。")
                        _umooc_close_learning_tab(context, page, args)
                        return 0
            else:
                page = textbook_page
                if page is not None:
                    log.info("开始自动识别未完成专题/章节…")
                    page = _umooc_auto_chapters(context, page, args)
                _umooc_finish_on_course_page(context, page, args)
                return 0
        finally:
            try:
                context.close()
            except Exception:
                pass
    return 0


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="智慧职教课件自动下一节 + SpeedPilot 倍速：视频播完点下一节，非视频等待后点下一节。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--url", default=DEFAULT_URL,
                        help="起始网址；智慧职教默认首页，优学院为登录页")
    parser.add_argument("--platform", choices=["zjy", "umooc", "unipus"], default="zjy",
                        help="运行平台：zjy=智慧职教，umooc=优学院，unipus=U校园（旧版）")
    parser.add_argument("--credentials-file", default=None,
                        help="账号密码 JSON 文件（优学院 / U校园，由 GUI 保存）")
    parser.add_argument("--ai-extensions-dir", default=None,
                        help="AI 扩展目录（U校园自动答题读取模型与 API Key）")
    parser.add_argument("--ai-extension-id", default="",
                        help="指定使用的 AI 扩展 ID；留空自动选择第一个完整配置")
    parser.add_argument("--ai-web-profile-dir", default=None,
                        help="免费网页版模型的浏览器登录态目录（U校园使用）")
    parser.add_argument("--tts-config-file", default=None,
                        help="语音合成配置文件（U校园语音题使用）")
    parser.add_argument("--max-steps", type=int, default=200,
                        help="U校园自动答题最多处理的教程步骤数")
    parser.add_argument("--profile", default=str(base / ".browser-profile"),
                        help="浏览器用户数据目录，用于保存登录状态")
    parser.add_argument("--session-cookies-file", default=None,
                        help="登录助手导出的 Cookie JSON，启动浏览器时注入")
    parser.add_argument("--browser", default="msedge", choices=["msedge", "chrome", "chromium"],
                        help="使用本机 Edge / Chrome，或 Playwright 自带 Chromium")
    parser.add_argument("--headless", action="store_true", help="无界面运行（首次登录不要用）")
    parser.add_argument("--rate", type=float, default=3.65,
                        help="视频播放倍速；同时写入 SpeedPilot 的全局倍速")
    parser.add_argument("--extension-dir", action="append", default=[],
                        help="要加载的扩展目录（含 manifest.json），可重复指定")
    parser.add_argument("--extension-zip", default=None,
                        help="从 SpeedPilot 的 zip 安装扩展（默认使用内置扩展时可不填）")
    parser.add_argument("--no-extension", action="store_true",
                        help="不加载 SpeedPilot 扩展，只由脚本设置视频倍速")
    parser.add_argument("--poll", type=float, default=1.0, help="视频状态轮询间隔（秒）")
    parser.add_argument("--progress-every", type=float, default=30.0,
                        help="视频进度日志间隔（秒）")
    parser.add_argument("--non-video-wait", type=float, default=3.0,
                        help="非视频课件加载等待时间（秒），之后点击下一节")
    parser.add_argument("--page-flip", dest="page_flip", action="store_true", default=True,
                        help="文档/PPT 先自动点「下一页」翻到最后一页（默认开启）")
    parser.add_argument("--no-page-flip", dest="page_flip", action="store_false",
                        help="关闭文档自动翻页")
    parser.add_argument("--max-page-flips", type=int, default=300,
                        help="单个文档最多翻页次数")
    parser.add_argument("--page-flip-wait", type=float, default=5.0,
                        help="每次翻页等待页码变化的最长时间（秒）")
    parser.add_argument("--video-grace", type=float, default=5.0,
                        help="新课件里等待视频出现的秒数；超过则视为非视频")
    parser.add_argument("--post-video-delay", type=float, default=2.0,
                        help="视频结束后延迟多少秒再点击")
    parser.add_argument("--settle", type=float, default=2.0,
                        help="课件切换完成后静置等待（秒）")
    parser.add_argument("--change-timeout", type=float, default=20.0,
                        help="点击后等待页面切换的超时（秒）")
    parser.add_argument("--click-retries", type=int, default=3, help="点击无反应时的重试次数")
    parser.add_argument("--max-watch-hours", type=float, default=6.0,
                        help="单个视频最多等待多少小时")
    parser.add_argument("--next-selector", action="append", default=[],
                        metavar="CSS",
                        help="自定义「下一节」控件的 CSS 选择器，可重复指定以适配改版页面")
    parser.add_argument("--scroll-search", dest="scroll_search", action="store_true",
                        default=True,
                        help="找不到「下一个课件」时滚动页面查找（默认开启）")
    parser.add_argument("--no-scroll-search", dest="scroll_search", action="store_false",
                        help="关闭滚动查找")
    parser.add_argument("--zoom", type=float, default=0.33,
                        help="未匹配任何网址规则时的默认缩放（0.1–2.0）")
    parser.add_argument("--zoom-rules-file", default=None,
                        help="网址缩放规则 JSON：按顺序匹配 URL 包含文字")
    parser.add_argument("--course-index-url", default=COURSE_INDEX_URL,
                        help="当前章节学完后返回的课程首页网址")
    parser.add_argument("--selected-course", default="",
                        help="GUI 已选择的课程名称；启动后自动进入该课程")
    parser.add_argument("--selected-course-class", default="",
                        help="GUI 已选课程的班级，用于区分同名课程")
    parser.add_argument("--selected-course-id", default="",
                        help="GUI 已选课程的 courseInfoId，用于校验进入的课程")
    parser.add_argument("--end-confirm-wait", type=float, default=2.0,
                        help="识别到「暂无」后再确认等待的秒数，避免误判")
    parser.add_argument("--finish-on-end", action="store_true",
                        help="识别到最后一个课件后直接结束（离线测试用，正常不要加）")
    parser.add_argument("--no-auto-module", action="store_true",
                        help="学习完回到课程首页时，不自动进入下一个未完成模块（只等待手动选择）")
    parser.add_argument("--no-notify", action="store_true",
                        help="不播放提示音、不弹出系统消息框（优学院登录失败等提醒）")
    parser.add_argument("--module-file", default=None,
                        help="课程模块名称文件：一行一个，按顺序切换")
    parser.add_argument("--module", action="append", default=[],
                        help="课程模块名称，可重复指定；和 --module-file 会合并")
    parser.add_argument("--keep-open", action="store_true",
                        help="全部完成后保持浏览器打开")
    parser.add_argument("--log-file", default=str(base / "auto_next.log"),
                        help="日志文件；传空字符串可关闭")
    parser.add_argument("--stop-file", default=None,
                        help="内部使用：出现该文件时停止（GUI 子进程用）")
    parser.add_argument("--verbose", action="store_true", help="输出调试日志")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    setup_logging(args.verbose, Path(args.log_file) if args.log_file else None)
    platform = getattr(args, "platform", "zjy")
    if platform == "umooc":
        log.info("优学院自动学习启动（浏览器：%s）", args.browser)
    elif platform == "unipus":
        log.info("U校园自动答题启动（浏览器：%s）", args.browser)
    else:
        log.info("智慧职教自动下一节启动（浏览器：%s）", args.browser)
    stop_flag = FileStopFlag(args.stop_file) if getattr(args, "stop_file", None) else None
    return run(args, stop_flag)


if __name__ == "__main__":
    sys.exit(main())
