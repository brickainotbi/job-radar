# 每次執行：下載勞動部「台灣就業通」職缺開放資料，篩出台北市／新北市的行政類月薪職缺，更新 feed.json
import csv, io, json, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

SRC = 'https://apiservice.mol.gov.tw/OdService/download/A17000000J-030144-MKw'
WS = 'https://free.taiwanjobs.gov.tw/webservice_taipei/Webservice.ashx?zipno={}&count=1000'
ZIPS = ['100','103','104','105','106','108','110','111','112','114','115','116',  # 台北市
        '207','208','220','221','222','223','224','226','227','228','231','232','233','234','235','236','237','238','239','241','242','243','244','247','248','249','251','252','253',  # 新北市
        '300','302','303','304','305','306','307','308','310','311','312','313','314','315']  # 新竹市、新竹縣
KW = ['行政', '文書', '助理', '資料', '總務', '內勤', '庶務', '秘書', '駐點', '櫃台', '櫃檯', '總機', '接待', '會計', '出納', '人資', '人事', '採購', '法務', '客服', '倉管', '物流', '品管', '品保']
EXCLUDE = ['工讀', '兼職', '時薪', '美編', '助理教授', '廚藝', '美髮', '獸醫', '工程師']
MIN_TOP = 31000
TZ = timezone(timedelta(hours=8))

def fetch():
    req = urllib.request.Request(SRC, headers={'User-Agent': 'Mozilla/5.0 job-radar'})
    raw = urllib.request.urlopen(req, timeout=120).read()
    txt = raw.decode('utf-8-sig', errors='replace')
    try:
        d = json.loads(txt)
        if isinstance(d, dict):
            d = next((v for v in d.values() if isinstance(v, list)), [])
        return d
    except Exception:
        return list(csv.DictReader(io.StringIO(txt)))

def fetch_ws(z):
    import html
    import http.client
    txt = None
    for attempt in range(3):
        req = urllib.request.Request(WS.format(z), headers={'User-Agent': 'Mozilla/5.0 job-radar'})
        try:
            txt = urllib.request.urlopen(req, timeout=120).read().decode('utf-8', errors='replace'); break
        except http.client.IncompleteRead as e:
            print('zip', z, 'incomplete, retry', attempt + 1, flush=True); txt = (e.partial or b'').decode('utf-8', errors='replace')
        except Exception as e:
            print('zip', z, 'failed:', e, 'retry', attempt + 1, flush=True)
        time.sleep(3)
    if not txt: return []
    out = []
    for block in re.findall(r'<Data>(.*?)</Data>', txt, re.S):
        row = {}
        for k, v in re.findall(r'<([A-Z0-9_]+)[（(][^>]*?[）)]>(.*?)</\1', block, re.S):
            v = re.sub(r'^<!\[CDATA\[|\]\]>$', '', v.strip())
            row[k] = html.unescape(v)
        if row: out.append(row)
    return out

def num(v):
    try: return int(float(str(v).replace(',', '').strip()))
    except Exception: return None

