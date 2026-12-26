# 行政職缺推薦（jobs.html）每日更新：
#   中研院人才招募網 + 國科會求才訊息 + 台灣就業通開放資料 + 臺北市政府機關學校求職徵才網 + 台灣公益資訊中心
#   + 政大職涯平台 + 陽明交大、國北教大、北市大徵才公告 → 篩選、標註條件 → jobs-data.json
# 事求人（web3.dgpa.gov.tw）不接受國外主機連線，GitHub 上抓不到，所以沒有納入。
# 任何一個來源失敗時，保留上一次該來源還沒截止的職缺，不會讓網頁變空白。
import html, json, re, socket, time, unicodedata, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
NOW = datetime.now(TZ)
TODAY = NOW.strftime('%Y-%m-%d')
BASE = '2026-12-26'                     # 啟用日當天就有的職缺不算「新增」
UA = {'User-Agent': 'Mozilla/5.0 (compatible; job-radar; +https://brickainotbi.github.io/job-radar/jobs.html)'}
SINICA = 'https://www.sinica.edu.tw'
DISTRICTS = '中正 大同 中山 松山 大安 萬華 信義 士林 北投 內湖 南港 文山'.split()


_gai = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, f=0, *a, **k: _gai(h, p, socket.AF_INET, *a, **k)   # GitHub 執行環境沒有 IPv6


def get(url, data=None, tries=3, timeout=90):
    err = None
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=UA), timeout=timeout).read()
        except Exception as e:
            err = e
            time.sleep(3 * (i + 1))
    raise err


def clean(s):
    s = re.sub(r'<br\s*/?>|</p>|</li>|</div>', '\n', s or '')
    s = html.unescape(html.unescape(re.sub(r'<[^>]+>', '', s)))
    return re.sub(r'\n\s*\n+', '\n', re.sub(r'[ \t\r\u3000\xa0]+', ' ', s)).strip()


def short(s, n):
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) <= n: return s
    cut = s[:n]
    k = max(cut.rfind(c) for c in '。；;，、 ')
    return (cut[:k] if k > n * .5 else cut).rstrip('，、；; ') + '…'


def roc(s):
    """115/12/31、1151231、115年12月31日 → 2026-12-31"""
    m = re.search(r'(1\d\d)\s*[年/.\-]?\s*(\d{1,2})\s*[月/.\-]?\s*(\d{1,2})', str(s or ''))
    if not m: return ''
    y, mo, d = int(m[1]) + 1911, int(m[2]), int(m[3])
    return f'{y}-{mo:02d}-{d:02d}' if 1 <= mo <= 12 and 1 <= d <= 31 else ''


# ---------- 條件標註 ----------
def level(txt, strong, weak):
    """2 = 必要條件，1 = 有提到或加分，0 = 沒提到"""
    for m in re.finditer(strong, txt, re.I):
        if not re.search(r'尤佳|為佳|優先|加分|更佳', txt[m.start():m.end() + 14]): return 2
    return 1 if re.search(weak, txt, re.I) else 0


def tags(title, work, qual, extra=''):
    a = '\n'.join([title, work, qual, extra])
    wq = '\n'.join([title, work, qual])
    t = {
        'stat': level(wq, r'(熟悉|熟習|具備?|需|須|會|使用)[^。\n]{0,14}(SPSS|STATA|SAS|統計軟體)|統計分析|數據分析|資料分析|量化(研究|分析)', r'統計|SPSS|STATA|\bSAS\b'),
        'eng': level(wq, r'(英文|英語|外語)[^。\n]{0,14}(流利|良好|精通|能力佳|佳|溝通|聽說讀寫|聽、說)|(多益|TOEIC)[^。\n]{0,8}[5-9]\d\d|全民英檢|雙語', r'英文|英語|多益|TOEIC'),
        'acct': level(wq, r'會計|記帳|出納|帳務|結報', r'核銷|報帳|經費|採購|請款'),
        'social': level(wq, r'粉絲專頁|粉專|社群(媒體)?(經營|管理)|小編|美編|影音?剪輯|影片製作|平面設計|視覺設計', r'社群|文宣|行銷|網頁|文案|美工|設計'),
        'research': level(title + work, r'論文|文獻|研究助理|學術研究|實驗', r'研究'),
        'drive': int(bool(re.search(r'駕照|駕駛執照|開車|駕駛公務|自備[^。\n]{0,6}(車|交通工具)', a))),
        'trip': int(bool(re.search(r'出差|外勤|訪視|訪查|稽查|巡查', a))),
        'shift': int(bool(re.search(r'輪班|夜間|晚間|夜班|晚班|假日(出勤|值班|上班|輪值|活動)|例假日|輪值|輪休|排班', a))),
        'ot': int(bool(re.search(r'加班', a))),
        'sales': int(bool(re.search(r'業績|銷售|推銷|募款|招商|業務開發', wq))),
        'phone': int(bool(re.search(r'客服|櫃[檯台臺]|總機|接待|話務|為民服務|諮詢服務', wq))),
        'event': int(bool(re.search(r'活動|研習|工作坊|研討會|展覽', wq))),
        'it': int(bool(re.search(r'程式|系統(開發|管理|維護)|網路管理|資訊(安全|設備|系統)|資安|伺服器|Linux|Python', wq, re.I))),
        'heavy': int(bool(re.search(r'搬運|體力|粗重|清潔|環境整理|園藝|修繕', wq))),
        'care': int(bool(re.search(r'照顧|照護|學生輔導|個案|教保|特教', wq))),
    }
    st = bool(re.search(r'職務代理|代理人|職代|短聘|留職停薪|育嬰|娩假|產假|延長病假|臨時人員|短期', a))
    t['short'] = int(st)
    return {k: v for k, v in t.items() if v}


