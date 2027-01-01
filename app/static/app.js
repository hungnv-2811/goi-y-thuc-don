"use strict";
// ================================================================ nền tảng
const LS = { get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }, del(k) { try { localStorage.removeItem(k); } catch (e) {} } };
const vnd = n => n == null ? "–" : R(n / 100) * 100 >= 0 ? (R(n / 100) * 100).toLocaleString("vi-VN") + " đ" : "–";
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const today = () => iso(new Date()), day = s => new Date(s + "T00:00:00"), plus = (s, n) => { const d = day(s); d.setDate(d.getDate() + n); return iso(d); };
const WD = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"], WDL = ["Chủ nhật", "Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy"];
const dayName = s => s === today() ? "Hôm nay" : s === plus(today(), 1) ? "Ngày mai" : s === plus(today(), -1) ? "Hôm qua" : `${WDL[day(s).getDay()]} ${day(s).getDate()}/${day(s).getMonth() + 1}`;
const MEAL = { sang: "bữa sáng", phu_sang: "phụ sáng", trua: "bữa trưa", phu_chieu: "phụ chiều", toi: "bữa tối", phu: "bữa phụ", phu_toi: "phụ tối" };
const I = { tick: '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>', heart: '<svg viewBox="0 0 24 24"><path d="M12 20S4 15 4 9.3A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 8 2.3C20 15 12 20 12 20z"/></svg>',
  swap: '<svg viewBox="0 0 24 24"><path d="M4 8h14l-3.5-3.5M20 16H6l3.5 3.5"/></svg>' };
let META, ME, DAYS = {}, SEL = today(), SHOP = { scope: "day" }, VIEW = LS.get("view") || "day";
const bare = s => s.replace(/ \(.*\)$/, "");

