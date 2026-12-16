// ── 遊戲常數 ─────────────────────────────────────────────
const HOVER_TIME   = 1.5;
let   TOTAL_Q      = 10;
const Q_TIME_LIMIT = 15.0;

// ── DOM 工具函式 ──────────────────────────────────────────
const $ = id => document.getElementById(id);
const show = el => { if (el) el.style.display = ''; };
const hide = el => { if (el) el.style.display = 'none'; };

// ── 題型選擇狀態（zhuyin / typo / application / compose） ─
let selectedType = 'zhuyin';

// ── 遊戲層顯示切換 ────────────────────────────────────────
const showGame    = () => { $('game-layer').style.visibility = 'visible'; $('game-layer').style.pointerEvents = 'auto'; };
const hideGame    = () => { $('game-layer').style.visibility = 'hidden';  $('game-layer').style.pointerEvents = 'none'; };
const showCompose = () => { $('compose-layer').style.visibility = 'visible'; $('compose-layer').style.pointerEvents = 'auto'; };
const hideCompose = () => {
  $('compose-layer').style.visibility = 'hidden';
  $('compose-layer').style.pointerEvents = 'none';
  $('compose-drag').style.display = 'none';
  $('compose-done-wrap').style.visibility = 'hidden';
};