def orgs(name):
    o = []
    if '中央研究院' in name or '中研院' in name: o.append('sinica')
    if re.search(r'大學|學院(?!附設)|專科', name) and not re.search(r'醫院', name): o += ['school', 'univ']
    elif re.search(r'國民小學|國小|國民中學|國中|高級中等|高中|中學|小學|學校|幼兒園|家商|高職|高工|高商|工商', name): o.append('school')
    if re.search(r'醫院|衛生所|健康服務中心', name): o.append('hosp')
    if re.search(r'基金會|協會|學會|公會|促進會|社團法人|財團法人', name) and 'school' not in o and 'hosp' not in o: o.append('npo')
    return o


def district(txt):
    t = (txt or '').replace('臺', '台')
    m = re.search(r'(台北市|新北市)\s*[-－]?\s*([一-鿿]{2,3}?區)', t)
    if m: return m[1] + m[2]
    if re.search(r'台北市|^10-', t) or re.search('|'.join(d + '區' for d in DISTRICTS), t):
        m = re.search('(' + '|'.join(DISTRICTS) + ')區', t)
        return '台北市' + (m[0] if m else '')
    return '新北市' if '新北市' in t else ''


def salary(txt):
    """回傳 (碩士或下限金額, 顯示文字)"""
    t = re.sub(r'(?<=\d)[,，](?=\d{3})', '', txt or '')
    t = re.sub(r'(\d)萬(\d)[,，]?(\d{3})', r'\1\2\3', t)
    ok = lambda n: 28000 <= n <= 120000
    m = re.search(r'碩士[^\d\n]{0,18}(\d{5,6})(?!\d)', t)
    if m and ok(int(m[1])): return int(m[1]), f'{int(m[1]):,} 元起', '碩士級'
    m = re.search(r'(\d{5,6})\s*元?\s*(?:~|～|至|-|－|—|–|到)\s*(?:新[臺台]幣)?\s*(\d{5,6})\s*元?', t)
    if m and ok(int(m[1])) and int(m[2]) >= int(m[1]): return int(m[1]), f'{int(m[1]):,}–{int(m[2]):,} 元', ''
    for m in re.finditer(r'(\d{5,6})\s*元', t):
        if ok(int(m[1])): return int(m[1]), f'{int(m[1]):,} 元' + ('起' if re.search(r'^\s*(元)?\s*(起|以上)', t[m.end(1):m.end(1) + 5]) else ''), ''
    return 0, '薪資看公告', ''


def judge(j, title, work, qual, extra):
    """依自傳條件（統計碩士、26 年大學系辦行政）自動整理符合點、注意點與分數"""
    a = '\n'.join([title, work, qual, extra]); g = j['tg']; y, q, s = [], [], 0
    def Y(p, t, n):
        nonlocal s
        if p: y.append(t); s += n
    def Q(p, t, n=0):
        nonlocal s
        if p: q.append(t); s -= n
    Y(re.search(r'統計[^。\n]{0,12}(系|所|相關)', qual), '學歷條件有提到統計相關系所', 3)
    Y(re.search(r'(行政|秘書|學校|公部門|公務|計畫)[^。\n]{0,14}(經驗|經歷|資歷)', a), '看重行政或計畫工作經驗', 3)
    Y(re.search(r'公文|文書', a), '需要公文或文書處理能力', 2)
    Y(re.search(r'會議', work), '工作包含會議安排或紀錄', 1)
    Y(re.search(r'碩士', qual), '碩士學歷用得上', 2)
    Y(re.search(r'(不限|不拘)[^。\n]{0,4}(科系|系所)|(科系|系所)[^。\n]{0,3}(不限|不拘)', qual), '不限科系', 1)
    Y('school' in j['org'], '學校環境，與系辦工作相近', 2)
    Y(re.search(r'年資[^。\n]{0,8}(採計|敘薪|提敘)|採計[^。\n]{0,6}年資', a), '年資有機會採計', 1)
    if j['p'] >= 40000: s += 1
    Q(g.get('eng') == 2, '對英文能力有要求', 3); Q(g.get('stat') == 2, '會用到統計或資料分析')
    Q(g.get('short'), '職務代理或短期性質，先問清楚聘期', 3); Q(g.get('drive'), '提到駕照或開車', 3)
    Q(g.get('shift'), '可能要輪班、晚間或假日出勤', 2); Q(g.get('trip'), '可能要出差或外勤', 1)
    Q(g.get('social') == 2, '要經營社群或做設計', 1); Q(g.get('it'), '要處理資訊系統相關工作', 2)
    Q(g.get('heavy'), '可能有搬運、清潔等體力工作', 3); Q(g.get('care'), '包含照顧或輔導工作', 2)
    Q(g.get('sales'), '有業績、銷售或募款性質', 3); Q(g.get('ot'), '提到可能需要加班')
    dept = re.search(r'([^\s，。、；\n]{2,10}(?:、[^\s，。；\n]{2,10}){0,4})(?:等)?(?:相關)?(?:科系|系所)', qual)
    if dept and not re.search(r'統計|管理|商|不限|不拘|社會', dept[0]): Q(True, '有指定科系，請確認是否符合', 2)
    j['y'] = y[:4] or ['行政性質，詳見公告']; j['q'] = q[:4] or ['完整條件以原公告為準']
    j['r'] = short(qual, 240)
    j['sc'] = s; j['t'] = 2 if s >= 6 else 3
    return j