def main():
    feed = json.load(open('feed.json', encoding='utf-8'))
    stations = [s['n'] for s in json.load(open('mrt.json', encoding='utf-8'))]
    stations.sort(key=len, reverse=True)
    try:
        rows = [{re.split(r'[（(]', str(k))[0].strip().upper(): v for k, v in r.items()} for r in fetch() if isinstance(r, dict)]
    except Exception as e:
        print('dataset failed:', e); rows = []
    print('dataset rows:', len(rows))
    with ThreadPoolExecutor(max_workers=6) as ex:
        for z, got in zip(ZIPS, ex.map(fetch_ws, ZIPS)):
            rows += got
            print('zip', z, len(got), flush=True)
    print('rows downloaded:', len(rows))
    out = []
    for r in rows:
        g = lambda k: str(r.get(k) or '').strip()
        title, comp = g('OCCU_DESC'), g('COMPNAME')
        area = g('CITYNAME').replace('臺', '台').replace('/', '')
        if area.startswith('新竹市新竹市'): area = '新竹市'
        cat = g('CJOB_NAME2')
        if not area.startswith(('台北市', '新北市', '新竹市', '新竹縣')): continue
        if area != '新竹市' and not re.match(r'\S{1,3}?[區市鎮鄉]', area[3:]): continue
        if g('SALARYCD') != '月薪': continue
        if '兼職' in g('WK_TYPE') or '部分工時' in g('WK_TYPE'): continue
        text = title + ' ' + cat
        if not any(k in text for k in KW) or any(k in title for k in EXCLUDE): continue
        lo, hi = num(g('NT_L')), num(g('NT_U'))
        if not lo: continue
        if (hi or lo) < MIN_TOP: continue
        url = g('URL_QUERY')
        if not url.startswith('https://'): continue
        d = g('TRANDATE')
        seen = f'{d[:4]}-{d[4:6]}-{d[6:8]}' if re.fullmatch(r'\d{8}', d) else d[:10]
        exp = g('EXPERIENCE')
        note = '；'.join(x for x in [g('WKTIME'), '經歷不拘' if exp in ('', '無', '不拘') else '經歷' + exp, '駐點' if ('駐' in title or '派駐' in title) else ''] if x)
        detail = title + ' ' + g('JOB_DETAIL')
        mrt = next((s for s in stations if (s + '站') in detail), None)
        m = re.match(r'(台北市|新北市|新竹市|新竹縣)\S{1,3}?[區市鎮鄉]', area)
        j = {'title': title, 'company': comp, 'area': m.group(0) if m else area,
             'min': lo, 'max': hi if hi and hi >= lo else None, 'source': '就業通', 'seen': seen,
             'note': note[:40], 'url': url}
        if mrt: j['mrt'] = mrt
        out.append(j)
    print('matched:', len(out), flush=True)
    if len(out) < 20:
        print('too few matches; keep old feed'); return
    old = feed.get('jobs', [])
    oldkeys = {(x['company'], x['title']) for x in old}
    cutoff = (datetime.now(TZ) - timedelta(days=365)).strftime('%Y-%m')
    merged, seenkeys = [], set()
    for j in out:
        k = (j['company'], j['title'])
        if k in seenkeys: continue
        seenkeys.add(k); j['isNew'] = k not in oldkeys; merged.append(j)
    merged.sort(key=lambda x: str(x.get('seen', '')), reverse=True)
    merged = merged[:2500]  # 上限只套用在就業通職缺
    try:  # 其他人力銀行（Claude 每日搜尋結果）
        extra = json.load(open('extra.json', encoding='utf-8'))
        extra = extra.get('jobs', []) if isinstance(extra, dict) else extra
    except Exception:
        extra = []
    for x in extra:
        if not isinstance(x, dict) or not x.get('company') or not x.get('title'): continue
        k = (x['company'], x['title'])
        if k in seenkeys or str(x.get('seen', ''))[:7] < cutoff: continue
        x['isNew'] = k not in oldkeys; merged.append(x); seenkeys.add(k)
    print('extra jobs:', len(extra), flush=True)
    for x in old:  # 其他來源（104、518、yes123…）一年內的職缺一律保留
        k = (x['company'], x['title'])
        if x.get('source') == '就業通' or k in seenkeys or str(x.get('seen', ''))[:7] < cutoff: continue
        x['isNew'] = False; merged.append(x); seenkeys.add(k)
    merged.sort(key=lambda x: str(x.get('seen', '')), reverse=True)
    feed['jobs'] = merged
    feed['updatedAt'] = datetime.now(TZ).isoformat(timespec='minutes')
    json.dump(feed, open('feed.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('new:', sum(1 for x in merged if x['isNew']), 'total:', len(feed['jobs']))

if __name__ == '__main__':
    main()
