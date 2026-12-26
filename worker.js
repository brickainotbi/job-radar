// 行政職缺雷達：即時轉接（Cloudflare Worker）
// 只轉接台灣就業通的公開職缺資料，篩選後回傳 JSON，並允許網頁跨來源讀取。
const WS = 'https://free.taiwanjobs.gov.tw/webservice_taipei/Webservice.ashx?zipno=';
const ZIPS = new Set(['100','103','104','105','106','108','110','111','112','114','115','116',
  '207','208','220','221','222','223','224','226','227','228','231','232','233','234','235','236','237','238','239','241','242','243','244','247','248','249','251','252','253',
  '300','302','303','304','305','306','307','308','310','311','312','313','314','315']);
const KW = ['行政','文書','助理','資料','總務','內勤','庶務','秘書','駐點','櫃台','櫃檯','總機','接待','會計','出納','人資','人事','採購','法務','客服','倉管','物流','品管','品保'];
const EXCLUDE = ['工讀','兼職','時薪','美編','助理教授','廚藝','美髮','獸醫','工程師'];
const MIN_TOP = 31000;
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Methods': 'GET', 'Content-Type': 'application/json; charset=utf-8' };

const unesc = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
const num = v => { const n = parseInt(String(v || '').replace(/,/g, ''), 10); return isNaN(n) ? null : n; };

function parse(xml) {
  const rows = [];
  for (const m of xml.matchAll(/<Data>([\s\S]*?)<\/Data>/g)) {
    const row = {};
    for (const f of m[1].matchAll(/<([A-Z0-9_]+)[（(][^>]*?[）)]>([\s\S]*?)<\/\1/g))
      row[f[1]] = unesc(f[2].trim().replace(/^<!\[CDATA\[/, '').replace(/\]\]>$/, '')).trim();
    rows.push(row);
  }
  return rows;
}