BAD_TITLE = r'教師|老師|教授|講師|護理|護士|醫師|醫事|藥師|藥劑|治療師|心理師|社工|社會工作|督導|營養|廚|司機|駕駛|清潔|保全|警衛|管理員|工友|技工|技士|工程|資訊|資安|程式|系統|網路|獸醫|教練|救生|教保|保育|托育|特教|助理員\(身|照顧|照服|學生事務創新|軍訓|校安|測量|法務|律師|土木|建築|機電|水電|實習|工讀|兼任|兼職|時薪|鐘點|博士後|研究員|稽查|巡查|隊員|消防|警察|約聘僱獸|外語|翻譯|編譯|audi|司儀|攝影|專業技術人員|行銷|公關|文創|餐飲|餐包|工務|經理$'
GOOD_TITLE = r'行政|助理|幹事|秘書|專員|組員|辦事|書記|文書|專案|計畫|事務|約僱|約聘|聘用|業務員|業務助理|佐理|臨時人員|管理師|庶務|總務|人事|出納|會計|採購'
RESERVED = r'(限|須具|需具|領有|持有|進用|保障)[^。\n]{0,14}(身心障礙|原住民)|(身心障礙|原住民)[^。\n]{0,10}(手冊|證明|身分|身份)?[^。\n]{0,6}(者?為限|專用|名額|職缺|進用|保障法)'


# ---------- 中研院 ----------
def sinica():
    base = SINICA + '/recruitment/53?pagenumber={}&Datas_Query.orderType=1&Datas_Query.orderKey=desc&pagesize=12'
    rows, n = {}, 1
    while n <= 30:
        page = html.unescape(get(base.format(n)).decode('utf-8', 'replace'))
        got = 0
        cards = list(re.finditer(r'<a\b[^>]*?recruitment_content/53/(\d+)[^>]*>(.*?)</a>', page, re.S | re.I))
        if n == 1: print('sinica page1 len', len(page), 'cards', len(cards), '|', re.sub(r'\s+', ' ', page[cards[0].start() - 60:cards[0].end() + 200]) if cards else '', flush=True)
        for k, m in enumerate(cards):
            if m[1] in rows: continue
            c = page[m.end():cards[k + 1].start() if k + 1 < len(cards) else m.end() + 6000]
            part = lambda h: clean((re.search(r'<div[^>]*class\s*=\s*["\']?' + h + r'\b[^>]*>(.*?)</div>', c, re.S | re.I) or ['', ''])[1])
            d = re.search(r'截止\s*[：:]\s*(\d{4})[-/](\d\d?)[-/](\d\d?)', c)
            rows[m[1]] = {'n': clean(m[2]), 'unit': part('h4'), 'w': part('h5'), 'd': f'{d[1]}-{int(d[2]):02d}-{int(d[3]):02d}' if d else ''}; got += 1
        if not got: break
        n += 1; time.sleep(.4)
    print('sinica list:', len(rows), 'pages:', n - 1, flush=True)
    if len(rows) < 40: raise RuntimeError('sinica list too short')
    pick = []
    for i, r in rows.items():
        a = r['n'] + ' ' + r['w']
        if re.search(r'博士後|研究員|研究學者|獸醫|學生|技術師|工讀|兼任|實習|工程師|資安|資訊|技轉|南部院區|Position|Postdoc|Faculty|勞務承攬|助教', r['n'], re.I): continue
        if re.search(r'細胞培養|小鼠|分子生物|Western|PCR|電力|空調|高壓電|顯微|田野採集|蛋白質|合成', r['w'], re.I): continue
        lab = re.search(r'細胞與個體|分子生物|基因體|生物醫學|生物多樣性|生物化學|生醫轉譯|化學研究所|植物|農業|物理|原子|地球|天文|環境變遷', r['unit'])
        if lab and not re.search(r'行政|會計|人事|秘書|圖書|總務|出納|專案管理', r['n']): continue
        if not re.search(r'行政|會計|人事|秘書|圖書|總務|庶務|出納|專案管理|調查|經費', a): continue
        pick.append((i, r))
    out = []
    for i, r in pick:
        try: f = sinica_detail(i)
        except Exception as e: print('sinica detail', i, e); continue
        time.sleep(.4)
        g = lambda *k: next((f[x] for x in f if any(y in x for y in k)), '')
        if re.search(r'臺南|台南|南部院區', g('工作地點') + r['n']): continue
        unit = g('單位') or r['unit'].split('-')[-1]
        extra = '\n'.join([g('工作時間'), g('待遇'), g('應徵注意事項')])
        title = re.sub(r'\s*\d+\s*人\s*$', '', r['n']).strip()
        p, pay, pn = salary(g('待遇'))
        j = {'id': 's' + i, 'sid': i, 'src': '中研院', 'n': title, 'u': '中研院' + unit.replace('中央研究院', ''), 'area': '台北市南港區',
             'p': p, 'pay': pay, 'pn': pn, 'd': g('截止日期')[:10] or r['d'], 'url': f'{SINICA}/recruitment_content/53/{i}',
             'w': short(g('工作內容') or r['w'], 130), 'doc': short(g('應備文件'), 110),
             'm': (re.search(r'[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', g('電子信箱')) or [''])[0], 'org': ['sinica']}
        j['tg'] = tags(title, g('工作內容') or r['w'], g('應徵資格'), extra)
        out.append(judge(j, title, g('工作內容') or r['w'], g('應徵資格'), extra))
    return rows, out