async function api(path, body, method) {
  const go = () => fetch(path, { method: method || (body ? "POST" : "GET"), headers: { ...(LS.get("token") ? { Authorization: "Bearer " + LS.get("token") } : {}), ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
  let r; try { r = await go(); } catch (e) { throw new Error("Không kết nối được máy chủ. Hãy kiểm tra mạng rồi thử lại."); }
  if (r.ok) return r.json();
  let m = await r.text(); try { const d = JSON.parse(m).detail; m = typeof d === "string" ? d : "Có ô điền chưa hợp lệ, hãy xem lại các con số."; } catch (e) { m = "Máy chủ gặp lỗi, hãy thử lại."; }
  if ((r.status === 401 || r.status === 403) && !path.startsWith("/api/auth/")) {   // 403: phiên dùng thử của bản trước, giữ mã để nhận lại dữ liệu
    const had = LS.get("token"); if (r.status === 401) LS.del("token");
    r.headers.get("X-Reason") === "temp" ? newPassword() : gate(r.status === 403 ? "register" : "login", r.status === 403 ? m : had ? "Phiên đăng nhập đã hết hạn, bạn đăng nhập lại nhé." : ""); throw Object.assign(new Error(m), { gate: true }); }
  throw new Error(m);
}
let tT; function toast(text, act, fn) { const t = $("toast"); t.innerHTML = `<span>${esc(text)}</span>` + (act ? `<button>${esc(act)}</button>` : ""); if (act) t.querySelector("button").onclick = () => { t.classList.remove("on"); fn(); }; t.classList.add("on"); clearTimeout(tT); tT = setTimeout(() => t.classList.remove("on"), act ? 7000 : 4200); }
async function run(fn) { if (document.body.classList.contains("busy")) return; document.body.classList.add("busy"); try { return await fn(); } catch (e) { if (!e.gate) toast(e.message); } finally { document.body.classList.remove("busy"); } }
function sheet(html, wire) { $("sheetBody").innerHTML = html; if (!$("sheet").open) $("sheet").showModal(); $$("[data-close]", $("sheet")).forEach(b => b.onclick = closeSheet); wire && wire($("sheetBody")); }
function closeSheet() { $("sheet").open && $("sheet").close(); }
$("sheet").addEventListener("click", e => { if (e.target === $("sheet")) closeSheet(); });

// ================================================================ hồ sơ (dùng chung cho lần đầu và trang Hồ sơ)
const DEF = { sex: "nu", age: 22, weight_kg: 55, height_cm: 160, activity: "nhe", goal: "giu_can", diet: "can_bang", meals: 4, exclude: [] };
function profileForm(box, p, changed) {
  const seg = (k, opts) => `<div class="seg" role="group">${opts.map(o => `<button type="button" data-k="${k}" data-v="${o.key}" aria-pressed="${String(p[k]) === String(o.key)}">${esc(o.name)}</button>`).join("")}</div>`;
  const numf = (k, l, a) => `<label class="f">${l}<input type="number" inputmode="decimal" data-n="${k}" value="${p[k] ?? ""}" ${a}></label>`;
  const draw = () => {
    box.innerHTML = `<div class="stack">
      <div class="row">${seg("sex", [{ key: "nu", name: "Nữ" }, { key: "nam", name: "Nam" }])}${seg("goal", META.goals)}</div>
      <div class="grid3">${numf("age", "Tuổi", 'min="18" max="80"')}${numf("weight_kg", "Nặng (kg)", 'step="0.5"')}${numf("height_cm", "Cao (cm)", "")}</div>
      <div class="grid2"><label class="f">Vận động<select data-s="activity">${META.activities.map(a => `<option value="${a.key}" ${a.key === p.activity ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label>
        <label class="f">Chế độ ăn<select data-s="diet">${META.diets.map(a => `<option value="${a.key}" ${a.key === p.diet ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label></div>
      <p class="sm soft">${esc((META.diets.find(d => d.key === p.diet) || {}).description)}</p>
      <div class="stack-s"><span class="sm soft">Số bữa mỗi ngày</span>${seg("meals", META.meals.map(n => ({ key: n, name: n })))}</div>
      <div class="stack-s"><label class="f">Dị ứng, món không ăn<input data-x placeholder="Gõ tên rồi nhấn Enter: tôm, đậu nành, hành…" enterkeyhint="done"></label><div data-xs class="stack-s"></div></div>
      <div class="grid2">${numf("budget_vnd", "Ngân sách mỗi ngày (đồng)", 'step="5000" placeholder="Không giới hạn"')}${numf("target_kcal", "Tự đặt calo", 'placeholder="Để hệ thống tính"')}</div>
      <div data-energy></div><div data-mac></div></div>`;
    $$("[data-k]", box).forEach(b => b.onclick = () => { p[b.dataset.k] = b.dataset.k === "meals" ? +b.dataset.v : b.dataset.v; $$(`[data-k="${b.dataset.k}"]`, box).forEach(x => x.setAttribute("aria-pressed", x === b)); upd(); });
    $$("[data-n]", box).forEach(i => i.oninput = () => { if (i.value === "") delete p[i.dataset.n]; else p[i.dataset.n] = +i.value; upd(); });
    $$("[data-s]", box).forEach(i => i.onchange = () => { p[i.dataset.s] = i.value; if (i.dataset.s === "diet") draw(); upd(); });
    const x = box.querySelector("[data-x]"), add = () => { const t = x.value.split(",").map(s => s.trim()).filter(Boolean); if (t.length) { p.exclude = [...new Set([...(p.exclude || []), ...t])]; x.value = ""; drawX(); upd(); } };
    x.onkeydown = e => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); } }; x.onblur = add; drawX(); energy();
  };
  const drawX = async () => {
    const host = box.querySelector("[data-xs]"); if (!host) return;
    if (!(p.exclude || []).length) { host.innerHTML = ""; return; }
    const sent = p.exclude; let r; try { r = await api("/api/exclude", { terms: sent }); } catch (e) { return; }
    if (p.exclude !== sent) return;                        // vừa thêm hay xóa nữa: lần gọi sau sẽ vẽ
    p.exclude = r.terms.map(t => t.term);                  // "tôm và cua" thành hai mục, để xóa được từng mục
    const bad = r.terms.filter(t => !t.ok);
    host.innerHTML = `<div class="tags">${r.terms.map(t => `<span class="tag ${t.ok ? "" : "bad"}" title="${esc((t.ingredients || []).join(", "))}">${esc(t.term)}${t.ok ? ` · bỏ ${t.dishes} món` : " · chưa hiểu"}<button type="button" aria-label="Xóa ${esc(t.term)}" data-rm="${esc(t.term)}">×</button></span>`).join("")}</div>`
      + (bad.length ? `<div class="msg bad">Mình chưa hiểu “${esc(bad.map(b => b.term).join("”, “"))}”. Hãy thay bằng tên nguyên liệu, nếu không sẽ chưa lập được thực đơn.</div>` : "")
      + `<p class="sm soft">Lọc theo công thức món, không biết được nhiễm chéo hay đồ mua sẵn. Dị ứng nặng thì luôn tự kiểm tra lại.</p>`;
    $$("[data-rm]", host).forEach(b => b.onclick = () => { p.exclude = p.exclude.filter(t => t !== b.dataset.rm); drawX(); upd(); });
  };
  let eT; const energy = () => { clearTimeout(eT); eT = setTimeout(async () => { const h = box.querySelector("[data-energy]"); if (!h) return; try { const e = await api("/api/energy", p); h.innerHTML = `<div class="msg">Mỗi ngày khoảng <b class="num">${R(e.energy_kcal)} kcal</b>: đạm ${R(e.protein_g)} g, béo ${R(e.fat_g)} g, tinh bột ${R(e.carb_g)} g.${e.floor_applied ? " Đã nâng lên mức tối thiểu an toàn." : ""}</div>`; macros(e); } catch (x) { h.innerHTML = `<div class="msg bad">${esc(x.message)}</div>`; const q = box.querySelector("[data-mac]"); if (p.macros && !q.innerHTML) { q.innerHTML = '<button type="button" class="link sm">Về mức hệ thống đề xuất</button>'; q.firstChild.onclick = () => { delete p.macros; q.innerHTML = ""; upd(); }; } } }, 350); };
  // kéo một chất thì hai chất kia tự chia lại theo tỉ lệ đang có
  let eNow; const macros = e => {
    eNow = e; const h = box.querySelector("[data-mac]"), K = [["protein", "Đạm", 10, 45, 4], ["fat", "Béo", 15, 75, 9], ["carb", "Tinh bột", 5, 70, 4]]; if (!h || h.contains(document.activeElement) && document.activeElement.type === "range") return;
    if (!p.macros) { h.innerHTML = '<button type="button" class="link sm">Tự chia đạm, béo, tinh bột</button>'; h.firstChild.onclick = () => { const a = R(100 * e.protein_g * 4 / e.energy_kcal), b = R(100 * e.fat_g * 9 / e.energy_kcal); p.macros = { protein: Math.min(45, a), fat: Math.min(75, Math.max(15, b)) }; p.macros.carb = 100 - p.macros.protein - p.macros.fat; macros(eNow); upd(); }; return; }
    h.innerHTML = `<div class="stack-s"><div class="mix">${K.map(([k]) => `<i class="m-${k}"></i>`).join("")}</div><div class="grid3">${K.map(([k, n, lo, hi]) => `<label class="f"><span class="sm"><b class="dot m-${k}"></b>${n}</span><output class="num" data-o="${k}"></output><input type="range" min="${lo}" max="${hi}" data-m="${k}"></label>`).join("")}</div><button type="button" class="link sm" data-auto>Về mức hệ thống đề xuất</button></div>`;
    const show = () => K.forEach(([k, , , , c], i) => { const v = p.macros[k]; h.querySelector(`[data-o="${k}"]`).textContent = `${v}%, ${R(eNow.energy_kcal * v / 100 / c)} g`; h.querySelector(`[data-m="${k}"]`).value = v; h.querySelectorAll(".mix i")[i].style.width = v + "%"; });
    $$("[data-m]", h).forEach(i => i.oninput = () => {
      const k = i.dataset.m, [x, y] = K.filter(q => q[0] !== k), rest = 100 - +i.value, sum = p.macros[x[0]] + p.macros[y[0]] || 1;
      let a = Math.min(x[3], Math.max(x[2], R(rest * p.macros[x[0]] / sum))), b = rest - a; if (b < y[2]) { b = y[2]; a = rest - b; } if (b > y[3]) { b = y[3]; a = rest - b; }
      if (a < x[2] || a > x[3]) { show(); return; } p.macros = { ...p.macros, [k]: +i.value, [x[0]]: a, [y[0]]: b }; show(); upd(); });
    h.querySelector("[data-auto]").onclick = () => { delete p.macros; macros(eNow); upd(); }; show();
  };
  const upd = () => { energy(); changed && changed(); };
  draw();
}

// ================================================================ lần đầu
function welcome() {
  const p = { ...DEF, exclude: [] }, w = $("welcome"); $("shell").hidden = true; w.hidden = false;
  w.innerHTML = `<h1>Hôm nay ăn gì cho vừa sức, vừa miệng?</h1>
    <p class="soft">Kể về bạn bằng một câu. Mình tính lượng ăn hợp với bạn rồi lên thực đơn món Việt, đủ gam từng nguyên liệu.</p>
    <textarea id="wText" aria-label="Kể về bạn" placeholder="Mình nữ 22 tuổi, 55kg, cao 1m60, ít vận động, muốn giảm cân, dị ứng tôm, khoảng 70k một ngày"></textarea>
    <div class="row"><button class="btn main" id="wGo">Tiếp tục</button><button class="link" id="wForm">Mình tự điền từng mục</button><button class="link" data-out>Đăng xuất</button></div><div id="wBox"></div>`;
  const form = note => { $("wBox").innerHTML = `<div class="panel stack"><div><h2>Kiểm tra lại giúp mình</h2>${note || ""}</div><div id="wP"></div><div class="row"><button class="btn main" id="wPlan">Lập thực đơn hôm nay</button><button class="btn" id="wWeek">Lập luôn 7 ngày</button></div></div>`; profileForm($("wP"), p); $("wBox").scrollIntoView({ behavior: "smooth", block: "start" });
    const go = mode => run(async () => { await makePlan(mode, today(), p); ME.profile = p; w.hidden = true; $("shell").hidden = false; route(); }); $("wPlan").onclick = () => go("day"); $("wWeek").onclick = () => go("week"); };
  $("wForm").onclick = () => form(); wireAccount(w);
  $("wGo").onclick = () => run(async () => { const t = $("wText").value.trim(); if (!t) return form(); const r = await api("/api/parse", { text: t, profile: p }); Object.assign(p, r.profile); form(noteOf(r, "Mình đã điền những gì hiểu được. Còn lại là giá trị mặc định, bạn sửa nếu cần.")); });
}
function noteOf(r, base) { const x = r.exclude_notes || {}; return `<p class="soft">${base}</p>` + ((x.unclear || []).length ? `<div class="msg bad">Câu có nhắc dị ứng hoặc kiêng nhưng mình chưa nhận ra món nào: “${esc(x.unclear.join("”, “"))}”. Bạn tự thêm giúp.</div>` : ""); }

// ================================================================ thực đơn
// profile chỉ gửi khi vừa sửa: gửi bản đang giữ trên máy này có thể đè mất thay đổi từ máy khác
async function makePlan(mode, start, profile) {
  const r = await api("/api/plan", { ...(profile ? { profile } : {}), mode, start, seed: Math.floor(Math.random() * 1000) });
  r.days.forEach(d => DAYS[d.date] = d); SEL = start; const sw = swept(r), msg = [...r.notes, sw].filter(Boolean).join(". "); if (msg) toast(msg); return sw;
}
async function loadDays(dates) { const r = await api("/api/plans", { dates }); r.days.forEach(d => DAYS[d.date] = d); const sw = swept(r); if (sw) toast(sw); }
// máy chủ đã bỏ món phạm món kiêng hoặc chế độ ăn ở những ngày này: nhận thực đơn mới và nói cho người dùng biết
function swept(r, skip) { r.changed.forEach(d => DAYS[d.date] = d); const ds = r.changed.filter(d => d.date !== skip); return ds.length ? `Đã thay món không còn hợp với bạn ở: ${ds.map(d => dayName(d.date)).join(", ")}` : ""; }

async function fresh() { ME = await api("/api/me"); ME.profile = { ...DEF, ...ME.profile }; }
// chỉ đặt những mục vừa sửa (từ old thành now) lên hồ sơ mới nhất của máy chủ
async function merged(old, now) {
  await fresh(); const p = { ...ME.profile }, same = (a, b) => JSON.stringify(a) === JSON.stringify(b), x0 = old.exclude || [], x1 = now.exclude || [];
  new Set([...Object.keys(old), ...Object.keys(now)]).forEach(k => { if (k !== "exclude" && !same(old[k], now[k])) { if (now[k] === undefined) delete p[k]; else p[k] = now[k]; } });
  p.exclude = [...new Set([...(p.exclude || []).filter(t => x1.includes(t) || !x0.includes(t)), ...x1.filter(t => !x0.includes(t))])]; return p;
}

const week7 = () => Array.from({ length: 7 }, (_, i) => plus(today(), i));
function vMenu(m) {
  const t0 = today(), strip = week7(), d = DAYS[SEL], past = SEL < t0, wk = VIEW === "week";
  m.innerHTML = `<div class="head"><div><h1>${wk ? "7 ngày tới" : dayName(SEL)}</h1>${!wk && d ? `<p class="soft">${leftLine(d)}</p>` : ""}</div>
      <div class="row"><div class="seg" role="group" aria-label="Cách xem">${[["day", "Ngày"], ["week", "Tuần"]].map(([k, n]) => `<button data-do="view" data-v="${k}" aria-pressed="${VIEW === k}">${n}</button>`).join("")}</div>${wk ? '<button class="btn s" data-do="week">Lập lại 7 ngày</button>' : d ? '<button class="btn s" data-do="plan">Gợi ý lại cả ngày</button>' : ""}</div></div>
    <form class="say"><input aria-label="Hỏi hoặc nói với ứng dụng" placeholder="Hỏi hoặc nói: “tối nay ăn gì để đủ đạm”, “trưa ăn bát phở”…" enterkeyhint="send"><button class="btn main">Gửi</button></form>
    <div id="pend" class="stack-s"></div>${d && !wk ? `<div class="hints" id="hints">${starters(d).map(q => `<button class="hint" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>` : ""}
    ${wk ? weekHtml(strip) : `<div class="days">${(past ? [SEL, ...strip.slice(0, 6)] : strip).map(x => { const p = DAYS[x]; return `<button data-day="${x}" aria-pressed="${x === SEL}" aria-label="${dayName(x)}${p ? `, đã ăn ${p.meals.filter(k => k.eaten).length} trên ${p.meals.length} bữa` : ", chưa có thực đơn"}">${WD[day(x).getDay()]}<b class="num">${day(x).getDate()}</b><span class="dash">${p ? p.meals.map(k => `<i class="${k.eaten ? "done" : ""}"></i>`).join("") : ""}</span></button>`; }).join("")}</div>
    ${d ? `<div class="today"><div class="stack">${d.meals.map(k => mealHtml(k, past || SEL === t0)).join("")}</div>${sumHtml(d)}</div>`
      : `<div class="panel empty"><h2>Chưa có thực đơn cho ${dayName(SEL).toLowerCase()}</h2><div class="row"><button class="btn main" data-do="plan">Lập cho ngày này</button><button class="btn" data-do="week">Lập 7 ngày từ hôm nay</button></div></div>`}`}`;
  m.querySelector(".say").onsubmit = e => { e.preventDefault(); const i = e.target.querySelector("input"); if (i.value.trim()) say(i.value.trim(), () => i.value = ""); };
  $$("[data-q]", m).forEach(b => b.onclick = () => say(b.dataset.q, () => {}));
  if (d && !wk && SEL === t0) quickLog(d);
}
function leftLine(d) {
  const left = d.targets.energy_kcal - d.eaten_totals.energy_kcal, rest = d.meals.filter(k => !k.eaten).map(k => k.name.toLowerCase());
  if (!rest.length) return left >= 0 ? `Đã ghi đủ các bữa, dưới mục tiêu ${R(left)} kcal.` : `Đã ghi đủ các bữa, quá mục tiêu ${R(-left)} kcal.`;
  const list = rest.length > 1 ? rest.slice(0, -1).join(", ") + " và " + rest[rest.length - 1] : rest[0];
  return left > 0 ? `Còn ${R(left).toLocaleString("vi-VN")} kcal cho ${list}.` : `Đã quá mục tiêu ${R(-left)} kcal, ${list} nên ăn nhẹ.`;
}
// câu gợi theo bữa sắp tới và tình hình trong ngày
function starters(d) {
  const nx = d.meals.find(k => !k.eaten), e = d.eaten_totals, out = [];
  if (nx) out.push(e.protein_g < d.targets.protein_g * .5 ? `${nx.name} ăn gì để đủ đạm?` : `${nx.name} ăn gì cho nhẹ?`);
  const w = d.date === today() ? "Hôm nay" : "Ngày này"; out.push(`${w} còn bao nhiêu calo?`); out.push(d.budget ? `${w} tốn bao nhiêu tiền?` : "Món nào rẻ cho bữa tối?"); return out;
}
// máy chủ chỉ xếp lại các bữa chưa ăn nằm sau bữa vừa ghi: nói đúng những bữa đó
function loggedText(d, keys) {
  const last = Math.max(...keys.map(k => d.meals.findIndex(m => m.key === k))), later = d.meals.slice(last + 1).filter(m => !m.items.some(i => i.eaten));
  return `Đã ghi vào ${keys.map(k => MEAL[k]).join(", ")}${later.length ? ` và tính lại ${later.map(m => MEAL[m.key]).join(", ")}` : ""}.`;
}
async function quickLog(d) {
  const h = new Date().getHours(), want = h < 10 ? "sang" : h < 14 ? "trua" : h < 17 ? "phu" : "toi", k = d.meals.find(x => x.key.startsWith(want) && !x.eaten); if (!k) return;
  let r; try { r = await api("/api/frequent", { date: SEL, meal: k.key }); } catch (e) { return; }
  const box = $("hints"); if (!box || !r.dishes.length) return;
  box.insertAdjacentHTML("beforeend", r.dishes.slice(0, 3).map(x => `<button class="hint log" data-log="${esc(x.dish)}" title="Bạn hay ăn món này ở ${k.name.toLowerCase()}">${I.tick}Đã ăn ${esc(x.name)}</button>`).join(""));
  $$("[data-log]", box).forEach(b => b.onclick = () => run(async () => { DAYS[d.date] = (await api("/api/choose", { date: d.date, meal: k.key, code: b.dataset.log })).day; await route(); toast(loggedText(DAYS[d.date], [k.key]), "Hoàn tác", () => run(() => act("uneaten", k.key, null, d.date))); }));
}

// ---------------------------------------------------------------- xem cả tuần
function weekHtml(dates) {
  const ds = dates.map(x => DAYS[x]), keys = ["sang", "phu_sang", "trua", "phu_chieu", "phu", "toi", "phu_toi"].filter(k => ds.some(d => d && d.meals.some(m => m.key === k)));
  if (!keys.length) return `<div class="panel empty"><h2>Chưa có thực đơn tuần</h2><button class="btn main" data-do="week">Lập 7 ngày từ hôm nay</button></div>`;
  const name = k => ds.flatMap(d => d ? d.meals : []).find(m => m.key === k).name;
  return `<div class="wk-wrap panel" tabindex="0" aria-label="Thực đơn 7 ngày"><div class="wk"><div></div>${dates.map((x, i) => { const d = ds[i]; return `<button class="wk-d" data-do="open" data-date="${x}"><span class="soft">${WD[day(x).getDay()]}</span> <b class="num">${day(x).getDate()}</b><small class="num ${d && !d.ok ? "warn" : ""}">${d ? R(d.totals.energy_kcal) + " kcal" : "trống"}</small></button>`; }).join("")}
    ${keys.map(k => `<div class="wk-m">${esc(name(k))}</div>${dates.map((x, i) => { const d = ds[i], m = d && d.meals.find(y => y.key === k); return m ? `<div class="cell ${m.eaten ? "eaten" : ""}"><button class="cell-b" data-do="open" data-date="${x}" aria-label="Mở ${dayName(x)}">${m.items.map(y => `<span>${esc(bare(y.name))}</span>`).join("")}<small class="num">${R(m.items.reduce((a, y) => a + y.nutrients.energy_kcal, 0))} kcal</small></button>${m.eaten ? "" : `<button class="plus" data-do="add" data-date="${x}" data-meal="${k}" aria-label="Thêm món vào ${esc(m.name)}, ${dayName(x)}">+</button>`}</div>` : d ? "<div></div>" : `<button class="cell none" data-do="planOne" data-date="${x}">${k === keys[0] ? "Lập ngày này" : ""}</button>`; }).join("")}`).join("")}</div></div>`;
}
async function addSheet(date, meal) {
  const r = await api("/api/pickable", { date, meal }), k = DAYS[date].meals.find(x => x.key === meal);
  sheet(`<div><h2>Thêm món vào ${k.name.toLowerCase()}</h2><p class="soft sm">${dayName(date)}. Chỉ hiện món hợp chế độ ăn và món kiêng của bạn.</p></div><input type="search" data-f placeholder="Tìm món" aria-label="Tìm món"><div class="stack-s picks" data-l></div><button class="btn" data-close>Thôi</button>`, b => {
    const draw = () => { const q = plain(b.querySelector("[data-f]").value), rows = r.dishes.filter(x => plain(x.name).includes(q) && (q || x.fit)).slice(0, 30); b.querySelector("[data-l]").innerHTML = rows.map(x => `<button class="opt line" data-a="${x.dish}"><b>${esc(x.name)}</b><span class="sm soft num">${x.kcal} kcal · ${x.protein} g đạm</span></button>`).join("") || '<p class="soft">Không có món này, hoặc món không hợp với lựa chọn của bạn.</p>';
      $$("[data-a]", b).forEach(x => x.onclick = () => run(async () => { DAYS[date] = (await api("/api/add", { date, meal, dish: x.dataset.a })).day; closeSheet(); await route(); const d = DAYS[date], over = d.totals.energy_kcal - d.targets.energy_kcal; over > 60 ? toast(`Ngày này đang dư ${R(over)} kcal.`, "Xếp lại bữa cho vừa", () => run(async () => { DAYS[date] = (await api("/api/act", { date, action: "redo", meal })).day; route(); })) : toast("Đã thêm món."); })); };
    b.querySelector("[data-f]").oninput = draw; draw(); b.querySelector("[data-f]").focus();
  });
}
function mealHtml(k, canEat) {
  const kc = k.items.reduce((s, i) => s + i.nutrients.energy_kcal, 0);
  return `<section class="panel ${k.eaten ? "eaten" : ""}"><div class="meal-h"><div><h2>${esc(k.name)}</h2><p class="sm soft num">${R(kc)} kcal${k.eaten ? " · đã ăn" : ""}</p></div>
    ${k.eaten ? "" : `<button class="btn s" data-do="redo" data-meal="${k.key}">Gợi ý khác</button>`}
    ${canEat && k.items.length ? `<button class="tick ${k.eaten ? "on" : ""}" data-do="${k.eaten ? "uneaten" : "eaten"}" data-meal="${k.key}" aria-pressed="${k.eaten}" aria-label="${k.eaten ? "Bỏ đánh dấu đã ăn" : "Đánh dấu đã ăn"} ${esc(k.name)}" >${I.tick}<span>Đã ăn</span></button>` : ""}</div>
    ${k.items.map(i => dishHtml(i, k)).join("") || '<p class="soft">Chưa có món.</p>'}${k.eaten ? "" : `<button class="link sm" data-do="add" data-date="${SEL}" data-meal="${k.key}">Thêm món</button>`}</section>`;
}
function dishHtml(i, k) {
  const n = i.nutrients, free = !i.eaten && i.src !== "log", a = `data-meal="${k.key}" data-dish="${esc(i.dish)}"`, g = i.grams.reduce((s, x) => s + x.g, 0);
  return `<details class="dish"><summary><span class="n">${esc(i.name)}<small class="num">${g ? `${R(g)} g · ` : ""}${R(n.energy_kcal)} kcal</small></span>
      ${free ? `<button class="icon ${i.kept ? "on" : ""}" data-do="keep" ${a} aria-pressed="${!!i.kept}" aria-label="Giữ món ${esc(i.name)}" title="${i.kept ? "Bỏ giữ" : "Thích, giữ món này"}">${I.heart}</button><button class="icon" data-do="swap" ${a} aria-label="Đổi món ${esc(i.name)}" title="Đổi món">${I.swap}</button>` : ""}<svg class="chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10l5 5 5-5"/></svg></summary>
    <div class="more"><div class="ings num">${i.grams.map(x => `<span><b>${x.g} g</b> ${esc(x.name)}</span>`).join("") || "Tính theo một suất"}</div>
      <p class="sm soft num">Đạm ${R(n.protein_g)} g · béo ${R(n.fat_g)} g · tinh bột ${R(n.carb_g)} g</p>${free ? `<button class="link sm" data-do="drop" ${a}>Bỏ khỏi bữa này</button>` : ""}</div></details>`;
}
// thực đơn lệch mục tiêu: nêu lệch chất nào, vì sao, và chỉ khuyên khi còn bữa để chỉnh
function offText(d) {
  const t = d.targets, p = d.totals, off = [["energy_kcal", "kcal", .05], ["protein_g", "g đạm", .1], ["fat_g", "g béo", .1], ["carb_g", "g tinh bột", .1]].filter(([k, , tol]) => Math.abs(p[k] / t[k] - 1) > tol);
  const part = (w, s) => { const x = off.filter(([k]) => s * (p[k] - t[k]) > 0).map(([k, u]) => `${R(Math.abs(p[k] - t[k]))} ${u}`); return x.length ? `${w} ${x.join(", ")}` : ""; };
  const what = [part("dư", 1), part("thiếu", -1)].filter(Boolean).join(", "), left = d.meals.filter(k => !k.eaten), ate = left.length < d.meals.length, kept = left.some(k => k.items.some(i => i.kept));
  const why = !left.length ? "" : ate ? `Phần đã ăn${kept ? " và món bạn giữ" : ""} làm lệch, các bữa còn lại chỉ bù được một phần.`
    : kept ? "Món bạn tự chọn hoặc giữ làm lệch một chút; bấm “Gợi ý khác” ở bữa khác để bù lại." : "Với lựa chọn hiện tại, không đủ món để khớp hết.";
  return `Cả ngày ${what ? "đang " + what : "chưa sát mục tiêu"}. ${why}`;
}
function sumHtml(d) {
  const t = d.targets, e = d.eaten_totals, p = d.totals, left = t.energy_kcal - e.energy_kcal, over = left < -t.energy_kcal * .05;
  const bar = k => `<div class="bar ${e[k] > t[k] * 1.1 ? "over" : ""}"><i style="width:${Math.min(100, 100 * e[k] / t[k])}%"></i><u style="width:${Math.max(0, Math.min(100, 100 * p[k] / t[k]) - 100 * e[k] / t[k])}%"></u></div>`;
  return `<aside class="panel sum"><div><p class="sm soft">${over ? "Đã ăn quá mục tiêu" : e.energy_kcal ? "Còn được ăn" : "Mục tiêu trong ngày"}</p><p class="big num">${R(Math.abs(left)).toLocaleString("vi-VN")} kcal</p>${bar("energy_kcal")}<p class="sm soft num" style="margin-top:6px">Đã ăn ${R(e.energy_kcal)}, thực đơn ${R(p.energy_kcal)} trên ${R(t.energy_kcal)}</p></div>
    <div class="macros">${[["protein_g", "Đạm"], ["fat_g", "Béo"], ["carb_g", "Tinh bột"]].map(([k, l]) => `<div class="sm"><div class="row" style="justify-content:space-between"><span>${l}</span><span class="soft num">${R(p[k])}/${R(t[k])} g</span></div>${bar(k)}</div>`).join("")}</div>
    <p class="sm num">Tiền chợ khoảng <b>${vnd(d.cost)}</b>${d.budget ? ` trên ${vnd(d.budget)}` : ""}</p>
    ${d.budget && d.cost > d.budget * 1.02 ? `<div class="msg">Chưa tìm được thực đơn đủ chất trong ngân sách này.</div>` : ""}
    ${!d.ok && !over ? `<div class="msg">${offText(d)}</div>` : ""}</aside>`;
}
// date: nút trong thông báo còn hiện sau khi đã chuyển ngày, nên phải nhớ ngày của nó
async function act(action, meal, dish, date = SEL) { const r = await api("/api/act", { date, action, meal, dish }); DAYS[date] = r.day; route(); return r; }
const DO = {
  plan: () => makePlan("day", SEL).then(route),
  week: () => makePlan("week", today()).then(() => { route(); toast("Đã lập thực đơn 7 ngày. Bữa đã ăn và món bạn giữ vẫn ở nguyên."); }),
  view: b => { VIEW = b.dataset.v; LS.set("view", VIEW); route(); }, open: b => { SEL = b.dataset.date; VIEW = "day"; LS.set("view", VIEW); route(); },
  planOne: b => makePlan("day", b.dataset.date).then(route), add: b => addSheet(b.dataset.date, b.dataset.meal),
  drop: async b => { const d = b.dataset, date = SEL; await act("drop", d.meal, d.dish, date); toast("Đã bỏ khỏi bữa.", "Bù món khác", () => run(() => act("redo", d.meal, null, date))); },
  redo: b => act("redo", b.dataset.meal), eaten: async b => { const k = b.dataset.meal, date = SEL, t = (await act("eaten", k, null, date)).taken; if (t.length) toast(`Đã trừ đồ trong tủ: ${t.slice(0, 3).map(x => `${x.name.split(",")[0]} ${x.g} g`).join(", ")}${t.length > 3 ? ` và ${t.length - 3} thứ khác` : ""}.`, "Hoàn tác", () => run(() => act("uneaten", k, null, date))); }, uneaten: b => act("uneaten", b.dataset.meal),
  keep: b => act("keep", b.dataset.meal, b.dataset.dish), swap: b => swapSheet(b.dataset.meal, b.dataset.dish),
};
async function swapSheet(meal, dish) {
  const r = await api("/api/alternatives", { date: SEL, meal, dish });
  sheet(`<div><h2>Thay ${esc(r.old.name)}</h2><p class="soft sm">Khẩu phần đã chỉnh cho gần ${R(r.old.nutrients.energy_kcal)} kcal. Món hợp khẩu vị bạn nằm trên.</p></div>
    <div class="stack-s">${r.options.map(o => `<button class="opt" data-new="${o.dish}"><b>${esc(o.name)}</b><span class="sm soft num">${R(o.nutrients.energy_kcal)} kcal · đạm ${R(o.nutrients.protein_g)} g · ${vnd(o.cost)}${o.in_pantry ? " · có sẵn ở nhà" : ""}</span></button>`).join("") || '<p class="soft">Không còn món cùng loại hợp với lựa chọn của bạn.</p>'}</div>
    <div class="row"><button class="btn bad" data-ban>Đừng gợi ý món này nữa</button><button class="btn" data-close>Thôi</button></div>`, b => {
    $$("[data-new]", b).forEach(x => x.onclick = () => run(async () => { DAYS[SEL] = (await api("/api/replace", { date: SEL, meal, dish, new: x.dataset.new })).day; closeSheet(); route(); }));
    b.querySelector("[data-ban]").onclick = () => run(async () => { await act("remove", meal, dish); ME = await api("/api/me"); closeSheet(); toast(`Sẽ không gợi ý ${r.old.name} nữa.`, "Hoàn tác", () => run(async () => { ME = { ...ME, ...(await api("/api/restore", { dish })) }; })); });
  });
}

// một ô cho mọi câu: M1 đoán ý định rồi chuyển đúng việc
function say(text, clear) {
  run(async () => {
    // câu nói về hôm nay thì mở hôm nay, kẻo trả lời hay ghi nhầm vào ngày đang xem
    if (VIEW === "week" || SEL !== today() && /\b(hom|sang|trua|chieu|toi) nay\b/.test(plain(text))) { VIEW = "day"; SEL = today(); await route(); }
    const date = SEL;
    const q = (await api("/api/ask", { date: SEL, text, hour: new Date().getHours() })).answer;
    if (q) { clear(); return answer(text, q); }
    await fresh(); const r = await api("/api/parse", { text, profile: ME.profile }), d = DAYS[SEL];
    if (r.parsed.intent === "GHI_NHAT_KY" && r.parsed.items.length) {
      if (!d) throw new Error("Ngày này chưa có thực đơn. Hãy lập thực đơn trước rồi ghi món đã ăn.");
      if (SEL > today()) throw new Error("Ngày này chưa tới. Hãy chọn hôm nay để ghi món đã ăn.");
      const l = await api("/api/log", { date: SEL, text, hour: SEL === today() ? new Date().getHours() : null });
      const before = new Set(d.meals.filter(k => k.eaten).map(k => k.key)); DAYS[SEL] = l.day; clear(); route();
      const fresh = l.day.meals.filter(k => k.items.some(i => i.src === "log") && !before.has(k.key));
      if (fresh.length) toast(`${loggedText(l.day, fresh.map(k => k.key))}${l.notes.length ? " " + l.notes.join(". ") + "." : ""}`, "Hoàn tác", () => run(async () => { for (const k of fresh) await act("uneaten", k.key, null, date); }));
      else if (!l.pending.length) toast(l.notes[0] || "Đã ghi.");
      pending(l.pending); return;
    }
    if (r.parsed.intent === "DOI_MON") {
      const want = r.parsed.items.map(i => i.dish), low = text.toLowerCase(), all = d ? d.meals.flatMap(k => k.items.filter(i => !i.eaten).map(i => [k.key, i])) : [];
      const hit = all.find(([, i]) => want.includes(i.dish)) || all.find(([, i]) => i.name.toLowerCase().split(" ").some(w => w.length > 1 && new RegExp(`(^|\\s)${w}(\\s|$)`).test(low) && !["món", "luộc", "rán", "xào", "đổi", "canh"].includes(w)));
      if (hit) { clear(); return swapSheet(hit[0], hit[1].dish); }
      // "từ nay ăn chay", "không ăn hành nữa": không nhắc món đang có mà đổi thói quen thì xử lý như đổi hồ sơ
      if (!Object.keys(r.parsed.profile).length && !r.parsed.exclude.length) throw new Error("Mình không thấy món đó trong thực đơn đang mở. Bạn bấm biểu tượng đổi ở đúng món nhé.");
    }
    const a = ME.profile, b = r.profile, name = (l, v) => (META[l].find(x => x.key === v) || {}).name || v;
    const L = { sex: ["Giới tính", v => v === "nam" ? "Nam" : "Nữ"], age: ["Tuổi", v => v], weight_kg: ["Cân nặng", v => v + " kg"], height_cm: ["Chiều cao", v => v + " cm"], activity: ["Vận động", v => name("activities", v)], goal: ["Mục tiêu", v => name("goals", v)], diet: ["Chế độ ăn", v => name("diets", v)], meals: ["Số bữa", v => v], target_kcal: ["Calo", v => v + " kcal"], budget_vnd: ["Ngân sách", v => vnd(v) + "/ngày"], exclude: ["Không ăn", v => v.join(", ")] };
    const ch = Object.keys(L).filter(k => b[k] !== undefined && JSON.stringify(b[k]) !== JSON.stringify(a[k]) && !(k === "exclude" && !b[k].length));
    if (!ch.length && !(r.exclude_notes.unclear || []).length) throw new Error("Mình chưa hiểu câu này. Bạn thử nói cụ thể hơn, ví dụ “trưa ăn 1 bát phở bò”.");
    sheet(`<div><h2>${ch.length ? "Mình sẽ đổi như sau" : "Bạn xem lại giúp"}</h2>${noteOf(r, "")}</div><table>${ch.map(k => `<tr><td class="soft">${L[k][0]}</td><td><b>${esc(L[k][1](b[k]))}</b></td></tr>`).join("")}</table>
      <div class="row">${ch.length ? '<button class="btn main" data-ok>Áp dụng và lập lại thực đơn</button>' : '<a class="btn main" href="#/ho-so" data-close style="text-decoration:none">Mở hồ sơ</a>'}<button class="btn" data-close>Thôi</button></div>`, x => { const ok = x.querySelector("[data-ok]"); if (ok) ok.onclick = () => run(async () => { const np = await merged(a, b); await makePlan("day", SEL, np); ME.profile = np; closeSheet(); clear(); route(); }); });
  });
}
// trả lời ngắn bằng số thật; chọn món thì xếp luôn cả bữa quanh món đó
function answer(question, q) {
  const h = $("pend"), name = q.meal ? (DAYS[SEL].meals.find(k => k.key === q.meal) || {}).name.toLowerCase() : "", next = (DAYS[SEL] ? starters(DAYS[SEL]) : []).filter(x => x !== question).slice(0, 2);
  h.innerHTML = `<section class="panel stack-s ans"><div class="row" style="justify-content:space-between;flex-wrap:nowrap"><p class="soft sm">${esc(question)}</p><button class="icon" aria-label="Đóng câu trả lời">×</button></div><p class="lead">${esc(q.text)}</p>
    ${q.options.length ? `<div class="opts">${q.options.map(o => `<button class="opt" data-use="${o.dish}"><b>${esc(o.name)}</b><span class="sm soft num">${o.kcal} kcal · ${o.protein} g đạm · ${vnd(o.cost)}</span><span class="go sm">Xếp vào ${esc(name)}</span></button>`).join("")}</div>` : ""}
    <div class="hints">${next.map(x => `<button class="hint" data-q="${esc(x)}">${esc(x)}</button>`).join("")}</div></section>`;
  const hi = $("hints"); if (hi) hi.hidden = true;
  h.querySelector(".icon").onclick = () => { h.innerHTML = ""; if (hi) hi.hidden = false; };
  $$("[data-q]", h).forEach(b => b.onclick = () => say(b.dataset.q, () => {}));
  $$("[data-use]", h).forEach(b => b.onclick = () => run(async () => { DAYS[SEL] = (await api("/api/add", { date: SEL, meal: q.meal, dish: b.dataset.use, around: true })).day; await route(); const k = DAYS[SEL].meals.find(x => x.key === q.meal); toast(`${k.name} giờ gồm ${k.items.map(i => bare(i.name)).join(", ")}.`); }));
}
function pending(list) {
  const h = $("pend"); if (!h) return;
  h.innerHTML = list.map((p, i) => `<div class="panel stack-s" data-i="${i}"><p>“<b>${esc(p.text)}</b>” ở ${MEAL[p.meal]} là món nào?</p><div class="row">${p.candidates.map(c => `<button class="btn s" data-c="${esc(c.code)}">${esc(c.name)} <span class="soft num">${c.kcal} kcal</span></button>`).join("")}<button class="link sm" data-c="">Không có món nào đúng</button></div></div>`).join("");
  $$("[data-c]", h).forEach(b => b.onclick = () => run(async () => { const i = +b.closest("[data-i]").dataset.i, p = list[i]; if (b.dataset.c) { const c = await api("/api/choose", { date: SEL, meal: p.meal, code: b.dataset.c, qty: p.qty || 1, unit: p.unit, text: p.text, append: p.append }); DAYS[SEL] = c.day; if (c.notes.length) toast(c.notes[0] + "."); } const rest = list.filter((_, j) => j !== i); route(); pending(rest); }));
}

// ================================================================ đi chợ
const CAT = [["Thịt, trứng", /^(Thịt|Trứng)/], ["Cá, tôm", /^Thủy/], ["Rau, củ, quả", /^(Rau|Khoai|Quả)/], ["Gạo, bún, đậu", /^(Ngũ|Hạt)/], ["Sữa", /^Sữa/], ["Gia vị, đồ khô", /./]];
async function vShop(m) {
  await fresh();                                           // tủ có thể vừa đổi vì đánh dấu đã ăn, ở máy này hoặc máy khác
  const t0 = today(), dates = SHOP.scope === "day" ? [t0] : week7(), s = await api("/api/shopping", { dates }), key = "buy:" + ME.id + SHOP.scope + t0, got = new Set(LS.get(key) || []);
  const rows = s.rows.filter(r => r.buy_g), groups = CAT.map(([n]) => [n, []]); rows.forEach(r => groups[CAT.findIndex(c => c[1].test(r.category))][1].push(r));
  m.innerHTML = `<div class="head"><h1>Đi chợ</h1><div class="seg">${[["day", "Hôm nay"], ["week", "7 ngày tới"]].map(([k, n]) => `<button data-scope="${k}" aria-pressed="${k === SHOP.scope}">${n}</button>`).join("")}</div></div>
    <div class="today"><div class="stack">${!s.days ? `<div class="panel empty"><h2>Chưa có thực đơn để đi chợ</h2><a class="btn main" style="text-decoration:none" href="#/thuc-don">Lập thực đơn</a></div>` : rows.length ? groups.filter(g => g[1].length).map(([n, rs]) => `<section class="panel"><h2 style="margin-bottom:6px">${n}</h2>${rs.map(r => `<label class="buy ${got.has(r.code) ? "got" : ""}"><input type="checkbox" data-buy="${r.code}" ${got.has(r.code) ? "checked" : ""}><span>${esc(r.name)}</span><span class="num">${r.buy_g >= 1000 ? (r.buy_g / 1000).toLocaleString("vi-VN") + " kg" : r.buy_g + " g"} <span class="soft sm">${vnd(r.cost)}</span></span></label>`).join("")}</section>`).join("") : '<div class="panel empty"><h2>Không cần mua gì</h2><p class="soft">Đồ trong nhà đã đủ.</p></div>'}</div>
    <aside class="panel sum"><div><p class="sm soft">Cần mua khoảng</p><p class="big num">${vnd(s.total_cost)}</p><p class="sm soft">${s.days < dates.length && s.days ? `Mới có thực đơn cho ${s.days}/${dates.length} ngày. ` : ""}Giá ước lượng, lượng mua làm tròn lên 10 g.</p></div><button class="btn" id="copy">Chép danh sách</button><button class="btn" id="toPan">Cất món đã mua vào tủ</button></aside></div>
    <section class="panel" style="margin-top:20px"><h2>Trong nhà đang có</h2><p class="sm soft">Thực đơn ưu tiên dùng những thứ này, nhất là đồ sắp hết hạn.</p><div id="pans"></div><div class="row" style="margin-top:12px"><button class="btn s" id="addPan">Thêm nguyên liệu</button></div></section>`;
  $$("[data-scope]", m).forEach(b => b.onclick = () => { SHOP.scope = b.dataset.scope; route(); });
  $$("[data-buy]", m).forEach(c => c.onchange = () => { c.checked ? got.add(c.dataset.buy) : got.delete(c.dataset.buy); c.parentElement.classList.toggle("got", c.checked); LS.set(key, [...got]); });
  $("copy").onclick = async () => { try { await navigator.clipboard.writeText(rows.map(r => `- ${r.name}: ${r.buy_g} g`).join("\n")); toast("Đã chép danh sách."); } catch (e) { toast("Trình duyệt không cho chép."); } };
  $("toPan").onclick = () => run(async () => { const add = rows.filter(r => got.has(r.code)); if (!add.length) throw new Error("Hãy đánh dấu những món đã mua trước."); await fresh(); const pan = (ME.pantry || []).map(x => ({ ...x })); add.forEach(r => { const o = pan.find(x => x.code === r.code && !x.exp); o ? o.g += r.buy_g : pan.push({ code: r.code, g: r.buy_g, exp: null }); }); await savePan(pan); LS.del(key); route(); toast(`Đã cất ${add.length} món vào tủ.`); });
  const P = $("pans"), nameOf = c => (META.ingredients.find(i => i.code === c) || {}).name || "";
  const line = (x = {}) => { const d = document.createElement("div"); d.className = "pan"; d.innerHTML = `<input list="ingList" aria-label="Nguyên liệu" placeholder="Tên nguyên liệu" value="${esc(nameOf(x.code))}"><input type="number" inputmode="numeric" aria-label="Số gam" placeholder="gam" value="${x.g || ""}"><input type="date" aria-label="Hạn dùng" title="Hạn dùng" value="${x.exp || ""}"><button class="icon" aria-label="Xóa">×</button><small class="why" role="alert"></small>`; d.old = x.code && { code: x.code, g: x.g, exp: x.exp || null }; d.querySelector("button").onclick = () => { d.remove(); sync(); }; $$("input", d).forEach(i => i.onchange = sync); P.appendChild(d); return d; };
  // dòng chưa điền đủ: nói ngay tại dòng và giữ bản đã lưu (d.old), không lặng lẽ xóa khỏi tủ
  const sync = () => savePan($$(".pan", P).map(d => {
    const [n, g, e] = $$("input", d), t = plain(n.value.trim()), i = META.ingredients.find(x => x.name === n.value) || META.ingredients.find(x => plain(x.name) === t), ok = i && +g.value > 0;
    if (ok) { n.value = i.name; d.old = { code: i.code, g: +g.value, exp: e.value || null }; }
    d.querySelector(".why").textContent = ok || !t && !g.value && !d.old ? "" : (i ? "Nhập số gam lớn hơn 0." : "Hãy chọn tên trong danh sách gợi ý.") + (d.old ? " Tủ vẫn giữ dòng cũ, muốn bỏ thì bấm ×." : " Dòng này chưa được lưu.");
    return d.old; }).filter(Boolean)).catch(e => toast(e.message));
  (ME.pantry || []).forEach(line); $("addPan").onclick = () => line().querySelector("input").focus();
}
// gửi kèm bản đang hiện (ME.pantry) để máy chủ biết dòng nào vừa sửa; dòng khác có thể đã bị trừ ở máy khác
async function savePan(p) { await api("/api/me", { pantry: p, pantry_base: ME.pantry || [] }, "PUT"); ME.pantry = p; }

// ================================================================ nhật ký
async function vLog(m) {
  const t0 = today(), h = (await api("/api/history?days=30&today=" + t0)).days.filter(d => d.date <= t0), by = Object.fromEntries(h.map(d => [d.date, d]));
  const span = Array.from({ length: innerWidth < 600 ? 7 : 14 }, (_, i) => plus(t0, i - (innerWidth < 600 ? 6 : 13))), kc = d => d ? (d.eaten ? d.eaten.energy_kcal : d.diary.reduce((s, x) => s + x.energy_kcal, 0)) : 0, top = Math.max(1, ...span.map(x => kc(by[x])), ...span.map(x => by[x]?.targets?.energy_kcal || 0));
  const logged = span.filter(x => kc(by[x]) > 0), avg = logged.reduce((s, x) => s + kc(by[x]), 0) / (logged.length || 1);
  m.innerHTML = `<div class="head"><h1>Nhật ký</h1></div>${!h.some(d => d.diary.length) ? '<div class="panel empty"><h2>Chưa ghi bữa nào</h2><p class="soft">Ở Thực đơn, đánh dấu bữa đã ăn hoặc gõ món bạn ăn khác.</p><a class="btn main" style="text-decoration:none" href="#/thuc-don">Mở thực đơn hôm nay</a></div>' : `<div class="stack"><section class="panel stack"><p>Trung bình <b class="num">${R(avg)} kcal</b> mỗi ngày, tính trên ${logged.length} ngày có ghi.</p><div class="chart">${span.map(x => { const d = by[x], v = kc(d), o = d && d.targets && v > d.targets.energy_kcal * 1.1; return `<button data-go="${x}" title="${dayName(x)}: ${R(v)} kcal" aria-label="${dayName(x)}: ${R(v)} kcal"><span class="num">${v ? R(v) : ""}</span><i class="${!v ? "none" : o ? "over" : ""}" style="height:${100 * v / top * .7}%"></i>${day(x).getDate()}</button>`; }).join("")}</div><p class="sm soft">Cột đỏ là ngày ăn quá mục tiêu trên 10%.</p></section>
    ${h.filter(d => d.diary.length).map(d => `<section class="panel" id="d${d.date}"><div class="head" style="margin-bottom:8px"><h2>${dayName(d.date)}</h2><span class="soft num">${R(kc(d))}${d.targets ? " / " + R(d.targets.energy_kcal) : ""} kcal</span></div><table>${d.diary.map(x => `<tr><td>${esc(x.name)}<div class="sm soft">${MEAL[x.meal] || ""}</div></td><td class="num">${R(x.energy_kcal)} kcal</td></tr>`).join("")}</table></section>`).join("")}</div>`}`;
  $$("[data-go]", m).forEach(b => b.onclick = () => { const e = $("d" + b.dataset.go); e && e.scrollIntoView({ behavior: "smooth", block: "center" }); });
}

// ================================================================ hồ sơ, tài khoản
async function vMe(m) {
  await fresh(); const old = ME.profile, p = JSON.parse(JSON.stringify(old));
  m.innerHTML = `<div class="head"><h1>Hồ sơ</h1></div><div class="today"><section class="panel stack"><div id="pf"></div><div class="row"><button class="btn main" id="saveP">Lưu và lập lại hôm nay</button><button class="btn" id="onlyS">Chỉ lưu</button></div></section>
    <div class="stack"><section class="panel stack-s"><h2>Tài khoản</h2><p>${esc(ME.name || ME.username)} <span class="soft sm">(${esc(ME.username)})</span></p><div class="row"><button class="btn" id="chgPw">Đổi mật khẩu</button><button class="btn" data-out>Đăng xuất</button></div></section>
    ${ME.bans.length ? `<section class="panel stack-s"><h2>Món không gợi ý nữa</h2><div class="tags">${ME.bans.map(b => `<span class="tag y">${esc(b.name)}<button data-un="${b.code}" aria-label="Gợi ý lại ${esc(b.name)}">×</button></span>`).join("")}</div></section>` : ""}<p class="sm soft">${esc(META.disclaimer)}</p></div></div>`;
  profileForm($("pf"), p);
  const save = plan => run(async () => { const bad = (await api("/api/exclude", { terms: p.exclude || [] })).terms.filter(t => !t.ok); if (bad.length) throw new Error(`Hãy sửa “${bad[0].term}” trong phần dị ứng trước khi lưu.`); const np = await merged(old, p), sw = swept(await api("/api/me", { profile: np }, "PUT"), plan ? today() : ""); ME.profile = np; if (!plan) await route(); if (plan) { await makePlan("day", today()); location.hash = "#/thuc-don"; } toast((plan ? "Đã lưu và lập lại thực đơn hôm nay. " : "Đã lưu. Áp dụng từ lần lập thực đơn sau. ") + sw); });
  $("saveP").onclick = () => save(true); $("onlyS").onclick = () => save(false); $("chgPw").onclick = changePassword; wireAccount(m);
  $$("[data-un]", m).forEach(b => b.onclick = () => run(async () => { ME = { ...ME, ...(await api("/api/restore", { dish: b.dataset.un })) }; route(); }));
}
function wireAccount(r) { $$("[data-out]", r).forEach(b => b.onclick = async () => { try { await api("/api/auth/logout", {}); } catch (e) {} LS.del("token"); location.hash = ""; location.reload(); }); }
const PW = (name, label, auto) => `<label class="f">${label}<input name="${name}" type="password" autocomplete="${auto}-password" maxlength="200" required></label>`;
const SHOWPW = '<label class="show"><input type="checkbox" data-show> Hiện mật khẩu</label>';
// biểu mẫu đặt mật khẩu: dùng cho cả đổi trong Hồ sơ lẫn lần đầu vào bằng mật khẩu tạm
function wirePw(f, done) {
  f.querySelector("[data-show]").onchange = e => $$("input[name]", f).forEach(i => i.type = e.target.checked ? "text" : "password");
  f.onsubmit = async e => { e.preventDefault(); const b = f.querySelector(".btn.main"), v = n => f.elements[n] ? f.elements[n].value : ""; b.disabled = true;
    try { if (v("new") !== v("again")) throw new Error("Hai lần gõ mật khẩu mới chưa giống nhau."); LS.set("token", (await api("/api/auth/password", { current: v("current"), new: v("new") })).token); await done(); }
    catch (x) { b.disabled = false; if (!x.gate) f.querySelector("[data-err]").innerHTML = `<div class="msg bad">${esc(x.message)}</div>`; } };
  f.elements[0].focus();
}
function changePassword() {
  sheet(`<h2>Đổi mật khẩu</h2><form class="stack">${PW("current", "Mật khẩu hiện tại", "current")}${PW("new", "Mật khẩu mới", "new")}${PW("again", "Gõ lại mật khẩu mới", "new")}${SHOWPW}<p class="sm soft">Các máy khác đang đăng nhập tài khoản này sẽ phải đăng nhập lại.</p><div data-err role="alert"></div><div class="row"><button class="btn main">Đổi mật khẩu</button><button type="button" class="btn" data-close>Thôi</button></div></form>`,
    b => wirePw(b.querySelector("form"), () => { closeSheet(); toast("Đã đổi mật khẩu."); }));
}
function newPassword() {
  gate("login"); const w = $("welcome");
  w.innerHTML = `<div><div class="brand">Bữa Nhà</div><h1>Đặt mật khẩu mới</h1><p class="soft">Bạn vừa vào bằng mật khẩu tạm. Đặt mật khẩu của riêng bạn để tiếp tục.</p></div><form class="panel stack">${PW("new", "Mật khẩu mới", "new")}${PW("again", "Gõ lại mật khẩu mới", "new")}${SHOWPW}<div data-err role="alert"></div><button class="btn main">Lưu và tiếp tục</button></form><p><button class="link" data-out>Đăng xuất</button></p>`;
  wireAccount(w); wirePw(w.querySelector("form"), async () => { w.classList.remove("gate"); await start(); toast("Đã đặt mật khẩu mới."); });
}
// Quản trị viên làm việc ở /admin. Mã phiên chuyển sang sessionStorage, không ghi đè phiên đang có ở trang thực đơn.
function toAdmin(token) { sessionStorage.setItem("admin", token); location.replace("/admin"); }
// Chưa đăng nhập thì chỉ thấy màn hình này. Máy chủ cũng chặn mọi dữ liệu, không chỉ che ở giao diện.
function gate(kind, msg) {
  const reg = kind === "register", w = $("welcome"); closeSheet(); $("toast").classList.remove("on"); $("shell").hidden = true; $("main").innerHTML = ""; w.hidden = false; w.classList.add("gate");
  w.innerHTML = `<div><div class="brand">Bữa Nhà</div><h1>${reg ? "Tạo tài khoản" : "Đăng nhập"}</h1><p class="soft">Thực đơn món Việt hợp với sức và túi tiền của bạn.</p></div>${msg ? `<div class="msg">${esc(msg)}</div>` : ""}
    <form class="panel stack">${reg ? '<label class="f">Tên bạn<input name="name" autocomplete="nickname" maxlength="60"></label>' : ""}<label class="f">Tên đăng nhập<input name="username" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" required></label>${reg ? '<p class="sm soft">Chữ thường không dấu, số và . _ - (từ 3 ký tự)</p>' : ""}
    <label class="f">Mật khẩu${reg ? " (từ 6 ký tự)" : ""}<input name="password" type="password" autocomplete="${reg ? "new" : "current"}-password" maxlength="200" required></label>${SHOWPW}<div data-err role="alert"></div><button class="btn main">${reg ? "Tạo tài khoản" : "Đăng nhập"}</button></form>
    <p>${reg ? "Đã có tài khoản?" : "Chưa có tài khoản?"} <button class="link" data-other>${reg ? "Đăng nhập" : "Tạo tài khoản"}</button></p>${reg ? "" : '<p class="sm soft">Quên mật khẩu? Nhờ người quản lý ứng dụng cấp mật khẩu tạm.</p>'}`;
  const f = w.querySelector("form"), btn = f.querySelector(".btn"); w.querySelector("[data-other]").onclick = () => gate(reg ? "login" : "register");
  f.querySelector("[data-show]").onchange = e => { f.password.type = e.target.checked ? "text" : "password"; };
  f.onsubmit = async e => { e.preventDefault(); btn.disabled = true;
    try { const r = await api("/api/auth/" + kind, { ...(reg ? { name: f.elements.name.value } : {}), username: f.username.value.trim().toLowerCase(), password: f.password.value }); if (r.me.role === "admin") return toAdmin(r.token); LS.set("token", r.token); LS.del("uid"); w.classList.remove("gate"); await start(); if (r.kept) toast("Đã tạo tài khoản. Thực đơn cũ của bạn vẫn còn."); }
    catch (x) { btn.disabled = false; if (x.gate) return; const h = w.querySelector("[data-err]"); h ? h.innerHTML = `<div class="msg bad">${esc(x.message)}</div>` : toast(x.message); } };
  f.elements[0].focus();
}

// ================================================================ điều hướng
const V = { "thuc-don": vMenu, "di-cho": vShop, "nhat-ky": vLog, "ho-so": vMe }; let last;
async function route() {
  const k = V[location.hash.slice(2)] ? location.hash.slice(2) : "thuc-don", m = $("main");
  $$("[data-nav]").forEach(a => { a.classList.toggle("on", a.dataset.nav === k); a.dataset.nav === k ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  $("account").innerHTML = `<span>${esc(ME.name || ME.username)}</span>${ME.is_admin ? '<a href="/admin">Trang quản trị</a>' : ""}<button class="link" data-out style="text-align:left">Đăng xuất</button>`; wireAccount($("account"));
  const open = $$(".dish[open]", m).map(d => d.querySelector(".n").firstChild.textContent);
  try { await V[k](m); } catch (e) { m.innerHTML = `<div class="panel empty"><h2>Chưa tải được trang này</h2><p class="soft">${esc(e.message)}</p></div>`; }
  if (last === k) $$(".dish", m).forEach(d => { if (open.includes(d.querySelector(".n").firstChild.textContent)) d.open = true; }); else scrollTo(0, 0);
  last = k;
}
$("main").addEventListener("click", e => { const b = e.target.closest("[data-do]"), d = e.target.closest("[data-day]"); if (b) { e.preventDefault(); run(() => DO[b.dataset.do](b)); } else if (d) { SEL = d.dataset.day; route(); } });
addEventListener("hashchange", () => { if (!$("shell").hidden) route(); });
async function start() {
  if (!LS.get("token")) return gate("login");
  if (!META) { META = await api("/api/meta"); $("ingList").innerHTML = META.ingredients.map(i => `<option value="${esc(i.name)}">`).join(""); }
  ME = await api("/api/me"); DAYS = {}; SEL = today();
  if (ME.is_admin && !ME.profile.sex) { const t = LS.get("token"); LS.del("token"); return toAdmin(t); }   // tài khoản chỉ để quản trị
  if (!ME.profile.sex) return welcome();
  ME.profile = { ...DEF, ...ME.profile }; await loadDays(week7());
  $("welcome").hidden = true; $("shell").hidden = false; await route();
}
(async () => { try { await start(); } catch (e) { if (e.gate) return; document.body.innerHTML = `<div class="empty"><h1>Chưa mở được ứng dụng</h1><p>${esc(e.message)}</p><p><button class="btn" data-out>Đăng xuất</button></p></div>`; wireAccount(document.body); } })();