function pick(r, all) {
  const g = k => String(r[k] || '').trim();
  const title = g('OCCU_DESC'), company = g('COMPNAME');
  let area = g('CITYNAME').replace(/臺/g, '台').replace(/\//g, '');
  if (area.startsWith('新竹市新竹市')) area = '新竹市';
  if (!/^(台北市|新北市|新竹市|新竹縣)/.test(area)) return null;
  if (area !== '新竹市' && !/^\S{1,3}?[區市鎮鄉]/.test(area.slice(3))) return null;
  if (g('SALARYCD') !== '月薪') return null;
  if (/兼職|部分工時/.test(g('WK_TYPE'))) return null;
  const text = title + ' ' + g('CJOB_NAME2');
  if (!all && (!KW.some(k => text.includes(k)) || EXCLUDE.some(k => title.includes(k)))) return null;
  if (/工讀|時薪/.test(title)) return null;
  const lo = num(g('NT_L')), hi = num(g('NT_U'));
  if (!lo || (hi || lo) < MIN_TOP) return null;
  const url = g('URL_QUERY');
  if (!url.startsWith('https://')) return null;
  const d = g('TRANDATE');
  const seen = /^\d{8}$/.test(d) ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : d.slice(0, 10);
  const exp = g('EXPERIENCE');
  const note = [g('WKTIME'), ['', '無', '不拘'].includes(exp) ? '經歷不拘' : '經歷' + exp, /駐/.test(title) ? '駐點' : ''].filter(Boolean).join('；').slice(0, 40);
  const st = [...new Set([...(title + ' ' + g('JOB_DETAIL')).matchAll(/([一-鿿\/0-9A-Za-z]{1,8})站/g)].map(x => x[1]))].slice(0, 8);
  const m = area.match(/^(台北市|新北市|新竹市|新竹縣)\S{1,3}?[區市鎮鄉]/);
  return { title, company, area: m ? m[0] : area, min: lo, max: hi && hi >= lo ? hi : null, source: '就業通', seen, note, url, st, c1: g('CJOB_NAME1'), c2: g('CJOB_NAME2') };
}

// ---- 其他人力銀行：透過 Tavily 搜尋（免費額度），不直接連線人力銀行網站 ----
const SITES = [
  { src: '104', dom: 'www.104.com.tw', q: '104人力銀行', ok: /104\.com\.tw\/job\/\w+/ },
  { src: '1111', dom: 'www.1111.com.tw', q: '1111人力銀行', ok: /1111\.com\.tw\/job\/\d+/ },
  { src: '518', dom: 'www.518.com.tw', q: '518熊班', ok: /518\.com\.tw\/job-(?!index)\w+\.html/ },
  { src: 'yes123', dom: 'www.yes123.com.tw', q: 'yes123', ok: /yes123\.com\.tw\/wk_index\/job\.asp/i },
];
const REGIONS = ['台北市', '新北市', '新竹'];

function money(t) {
  if (/時薪|日薪/.test(t) && !/月薪/.test(t)) return null;
  const n = x => parseInt(String(x).replace(/[,，\s]/g, ''), 10);
  let m = t.match(/月薪\s*([\d,，]{5,7})\s*元?\s*(?:~|～|至|-|－|到)\s*([\d,，]{5,7})/);
  if (m) return [n(m[1]), n(m[2])];
  m = t.match(/月薪\s*([\d,，]{5,7})\s*元?\s*(?:以上|起)?/);
  if (m) return [n(m[1]), null];
  m = t.match(/(\d{2})[kK]\s*(?:~|-|至)\s*(\d{2})[kK]/);
  if (m) return [n(m[1]) * 1000, n(m[2]) * 1000];
  return null;
}
function placeOf(t) {
  const m = t.replace(/臺/g, '台').match(/(台北市|新北市|新竹市|新竹縣)\s*[-－]?\s*([一-鿿]{1,3}?[區市鎮鄉])?/);
  if (!m) return null;
  return m[1] + (m[2] && m[2] !== m[1] ? m[2] : '');
}
function dateOf(t) {
  const m = t.match(/(20\d\d)\s*[-\/.年]\s*(\d{1,2})\s*[-\/.月]\s*(\d{1,2})/);
  return m ? `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}` : null;
}
function bankJob(site, r) {
  if (!site.ok.test(r.url)) return null;
  const title0 = String(r.title || ''), body = String(r.content || '').replace(/\*\*/g, '');
  const own = body.split(/同性質職缺|適合你大展身手|其他人也看了|相關職缺|看過此職缺/)[0];
  const all = title0 + ' ' + own;
  let title = title0, company = '';
  if (site.src === '104') { const p = title0.split(/[｜|]/); title = p[0]; company = p[1] || ''; if (/人力銀行|^(台北市|新北市|新竹)/.test(company)) { const q = p[0].split(/\s*[-－]\s+/); title = q[0]; company = q[1] || ''; } }
  else if (site.src === 'yes123') { const p = title0.split(/[｜|]/); title = p[0]; company = p[1] || ''; }
  else if (site.src === '518') { const p = title0.replace(/^\(已徵到\)\s*/, '').split(/\s*-\s+/); if (/已徵到/.test(title0)) return null; title = p[0]; company = p[1] || ''; }
  else if (site.src === '1111') { const p = title0.split(/\s*[|｜]\s*/); if (p.length >= 3 && /人力銀行/.test(title0)) { title = p[0]; company = p[1]; } else { const m = body.match(/工作職缺\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|/); if (m) { title = m[1]; company = m[2]; } } }
  title = title.replace(/\s+/g, ' ').trim(); company = company.replace(/－.*$/, '').trim();
  if (!title || !company || company.length > 40) return null;
  if (!KW.some(k => title.includes(k)) || EXCLUDE.some(k => title.includes(k))) return null;
  if (/兼職|工讀|部分工時/.test(title)) return null;
  let salTxt = all, areaTxt = own;
  if (site.src === 'yes123') {
    const sm = own.match(/薪資待遇[：:]\s*([^·…]{0,40})/); if (!sm) return null; salTxt = sm[1];
    const am = own.match(/工作地點[：:]\s*([^·…\s]{3,20})/); areaTxt = am ? am[1] : title0.split(/[｜|]/).slice(-1)[0];
  }
  const sal = money(salTxt); if (!sal) return null;
  let [lo, hi] = sal; if (hi && hi < lo) hi = null;
  if (!lo || lo < 20000 || (hi || lo) < MIN_TOP) return null;
  const area = placeOf(areaTxt) || placeOf(title0); if (!area) return null;
  const dp = body.match(/datePosted"?\s*:\s*"([^"]+)"/), up = body.match(/(?:更新日期|職缺更新|更新日)[：:\s]*([^\s｜|，。]{6,14})/);
  const seen = (dp && dateOf(dp[1])) || (up && dateOf(up[1])) || dateOf(title0) || dateOf(own.slice(0, 160)) || (r.published_date && dateOf(r.published_date)) || '日期未標示';
  const bits = [];
  const sh = all.match(/日班\s*[\d:：]{4,5}\s*[~～\-－至]\s*[\d:：]{4,5}/); if (sh) bits.push(sh[0].replace(/\s+/g, ' '));
  if (/週休二日|周休二日|固定休六日/.test(all)) bits.push('週休二日');
  const ex = all.match(/工作經[歷驗][:：]\s*([^\s-]{1,6})/); if (ex) bits.push('經歷' + ex[1]);
  const st = [...new Set([...all.matchAll(/捷運([一-鿿\/0-9A-Za-z]{1,8})站/g)].map(x => x[1]))].slice(0, 4);
  return { title, company, area, min: lo, max: hi, source: site.src, seen, note: bits.join('；').slice(0, 40), url: r.url.split('?jobsource')[0], st };
}
async function tavily(key, query, dom) {
  const r = await fetch('https://api.tavily.com/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key },
    body: JSON.stringify({ query, search_depth: 'basic', max_results: 20, include_domains: [dom] }),
  });
  if (!r.ok) throw new Error('tavily ' + r.status);
  return (await r.json()).results || [];
}
const KWSETS = ['行政助理 行政人員', '總務 文書 櫃台 內勤'];
const REFRESH_MS = 24 * 3600e3, KEEP_DAYS = 45;
async function search(env) {
  const tasks = [];
  for (const s of SITES) for (const g of REGIONS) for (const k of KWSETS) tasks.push([s, `${s.q} ${g} ${k} 職缺`]);
  const out = new Map(); let ok = 0;
  await Promise.all(tasks.map(async ([s, q]) => {
    try { for (const r of await tavily(env.TAVILY_KEY, q, s.dom)) { const j = bankJob(s, r); if (j && !out.has(j.url)) out.set(j.url, j); } ok++; } catch (e) {}
  }));
  // 同一來源出現 3 筆以上薪資與地區完全相同的職缺，多半是誤抓到頁面上的推薦職缺，排除
  const cnt = {}, sig = j => [j.source, j.min, j.max, j.area].join('|');
  for (const j of out.values()) cnt[sig(j)] = (cnt[sig(j)] || 0) + 1;
  return { ok, jobs: [...out.values()].filter(j => cnt[sig(j)] < 3) };
}
async function refresh(env, store) {
  const now = Date.now();
  await env.BANKS.put('lock', String(now), { expirationTtl: 300 });
  const { ok, jobs } = await search(env);
  if (!ok) return store;
  const today = new Date(now + 8 * 3600e3).toISOString().slice(0, 10);
  const m = new Map((store.jobs || []).map(j => [j.url, j]));
  for (const j of jobs) m.set(j.url, { ...m.get(j.url), ...j, last: today, first: (m.get(j.url) || {}).first || today });
  const cut = new Date(now + 8 * 3600e3 - KEEP_DAYS * 864e5).toISOString().slice(0, 10);
  const next = { at: new Date(now).toISOString(), jobs: [...m.values()].filter(j => (j.last || today) >= cut) };
  await env.BANKS.put('store', JSON.stringify(next));
  return next;
}
async function banks(env, ctx) {
  const cache = caches.default, key = new Request('https://cache.job-radar/banks-v6');
  const hit = await cache.match(key);
  if (hit) return hit;
  if (!env.TAVILY_KEY || !env.BANKS) return new Response('{"error":"not configured"}', { status: 500, headers: CORS });
  let store = (await env.BANKS.get('store', 'json')) || { at: null, jobs: [] };
  const stale = !store.at || Date.now() - Date.parse(store.at) > REFRESH_MS;
  if (stale && !(await env.BANKS.get('lock'))) {
    if (!store.jobs.length) store = await refresh(env, store);   // 第一次：等搜尋完成
    else ctx.waitUntil(refresh(env, store));                    // 之後：先回舊資料，背景更新
  }
  const res = new Response(JSON.stringify({ at: store.at, jobs: store.jobs }), { headers: { ...CORS, 'Cache-Control': 'public, max-age=600' } });
  ctx.waitUntil(cache.put(key, res.clone()));
  return res;
}

export default {
  async fetch(req, env, ctx) {
    const u = new URL(req.url);
    if (req.method === 'OPTIONS') return new Response(null, { headers: CORS });
    if (u.pathname === '/banks') return banks(env, ctx);
    const zip = u.searchParams.get('zip'), all = u.searchParams.get('all') === '1';
    if (u.pathname !== '/ws' || !ZIPS.has(zip)) return new Response('{"error":"bad request"}', { status: 400, headers: CORS });
    const cache = caches.default, key = new Request('https://cache.job-radar/ws2' + (all ? '-all/' : '/') + zip);
    const hit = await cache.match(key);
    if (hit) return hit;
    let xml = '';
    for (let i = 0; i < 2 && !xml; i++) {
      try {
        const r = await fetch(WS + zip + '&count=1000', { headers: { 'User-Agent': 'Mozilla/5.0 job-radar' } });
        if (r.ok) xml = await r.text();
      } catch (e) {}
    }
    if (!xml) return new Response('{"error":"upstream"}', { status: 502, headers: CORS });
    const jobs = parse(xml).map(r => pick(r, all)).filter(Boolean);
    const res = new Response(JSON.stringify({ zip, at: new Date().toISOString(), jobs }), { headers: { ...CORS, 'Cache-Control': 'public, max-age=1200' } });
    ctx.waitUntil(cache.put(key, res.clone()));
    return res;
  }
};