def sinica_detail(i):
    page = html.unescape(get(f'{SINICA}/recruitment_content/53/{i}').decode('utf-8', 'replace'))
    f = {}
    for k, v in re.findall(r'<span[^>]*>\s*([^<]{2,12}?)\s*</span>\s*<p[^>]*>(.*?)</p>', page, re.S | re.I): f.setdefault(clean(k), clean(v))
    if not any('工作內容' in k for k in f): raise RuntimeError('layout changed')
    return f


def zhash(s):
    h = 1469598103934665603
    for b in s.encode(): h = ((h ^ b) * 1099511628211) & 0xffffffffffff
    return h


# ---------- 國科會求才訊息：各大學、研究單位的專任助理與行政職 ----------
NSTC = 'https://www.nstc.gov.tw'


def all_dates(t):
    """找出文字中的日期（民國或西元），回傳 [(位置起, 位置迄, ISO)]"""
    out = []
    for m in re.finditer(r'(?<!\d)(20\d\d|1[12]\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})', t):
        y, mo, d = int(m[1]), int(m[2]), int(m[3]); y += 1911 if y < 1000 else 0
        if 1 <= mo <= 12 and 1 <= d <= 31: out.append((m.start(), m.end(), f'{y}-{mo:02d}-{d:02d}'))
    return out


def deadline(t):
    """逐句找收件截止日；提到聘期、到職的句子不算"""
    for x in re.split(r'[。；;\n]|(?<=[）)])\s', t):
        ds = all_dates(x)
        if not ds: continue
        key = re.search(r'截止|收件|報名|應徵|投遞|寄送|寄至|寄達|公告(期間|時間)|徵才期間', x)
        if re.search(r'聘任期間|聘用期間|聘期|僱用期間|起聘|計畫期|執行期|到職|到任|任職|工作期間|服務期間', x) and not re.search(r'截止|收件|報名', x): continue
        if key or re.search(r'日\s*(\([^)]*\)|（[^）]*）)?\s*[^，,。]{0,8}(前|止)', x): return ds[-1][2]
    return ''


CAMPUS = {'政治大學': '文山區', '師範大學': '大安區', '灣大學': '大安區', '臺北教育大學': '大安區', '臺北科技大學': '大安區', '臺灣科技大學': '大安區', '台灣科技大學': '大安區', '陽明': '北投區',
          '東吳': '士林區', '文化大學': '士林區', '銘傳': '士林區', '實踐': '中山區', '大同大學': '中山區', '世新': '文山區', '臺北護理': '北投區', '臺北藝術': '北投區', '臺北醫學': '信義區', '臺北市立大學': '中正區'}


