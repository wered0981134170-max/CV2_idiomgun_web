// ═══════════════════════════════════════════════════════════
// 互動式學習卡（答錯／超時）：準心「指著停一下」把解析看過一遍
//
//   每個要看的東西都是一個「熱點」（虛線框）：準心停在上面 HOLD_MS 就完成
//     - 對照（正確 vs 你選的）：完成後該邊高光
//     - 答案格（注音、錯字、例句空格、成語字卡）：完成後才出現答案
//   全部熱點完成 → game.js 才顯示「停留 1.5 秒到下一題」
//
// 用法：LearnCard.start(d, rootEl) → 每幀 LearnCard.update(gs)
//       回傳 { done, left, prog }（prog = 目前指著的熱點進度 0~1，給準心圓環用）
//       LearnCard.stop()
// ═══════════════════════════════════════════════════════════
const LearnCard = (() => {

  const HOLD_MS  = 1000;    // 對照兩邊、解釋列：各停 1 秒才高光
  const SHOW_MS  = 1000;    // 答案格：停 1 秒才出現答案
  const PAD      = 14;      // 熱點判定範圍往外放寬（px），手會抖
  const LINE_MAX = 18;      // 應用題例句超過 18 字就在標點斷行
  const TONES    = 'ˊˇˋ˙';
  const PUNCT    = '，。！？；：、,.!?;:';

  let spots = [];
  let lastT = 0;

  const esc = s => String(s ?? '').replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function h(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  // ── 熱點 ─────────────────────────────────────────────────
  function spot(el, { ms = HOLD_MS, onDone = null } = {}) {
    el.classList.add('hs');
    const bar = h('i', 'hs-bar');
    el.append(bar);
    const s = { el, ms, acc: 0, done: false,
      tick(dt, on) {
        if (s.done) return;
        s.acc = on ? s.acc + dt : 0;                 // 離開就重來
        el.classList.toggle('hs-hover', on);
        bar.style.width = Math.min(1, s.acc / ms) * 100 + '%';
        if (s.acc >= ms) {
          s.done = true;
          el.classList.remove('hs-hover');
          el.classList.add('hs-done');
          if (onDone) onDone(el);
        }
      },
    };
    spots.push(s);
    return s;
  }

  function flash(el) { el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); }

  // ── 注音比對：差在哪個符號 ─────────────────────────────────
  function zyDiff(a, b) {
    const A = [...a], B = [...b];
    const dp = Array.from({ length: A.length + 1 }, () => Array(B.length + 1).fill(0));
    for (let i = A.length - 1; i >= 0; i--)
      for (let j = B.length - 1; j >= 0; j--)
        dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    const mA = A.map(() => true), mB = B.map(() => true);
    for (let i = 0, j = 0; i < A.length && j < B.length;) {
      if (A[i] === B[j]) { mA[i] = mB[j] = false; i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) i++;
      else j++;
    }
    const strip = s => [...s].filter(c => !TONES.includes(c)).join('');
    return { A, B, mA, mB, toneOnly: a !== b && strip(a) === strip(b) };
  }

  const zyHtml = (chars, mask) =>
    `<span class="zy-syms">${chars.map((c, i) => `<span class="${mask[i] ? 'diff' : ''}">${esc(c)}</span>`).join('')}</span>`;

  // 對照：正確（左） vs 你選的（右），兩邊各停 1 秒後高光
  function pair(root, leftHtml, rightHtml, note = '') {
    const box = h('div', 'lc-pair');
    const L = h('div', 'pair-side ok',  leftHtml);
    const R = h('div', 'pair-side bad', rightHtml);
    box.append(L, R);
    root.append(box);
    const noteEl = note ? h('div', 'pair-note', note) : null;
    if (noteEl) root.append(noteEl);
    const both = () => { if (noteEl && L.classList.contains('hs-done') && R.classList.contains('hs-done')) noteEl.classList.add('on'); };
    spot(L, { onDone: both });
    spot(R, { onDone: both });
  }

  // 成語逐字一排，第 at 個字做成答案格
  function wordRow(root, chars, at, cellHtml) {
    const row = h('div', 'lc-word');
    chars.forEach((ch, i) => {
      if (i === at) {
        const cell = h('div', 'lc-cell target', cellHtml(ch));
        row.append(cell);
        spot(cell, { ms: SHOW_MS, onDone: el => el.classList.add('revealed') });
      } else {
        row.append(h('div', 'lc-cell', `<div class="lc-ch">${esc(ch)}</div>`));
      }
    });
    root.append(row);
  }

  // ── 一、注音題 ───────────────────────────────────────────
  function buildZhuyin(d, root) {
    const t     = d.teaching || {};
    const chars = [...(d.idiom || '')];
    const at    = d.targetIndex;
    const zy    = (chars[at] && t.zhuyin_answer && t.zhuyin_answer[chars[at]]) || d.correct_str;

    if (d.chosen && d.chosen !== zy) {
      const df = zyDiff(zy, d.chosen);
      pair(root,
        `<div class="pair-big">${zyHtml(df.A, df.mA)}</div><div class="pair-tag">正確的 ○</div>`,
        `<div class="pair-big">${zyHtml(df.B, df.mB)}</div><div class="pair-tag">你選的 👈</div>`,
        df.toneOnly ? '差在聲調' : '');
    }
    wordRow(root, chars, at, ch =>
      `<div class="lc-ch">${esc(ch)}</div><div class="zy-slot"><span>${esc(zy)}</span></div>`);
  }

  // ── 四、錯字題 ───────────────────────────────────────────
  function buildTypo(d, root) {
    const t     = d.teaching || {};
    const chars = [...(d.idiom || '')];
    const okCh  = d.correct_str;
    const badCh = d.wrongChar;

    if (badCh && badCh !== okCh) {
      const okWord  = (t.typos_answer && t.typos_answer[okCh]) || '';
      const badWord = (t.options_notes && t.options_notes[badCh]) || '';
      pair(root,
        `<div class="pair-big">${esc(okCh)}</div><div class="pair-word">${esc(okWord)}</div><div class="pair-tag">正確 ○</div>`,
        `<div class="pair-big">${esc(badCh)}</div><div class="pair-word">${esc(badWord)}</div><div class="pair-tag">你選的 👈</div>`);
    }
    wordRow(root, chars, chars.indexOf(okCh), ch =>
      `<div class="lc-ch blank"><span class="drop">${esc(ch)}</span></div>`);
  }

  // ── 五、應用題 ───────────────────────────────────────────
  function sentenceLines(example) {
    const toks = [];
    example.split(/(_+)/).forEach(p => {
      if (!p) return;
      if (/^_+$/.test(p)) toks.push({ blank: true });
      else [...p].forEach(ch => toks.push({ ch }));
    });
    const len = ts => ts.reduce((n, tk) => n + (tk.blank ? 4 : 1), 0);
    if (len(toks) <= LINE_MAX) return [toks];

    const clauses = [];
    let cur = [];
    toks.forEach(tk => {
      cur.push(tk);
      if (tk.ch && PUNCT.includes(tk.ch)) { clauses.push(cur); cur = []; }
    });
    if (cur.length) clauses.push(cur);

    const lines = [];
    let line = [];
    clauses.forEach(cl => {
      if (line.length && len(line) + len(cl) > LINE_MAX) { lines.push(line); line = []; }
      line = line.concat(cl);
    });
    if (line.length) lines.push(line);
    return lines;
  }

  function noteFromArr(arr, key) {
    if (!Array.isArray(arr) || !key) return null;
    for (const o of arr) if (o && Object.prototype.hasOwnProperty.call(o, key)) return o[key];
    return null;
  }

  function buildApplication(d, root) {
    const t       = d.teaching || {};
    const correct = d.correct_str;
    const chosen  = d.chosen && d.chosen !== correct ? d.chosen : null;

    // 解釋：只有「正確」和「你選的」要停 1 秒；超時沒作答就只有「正確」
    const opts  = (d.options && d.options.length) ? d.options : [correct];
    const order = [correct, ...(chosen ? [chosen] : []), ...opts.filter(o => o !== correct && o !== chosen)];
    const list  = h('div', 'note-list lc-notes');
    order.forEach(opt => {
      const isOk  = opt === correct, isBad = opt === chosen;
      const def   = isOk ? (noteFromArr(t.application_answers, opt) || t.plain || d.meaning || '')
                         : (noteFromArr(t.application_notes, opt) || '');
      const kind  = isOk ? 'correct' : isBad ? 'wrong' : 'other dim';
      const tag   = isOk ? '✓ 正確' : isBad ? '✕ 你選的' : '其他';
      const row   = h('div', `note-row ${kind}`,
        `<span class="note-tag">${tag}</span><span class="note-char">${esc(opt)}</span>` +
        `<span class="note-def">${esc(def)}</span>` + ((isOk || isBad) ? '<span class="note-check">✓</span>' : ''));
      list.append(row);
      if (isOk || isBad) spot(row);
    });
    root.append(list);

    // 例句：空格停 1 秒，成語才落進去
    if (t.example) {
      const box = h('div', 'lc-sentence');
      sentenceLines(t.example).forEach(line => {
        const p = h('div', 'lc-line');
        line.forEach(tk => {
          if (tk.blank) {
            const b = h('span', 'lc-blank', `<span class="q">＿＿＿＿</span><span class="drop">${esc(correct)}</span>`);
            p.append(b);
            spot(b, { ms: SHOW_MS, onDone: el => el.classList.add('revealed') });
          } else {
            p.append(document.createTextNode(tk.ch));
          }
        });
        box.append(p);
      });
      root.append(box);
    }
  }

  // ── 六、成語題 ───────────────────────────────────────────
  function buildCompose(d, root) {
    const t      = d.teaching || {};
    const answer = d.correct_str || '';
    const chosen = d.chosen || '';
    const bd     = t.breakdown || [];

    // 放對位置的字直接顯示字義；只有拼錯位置的字要停留才翻開
    const row = h('div', 'lc-cards');
    [...(d.idiom || '')].forEach((ch, i) => {
      const wrongAt = chosen ? chosen[i] !== answer[i] : true;   // 沒有作答紀錄就全部當成要看
      const def     = (bd[i] && bd[i].meaning) || '—';
      const card = h('div', 'cc-card' + (wrongAt ? ' wrongpos' : ' open'),
        `<div class="cc-char">${esc(ch)}</div>
         <div class="cc-def"><span class="q">？</span><span class="a">${esc(def)}</span></div>`);
      row.append(card);
      if (!wrongAt) return;
      spot(card, { ms: SHOW_MS, onDone: el => {
        el.classList.add('open');
        if (el.classList.contains('wrongpos')) flash(el);    // 拼錯位置的卡翻開時多閃一下
      } });
    });
    root.append(row);
  }

  // ── 對外 API ─────────────────────────────────────────────
  function start(d, root) {
    stop();
    root.innerHTML = '';
    if      (d.qType === 'zhuyin')      buildZhuyin(d, root);
    else if (d.qType === 'wrong')       buildTypo(d, root);
    else if (d.qType === 'application') buildApplication(d, root);
    else                                buildCompose(d, root);
    lastT = performance.now();
  }

  function update(gs) {
    const now = performance.now();
    const dt  = Math.min(now - lastT, 100);    // 卡頓時不要一次灌太多停留時間
    lastT = now;

    // 準心指著哪一個熱點（只算還沒完成的）
    let hit = null;
    if (gs.thumbActive) {
      hit = spots.find(s => {
        if (s.done) return false;
        const r = s.el.getBoundingClientRect();
        return gs.x > r.left - PAD && gs.x < r.right + PAD && gs.y > r.top - PAD && gs.y < r.bottom + PAD;
      }) || null;
    }
    spots.forEach(s => s.tick(dt, s === hit));

    const left = spots.filter(s => !s.done).length;
    return { done: left === 0, left, prog: hit && !hit.done ? hit.acc / hit.ms : 0 };
  }

  function stop() { spots = []; }

  return { start, update, stop, _zyDiff: zyDiff, _sentenceLines: sentenceLines };
})();
