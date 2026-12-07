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

function pick(r) {
  const g = k => String(r[k] || '').trim();
  const title = g('OCCU_DESC'), company = g('COMPNAME');
  let area = g('CITYNAME').replace(/臺/g, '台').replace(/\//g, '');
  if (area.startsWith('新竹市新竹市')) area = '新竹市';
  if (!/^(台北市|新北市|新竹市|新竹縣)/.test(area)) return null;
  if (area !== '新竹市' && !/^\S{1,3}?[區市鎮鄉]/.test(area.slice(3))) return null;
  if (g('SALARYCD') !== '月薪') return null;
  if (/兼職|部分工時/.test(g('WK_TYPE'))) return null;
  const text = title + ' ' + g('CJOB_NAME2');
  if (!KW.some(k => text.includes(k)) || EXCLUDE.some(k => title.includes(k))) return null;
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
  return { title, company, area: m ? m[0] : area, min: lo, max: hi && hi >= lo ? hi : null, source: '就業通', seen, note, url, st };
}

export default {
  async fetch(req, env, ctx) {
    const u = new URL(req.url);
    if (req.method === 'OPTIONS') return new Response(null, { headers: CORS });
    const zip = u.searchParams.get('zip');
    if (u.pathname !== '/ws' || !ZIPS.has(zip)) return new Response('{"error":"bad request"}', { status: 400, headers: CORS });
    const cache = caches.default, key = new Request('https://cache.job-radar/ws/' + zip);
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
    const jobs = parse(xml).map(pick).filter(Boolean);
    const res = new Response(JSON.stringify({ zip, at: new Date().toISOString(), jobs }), { headers: { ...CORS, 'Cache-Control': 'public, max-age=1200' } });
    ctx.waitUntil(cache.put(key, res.clone()));
    return res;
  }
};