def nstc():
    links = {}
    for n in range(1, 16):
        u = f'{NSTC}/division/list/ba3d22f3-96fd-4adf-a078-91a05b8f0166?pageNum={n}&view_mode=listView&l=ch'
        page = html.unescape(get(u, tries=2, timeout=45).decode('utf-8', 'replace'))
        a = list(re.finditer(r'<a\b[^>]*href=["\']([^"\']*folksonomy/detail/[0-9a-f-]{30,}[^"\']*)["\'][^>]*>(.*?)</a>', page, re.S | re.I))
        if n == 1: print('nstc page1 len', len(page), 'links', len(a), flush=True)
        for m in a:
            t = clean(m[2]) or clean((re.search(r'title=["\']([^"\']+)', m[0]) or ['', ''])[1])
            links.setdefault(re.search(r'detail/([0-9a-f-]+)', m[1])[1], t)
        time.sleep(.5)
    print('nstc links:', len(links), flush=True)
    if len(links) < 15: raise RuntimeError('nstc too few')
    out, cut = [], (NOW - timedelta(days=60)).strftime('%Y-%m-%d')
    for i, t in links.items():
        if not re.search(r'專任助理(?!教授)|計畫助理|行政|專員|助理.{0,3}名|專案人員|計畫人員|研究助理', t): continue
        if re.search(r'中央研究院|中研院', t): continue      # 由中研院招募網提供，避免重複
        if re.search(r'工讀|學生|教授|教師|博士後|講師|兼任|實驗室|生技|生醫|醫學|細胞|化學|物理|材料|機械|電機|藥|護理|生命科學|農|獸醫|海洋|資工|工程', t): continue
        try: page = html.unescape(get(f'{NSTC}/folksonomy/detail/{i}?l=ch', tries=2, timeout=45).decode('utf-8', 'replace'))
        except Exception as e: print('nstc detail', i, e); continue
        time.sleep(.5)
        x = clean(re.sub(r'<(script|style|header|footer|nav)\b.*?</\1>', '', page, flags=re.S | re.I))
        h = re.sub(r'^\s*20\d\d[-/]\d\d?[-/]\d\d?\s*', '', t)[:16]
        k = x.rfind(h); x = x[k:] if k > 0 else x
        x = re.split(r'相關連結|106214|國科會logo|更新日期\s*[:：]', x)[0]
        up = re.search(r'(?:發佈日期|更新日期)\s*[:：]\s*(20\d\d)[-/](\d\d?)[-/](\d\d?)', clean(page))
        seen = f'{up[1]}-{int(up[2]):02d}-{int(up[3]):02d}' if up else TODAY
        d = deadline(x)
        if (d and d < TODAY) or (not d and seen < cut): continue
        area = district(x) or district(t)
        if not area and re.search(r'臺灣大學|台灣大學|臺北|台北|政治大學|師範大學|陽明|東吳|世新|實踐|中研院|中央研究院|文化大學|銘傳', t): area = '台北市'
        if area == '台北市':
            area += next((v for k, v in CAMPUS.items() if k in t), '')
        if not re.match('台北市|新北市', area): continue
        org = re.search(r'((?:國立|私立|臺北市立|台北市立|財團法人)?[\u4e00-\u9fff]{2,10}?(?:大學|研究院|基金會|學院|中心|醫院))', t)
        p, pay, pn = salary(x)
        work = (re.search(r'工作(?:內容|項目|說明|職掌)[^\n：:]{0,6}[：:】\]]*\s*(.{10,400}?)(?=\n?[^\n]{0,6}(?:資格|徵求條件|應徵條件|條件|待遇|薪資|工作地點|應徵方式)|$)', x, re.S) or ['', x])[1]
        t = re.sub(r'^\s*20\d\d[-/]\d\d?[-/]\d\d?\s*', '', t)
        title = re.sub(r'^NSTC-求才訊息-', '', t)
        if org and title.startswith(org[1]): title = title[len(org[1]):].strip(' －-_【】') or title
        title = re.sub(r'^(誠徵|徵求|徵聘|招募|徵)\s*', '', title)
        j = {'id': 'n' + i[:12], 'src': '國科會', 'n': short(title, 46), 'u': org[1] if org else '大學或研究單位', 'area': area, 'p': p, 'pay': pay, 'pn': pn, 'd': d,
             'url': f'{NSTC}/folksonomy/detail/{i}?l=ch', 'w': short(work, 130), 'doc': '', 'm': (re.search(r'[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', x) or [''])[0]}
        j['org'] = orgs(t + (org[1] if org else '')) or ['school', 'univ']
        j['tg'] = tags(title, x, x)
        out.append(judge(j, title, x, x, ''))
    return out


# ---------- 台灣就業通：只取學校、醫院、基金會、協會與機關 ----------
def twjobs():
    import update as U
    zips = [z for z in U.ZIPS if not z.startswith('3')]
    with ThreadPoolExecutor(max_workers=5) as ex: rows = [r for got in ex.map(U.fetch_ws, zips) for r in got]
    print('taiwanjobs rows:', len(rows), flush=True)
    if len(rows) < 100: raise RuntimeError('taiwanjobs too few')
    cut = (NOW - timedelta(days=60)).strftime('%Y%m%d'); out, seen = [], set()
    for r in rows:
        g = lambda k: str(r.get(k) or '').strip()
        title, org = g('OCCU_DESC'), g('COMPNAME')
        o = orgs(org) or (['gov'] if re.search(r'公所|政府|委員會|[^份]有?限?處$|中央研究院', org) and '公司' not in org else [])
        if not o or '公司' in org: continue
        area = district(g('CITYNAME').replace('/', ''))
        if not area or g('SALARYCD') != '月薪' or re.search(r'兼職|部分工時', g('WK_TYPE')): continue
        work = clean(g('JOB_DETAIL'))
        if re.search(BAD_TITLE, title) or not re.search(GOOD_TITLE, title + g('CJOB_NAME2')): continue
        if re.search(RESERVED, title + '\n' + work): continue
        lo, hi = U.num(g('NT_L')) or 0, U.num(g('NT_U')) or 0
        if max(lo, hi) < 33000 or re.sub(r'\D', '', g('TRANDATE'))[:8] < cut: continue
        if (org, title) in seen or not g('URL_QUERY').startswith('https://'): continue
        seen.add((org, title))
        exp = g('EXPERIENCE'); extra = '\n'.join([g('WKTIME'), '經歷' + exp])
        j = {'id': 't' + format(zhash(g('URL_QUERY')), 'x'), 'src': '就業通', 'n': title, 'u': org, 'area': area, 'p': lo,
             'pay': f'{lo:,}–{hi:,} 元' if hi > lo else f'{lo:,} 元起', 'pn': '', 'd': '', 'url': g('URL_QUERY'), 'w': short(work or title, 130), 'doc': '', 'm': '', 'org': o}
        j['tg'] = tags(title, work, '', extra)
        judge(j, title, work, work, extra)
        if exp and exp not in ('無', '不拘'): j['q'] = ([f'要求經歷{exp}'] + [x for x in j['q'] if '原公告' not in x])[:4]
        if j['sc'] >= -1: out.append(j)
    return out


