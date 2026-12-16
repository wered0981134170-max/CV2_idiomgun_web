// ═══════════════════════════════════════════════════════════
// 成就：讀取（GET /achievements）、側欄畫面、「獲得新成就」提示
// 條件在後端 sql/005 判斷；收集獎勵圖片放 static/achievements/<n>_accomplishment.jpg
// ═══════════════════════════════════════════════════════════
const Achievements = (() => {

  const esc = s => String(s ?? '').replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  let cache = null;

  async function load() {
    try {
      const res = await fetch('/achievements');
      if (res.status === 401) return (cache = { locked: true });
      const data = await res.json();
      cache = data.ok ? data : { error: data.error || '成就暫時讀不到' };
    } catch (e) {
      cache = { error: '成就暫時讀不到' };
    }
    return cache;
  }

  // 圖片讀不到時改顯示獎盃
  const IMG_FALLBACK = "this.replaceWith(Object.assign(document.createElement('span'),{className:'ach-img-fb',textContent:'🏆'}))";

  function html(data) {
    if (!data) return '<div class="adv-card adv-sub">成就載入中...</div>';
    if (data.locked) return '<div class="adv-card adv-sub">確認身分後就能收集成就</div>';
    if (data.error)  return `<div class="adv-card adv-sub">${esc(data.error)}</div>`;

    const done = data.general.filter(a => a.unlocked).length;
    const general = data.general.map(a => {
      const bar = a.goal ? `<div class="adv-bar"><i style="width:${a.value / a.goal * 100}%"></i></div>` : '';
      return `<div class="ach-item ${a.unlocked ? 'done' : ''}" title="${esc(a.desc)}">
        <div class="ach-name">${a.unlocked ? '🏅' : '🔒'} ${esc(a.name)}</div>
        <div class="ach-desc">${esc(a.desc)}${a.goal && !a.unlocked ? `　${a.value}/${a.goal}` : ''}</div>
        ${a.unlocked ? '' : bar}
      </div>`;
    }).join('');
    const collection = data.collection.map(a => `
      <div class="ach-reward ${a.unlocked ? 'done' : ''}" title="${esc(a.name)}：${esc(a.desc)}">
        <div class="ach-img"><img src="${esc(a.image)}" alt="${esc(a.name)}" onerror="${IMG_FALLBACK}"></div>
        <div class="ach-rname">${esc(a.name)}</div>
        <div class="ach-desc">${a.goal} 種</div>
      </div>`).join('');

    return `
      <div class="adv-card">
        <div class="adv-ach-t">🎖 收集獎勵 <span class="adv-sub">${done}/${data.general.length}</span></div>
        <div class="ach-rewards">${collection}</div>
      </div>
      <div class="adv-card">
        <div class="adv-ach-t">🏆 成就</div>
        <div class="ach-list">${general}</div>
      </div>`;
  }

  // ── 新成就提示（右上角，依序跳出） ──────────────────────
  const queue = [];
  let showing = false;

  function toast(list) {
    if (!Array.isArray(list) || !list.length) return;
    queue.push(...list);
    if (!showing) next();
  }

  function next() {
    const a = queue.shift();
    if (!a) { showing = false; return; }
    showing = true;
    const el = document.createElement('div');
    el.className = 'ach-toast';
    el.innerHTML = `<div class="ach-toast-t">🎉 獲得新成就</div><div class="ach-toast-n">${esc(a.name)}</div>`;
    document.body.appendChild(el);
    requestAnimationFrame(() => el.classList.add('on'));
    setTimeout(() => {
      el.classList.remove('on');
      setTimeout(() => { el.remove(); next(); }, 300);
    }, 2500);
  }

  return { load, html, toast, get: () => cache };
})();
