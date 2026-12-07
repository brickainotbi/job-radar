# 每次執行：下載勞動部「台灣就業通」職缺開放資料，篩出台北市／新北市的行政類月薪職缺，更新 feed.json
import csv, io, json, re, sys, urllib.request
from datetime import datetime, timedelta, timezone

SRC = 'https://apiservice.mol.gov.tw/OdService/download/A17000000J-030144-MKw'
KW = ['行政', '文書', '助理', '資料', '總務', '內勤', '庶務', '秘書', '駐點']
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

def num(v):
    try: return int(float(str(v).replace(',', '').strip()))
    except Exception: return None

def main():
    feed = json.load(open('feed.json', encoding='utf-8'))
    stations = [s['n'] for s in json.load(open('mrt.json', encoding='utf-8'))]
    stations.sort(key=len, reverse=True)
    rows = [{str(k).strip().upper(): v for k, v in r.items()} for r in fetch() if isinstance(r, dict)]
    print('rows downloaded:', len(rows))
    if rows: print('SAMPLE', json.dumps(rows[0], ensure_ascii=False)[:1500])
    from collections import Counter
    print('CITY', Counter(str(r.get('CITYNAME', ''))[:3] for r in rows).most_common(8))
    print('SAL', Counter(str(r.get('SALARYCD', '')) for r in rows).most_common(5))
    out = []
    for r in rows:
        g = lambda k: str(r.get(k) or '').strip()
        title, comp = g('OCCU_DESC'), g('COMPNAME')
        area = g('CITYNAME').replace('臺', '台')
        cat = g('CJOB_NAME2')
        if not area.startswith(('台北市', '新北市')) or not re.search(r'區', area): continue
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
        j = {'title': title, 'company': comp, 'area': re.match(r'(台北市|新北市)\S*?區', area).group(0),
             'min': lo, 'max': hi if hi and hi >= lo else None, 'source': '就業通', 'seen': seen,
             'note': note[:40], 'url': url}
        if mrt: j['mrt'] = mrt
        out.append(j)
    print('matched:', len(out))
    if len(out) < 5:
        print('too few matches; keep old feed'); return
    old = feed.get('jobs', [])
    oldkeys = {(x['company'], x['title']) for x in old}
    cutoff = (datetime.now(TZ) - timedelta(days=365)).strftime('%Y-%m')
    merged, seenkeys = [], set()
    for j in out:
        k = (j['company'], j['title'])
        if k in seenkeys: continue
        seenkeys.add(k); j['isNew'] = k not in oldkeys; merged.append(j)
    for x in old:  # 保留其他來源、一年內的職缺
        k = (x['company'], x['title'])
        if x.get('source') == '就業通' or k in seenkeys or str(x.get('seen', ''))[:7] < cutoff: continue
        x['isNew'] = False; merged.append(x); seenkeys.add(k)
    merged.sort(key=lambda x: str(x.get('seen', '')), reverse=True)
    feed['jobs'] = merged[:200]
    feed['updatedAt'] = datetime.now(TZ).isoformat(timespec='minutes')
    json.dump(feed, open('feed.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('new:', sum(1 for x in merged if x['isNew']), 'total:', len(feed['jobs']))

if __name__ == '__main__':
    main()