# ---------- 其他公開徵才網站 ----------
DBG = {}
SKIP2 = r'錄取|從缺|結果|已徵得|停止|教授|教師|院長|主任遴選|所長|系主任|工讀|實習|兼職|兼任|時薪|博士後|研究員|志工|活動公告'


def table_rows(page):
    """<tr> → [(各欄文字, 連結清單)]"""
    for m in re.finditer(r'<tr\b.*?</tr>', page, re.S | re.I):
        cells = [clean(c) for c in re.findall(r'<td\b[^>]*>(.*?)</td>', m[0], re.S | re.I)]
        if cells: yield cells, [html.unescape(h) for h in re.findall(r'href\s*=\s*["\']([^"\']+)', m[0], re.I)], m[0]


def iso(s):
    m = re.search(r'(20\d\d)\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})', s or '')
    return f'{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}' if m else roc(s)


def body(page):
    return clean(re.sub(r'<(script|style|header|footer|nav|noscript)\b.*?</\1>', '', page, flags=re.S | re.I))


def section(x, keys, n=400):
    m = re.search(r'(?:%s)[^\n：:]{0,6}[：:】\]\n]\s*(.{8,%d}?)(?=\n[^\n]{0,8}(?:資格|條件|待遇|薪資|地點|應徵|聯絡|福利|期間|時間)|$)' % (keys, n), x, re.S)
    return m[1].strip() if m else ''


def make(i, src, title, unit, area, d, url, txt, work='', org=None):
    p, pay, pn = salary(txt)
    work = work or section(txt, '工作內容|工作項目|工作職掌|工作說明|職務說明') or title
    j = {'id': i, 'src': src, 'n': short(title, 46), 'u': unit, 'area': area, 'p': p, 'pay': pay, 'pn': pn, 'd': d, 'url': url, 'w': short(work, 130), 'doc': '',
         'm': (re.search(r'[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', txt) or [''])[0], 'org': org or orgs(unit) or ['gov']}
    j['tg'] = tags(title, txt[:3000], txt[:3000])
    return judge(j, title, txt[:3000], txt[:3000], '')


def good(t):
    return re.search(GOOD_TITLE, t) and not re.search(BAD_TITLE, t) and not re.search(SKIP2, t)


def taipei():
    """臺北市政府機關學校求職徵才網：只取不需公務人員資格的約僱、聘用、臨時職缺"""
    base = 'https://job.gov.taipei/'
    page = get(base, tries=2, timeout=45).decode('utf-8', 'replace')
    rows = [x for x in table_rows(page) if len(x[0]) >= 6 and iso(x[0][0]) and iso(x[0][5])]
    k = page.find('function Show_File_Detail'); DBG['taipei'] = [len(rows), page[k:k + 700], re.findall(r'src="([^"]+\.js[^"]*)"', page)]
    tpl = re.search(r'function Show_File_Detail\((\w+)\)\s*\{(.*?)\}', page, re.S)
    if not rows: raise RuntimeError('taipei no rows')
    out = []
    for c, links, raw in rows:
        date, unit, grade, series, title, end = [unicodedata.normalize('NFKC', x) for x in c[:6]]
        title = re.sub(r'\(新臺幣[^)]*\)', '', title)
        if series not in ('', '無') or re.search(r'委任|薦任|簡任', grade): continue
        if re.search(BAD_TITLE, title) or not re.search(GOOD_TITLE, title) or re.search(r'身心障礙|原住民|訪視|心理|技佐|生活服務|工友', title): continue
        d = iso(end)
        if d < TODAY: continue
        fid = (re.search(r'Show_File_Detail\((\d+)\)', raw) or ['', ''])[1]
        u = next((urllib.parse.urljoin(base, h) for h in links if not h.lower().startswith(('javascript', '#'))), base)
        n = [int(x.replace(',', '')) for x in re.findall(r'(?<!\d)\d{2},?\d{3}(?!\d)', grade)]; n = [x for x in n if 28000 <= x <= 90000]
        pay = f'{min(n):,}–{max(n):,} 元' if len(n) > 1 and max(n) > min(n) else f'{n[0]:,} 元' if n else '薪資看公告'
        j = make('g' + format(zhash(unit + title + d), 'x'), '北市府', title, unit, district(unit) or ('台北市中正區' if '警察局' in unit else '台北市信義區' if re.search(r'^臺北市政府[^局處]{2,6}[局處]$', unit) else '台北市'), d, u, title + '\n' + grade, f'待遇：{grade}。工作內容請看原公告。' if grade else '工作內容請看原公告。', orgs(unit) or ['gov'])
        j['p'], j['pay'] = (min(n) if n else 0), pay
        j['y'] = ['公告沒有列職系，通常不需要公務人員資格'] + [x for x in j['y'] if '詳見公告' not in x][:3]
        if u == base: j['s'] = ''; j['q'] = ['到網站後用機關名稱找這筆職缺'] + j['q'][:3]
        out.append(j)
    return out


def npo():
    base, out, seen = 'https://www.npo.org.tw/', [], set()
    for n in range(1, 7):
        page = get(f'{base}fulltimelist.aspx?nowPage={n}&tid=144', tries=2, timeout=45).decode('utf-8', 'replace')
        items = []
        for c, _, raw in table_rows(page):
            h = re.search(r'''location\.href\s*=\s*['"]([^'"]*orgfulltime[^'"]+)''', html.unescape(raw))
            if h and len(c) >= 5: items.append((h[1], c[2], c))
        new = 0
        for h, t, c in items:
            h = urllib.parse.urljoin(base, html.unescape(h)); k = (re.search(r'serno=(\d+)', h) or ['', ''])[1]
            if not k or k in seen: continue
            seen.add(k); new += 1; t = re.sub(r'〔置頂〕', '', t).strip()
            if len(t) < 2 or not good(t) or not re.search(r'[台臺新]北', c[4]): continue
            try: x = body(get(h, tries=2, timeout=45).decode('utf-8', 'replace'))
            except Exception as e: print('npo detail', k, e); continue
            time.sleep(.4)
            if 'npo_d' not in DBG: DBG['npo_d'] = x[:1800]
            area = district(section(x, '工作地點|工作地區|地點', 80)) or district(c[4]) or '台北市'
            if re.search(RESERVED, t + '\n' + x[:3000]): continue
            unit = c[3]
            dl = deadline(x)
            if dl and dl < TODAY: continue
            out.append(make('p' + k, '公益資訊中心', t, unit, area, dl, h, x, org=['npo']))
        if not new: break
    if not seen: raise RuntimeError('npo no items')
    return out


def nccu():
    base, ids, out = 'https://cd.nccu.edu.tw', {}, []
    for n in range(0, 400, 20):
        page = get(f'{base}/job_list/{n}' if n else f'{base}/job', tries=2, timeout=45).decode('utf-8', 'replace')
        a = list(re.finditer(r'<a\b[^>]*href\s*=\s*["\'][^"\']*job/view/(\d+)["\'][^>]*>(.*?)</a>', page, re.S | re.I)); new = 0
        for k, m in enumerate(a):
            if m[1] in ids: continue
            ids[m[1]] = clean(m[2] + ' ' + page[m.end():a[k + 1].start() if k + 1 < len(a) else m.end() + 800]); new += 1
        if not new: break
        time.sleep(.3)
    if not ids: raise RuntimeError('nccu no items')
    cut = (NOW - timedelta(days=75)).strftime('%Y-%m-%d'); n = 0
    for i in sorted(ids, key=int, reverse=True):
        t = ids[i]
        if not re.search(r'[台臺新]北市', t) or re.search(r'實習|工讀|兼職', t) or not re.search(GOOD_TITLE, t): continue
        if n >= 90: break
        n += 1
        try: page = get(f'{base}/job/view/{i}', tries=2, timeout=45).decode('utf-8', 'replace')
        except Exception as e: print('nccu detail', i, e); continue
        time.sleep(.3); x = body(page)
        if '已停止招募' in x: continue
        f = lambda k: (re.search(k + r'\s*[：:]\s*([^\n]+)', x) or ['', ''])[1].strip()
        seen, unit = iso(f('刊登日期')), f('任職機構名稱')
        title = clean((re.search(r'<h[12][^>]*>(.*?)</h[12]>', page, re.S | re.I) or ['', ''])[1]) or t.split('\n')[0]
        if not seen or seen < cut or not unit or not good(title) or re.search(r'儲備|業務(專員|主管|管理師)|（AE）|\(AE\)|\bMA\b', title): continue
        end = re.search(r'(20\d\d-\d\d-\d\d)\s*截止', x); d = end[1] if end else ''
        area = district(f('工作地點'))
        if not area or (d and d < TODAY): continue
        j = make('c' + i, '政大職涯', title, unit, area, d, f'{base}/job/view/{i}', x, section(x, '工作內容'), orgs(unit) or ['co'])
        j['p'], j['pay'], j['pn'] = salary(f('薪資待遇'))
        if j['p'] >= 90000: j['p'], j['pay'] = 0, '薪資看公告'
        out.append(j)
    return out


def notices(src, unit, area, pages, pat):
    """大學公告頁：從標題挑出行政職，再讀內文"""
    base, out, seen, cut = pages[0], [], set(), (NOW - timedelta(days=60)).strftime('%Y-%m-%d')
    for u in pages:
        page = get(u, tries=2, timeout=45).decode('utf-8', 'replace')
        a = list(re.finditer(r'<a\b([^>]*?href\s*=\s*["\']([^"\']*' + pat + r'[^"\']*)["\'][^>]*)>(.*?)</a>', page, re.S | re.I))
        for m in a:
            h = urllib.parse.urljoin(u, html.unescape(m[2]))
            if h in seen: continue
            seen.add(h)
            t = max(clean(m[3]), html.unescape((re.search(r'title\s*=\s*["\']([^"\']+)', m[1]) or ['', ''])[1]), key=len)
            t = re.sub(r'\s+', ' ', t)
            if not re.search(r'徵|聘|職缺|求才', t) or not good(t) or re.search(r'實驗室|研究助理|研究所.{0,6}助理|生藥|儀器', t): continue
            near = clean(page[max(0, m.start() - 500):m.end() + 400]); ds = [iso(z) for z in re.findall(r'20\d\d[-/.]\d{1,2}[-/.]\d{1,2}', near)]
            if ds and max(ds) < cut: continue
            try: x = body(get(h, tries=2, timeout=45).decode('utf-8', 'replace'))
            except Exception as e: print(src, 'detail', e); continue
            time.sleep(.4); k = x.find(t[:12]); x = x[k:k + 5000] if k > 0 else x[:5000]
            up = [iso(z) for z in re.findall(r'20\d\d[-/.]\d{1,2}[-/.]\d{1,2}', x)]
            d = deadline(x)
            if (d and d < TODAY) or (not d and up and max(up) < cut) or re.search(RESERVED, t + '\n' + x): continue
            where = section(x, '工作地點|上班地點|服務地點|工作地址', 90)
            ar = district(where) or ('' if re.search(r'新竹|桃園|台南|臺南|高雄|六家|光復校區', where or x) else area)
            if not ar: continue
            d = d or next((all_dates(z)[-1][2] for z in re.findall(r'即日起[^\n]{0,24}止', x) if all_dates(z)), '')
            if d and d < TODAY: continue
            t2 = re.sub(r'^[【\[]?(徵才公告|徵才|公告|徵人啟[示事]|事務[一二]組)[】\]]?\s*[｜|:：]?\s*', '', t); t2 = re.sub(r'^(本校|' + unit + r')\s*(\(單位\))?\s*', '', t2)
            out.append(make('u' + format(zhash(h), 'x'), src, t2, unit, ar, d, h, x, org=['school', 'univ']))
    if not seen: raise RuntimeError(src + ' no links')
    return out


def nycu():
    b = 'https://infonews.nycu.edu.tw/index.php?SuperType=9&action=more&categoryid=all'
    return notices('陽明交大', '國立陽明交通大學', '台北市北投區', [b] + [f'{b}&pagekey={i}' for i in range(2, 5)], 'action=detail')


def ntue():
    return notices('國北教大', '國立臺北教育大學', '台北市大安區', ['https://www.ntue.edu.tw/p/403-1000-495-1.php?Lang=zh-tw'], r'/p/40[46]-')


def utaipei():
    return notices('北市大', '臺北市立大學', '台北市中正區', ['https://www.utaipei.edu.tw/p/422-1000-1059.php?Lang=zh-tw'], r'/p/40[46]-')


def main():
    try: old = json.load(open('jobs-data.json', encoding='utf-8'))
    except Exception: old = {'jobs': []}
    cur = json.load(open('curated-jobs.json', encoding='utf-8'))
    first = {j['id']: j.get('first', '') for j in old['jobs']}
    src, jobs, rows = [], [], None
    for name, fn in (('中研院', sinica), ('國科會', nstc), ('就業通', twjobs), ('北市府', taipei), ('公益資訊中心', npo), ('政大職涯', nccu), ('陽明交大', nycu), ('國北教大', ntue), ('北市大', utaipei)):
        try:
            got = fn()
            if name == '中研院': rows, got = got
            src.append({'n': name, 'ok': True, 'c': len(got), 'at': TODAY})
        except Exception as e:
            print(name, 'FAILED:', repr(e), flush=True)
            got = [j for j in old['jobs'] if j.get('src') == name]
            last = next((s.get('at', '') for s in old.get('sources', []) if s['n'] == name), '')
            src.append({'n': name, 'ok': False, 'c': len(got), 'at': last, 'err': repr(e)[:160]})
        print(name, 'matched:', len(got), flush=True); jobs += got
    have = {c['sid'] for c in cur if c.get('sid')}
    keep = []
    for c in cur:                                        # 精選：每天確認是否還在徵、截止日有沒有改
        if c.get('sid') and rows is not None:
            if c['sid'] not in rows: print('curated closed:', c['n']); continue
            c['d'] = rows[c['sid']]['d'] or c['d']
        if c.get('until', '9999') < TODAY: continue
        keep.append(c)
    jobs = keep + [j for j in jobs if j.get('sid') not in have]
    jobs = [j for j in jobs if not j['d'] or j['d'] >= TODAY]
    # 不同來源的同一個職缺只留一筆
    key = lambda j: re.sub(r'[\s（）()【】\[\]「」]|誠?徵(聘|求)?|臺|台|國立|財團法人|社團法人|\d+名', '', j['u'] + j['n'])[:40]
    uniq = {}
    for j in jobs: uniq.setdefault(key(j), j)
    jobs = list(uniq.values())
    lim, cnt, res = {'就業通': 80, '中研院': 60, '國科會': 60}, {}, []
    for j in sorted(jobs, key=lambda j: (j['t'], -(j.get('sc') or 99), j['d'] or '9999')):
        cnt[j['src']] = cnt.get(j['src'], 0) + 1
        if cnt[j['src']] > lim.get(j['src'], 999): continue
        j['first'] = first.get(j['id'], TODAY if old.get('base') else '')
        if j['first'] <= BASE: j['first'] = ''
        j['n'] = re.sub(r'[（(][^（()）]*https?://[^）)]*[）)]|https?://\S+', '', j['n']).strip(' *')
        res.append(j)
    if len(res) < 10: raise SystemExit('太少職缺，保留舊資料')
    json.dump({'base': 1, 'updatedAt': NOW.isoformat(timespec='minutes'), 'sources': src, 'dbg': DBG, 'jobs': res}, open('jobs-data.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('total:', len(res), 'new:', sum(j['first'] == TODAY for j in res))
    for j in res: print(j['t'], j.get('sc'), j['src'], j['area'], j['p'], j['d'], j['n'][:26], '|', j['u'][:22], '|', j['tg'], flush=True)


if __name__ == '__main__': main()
