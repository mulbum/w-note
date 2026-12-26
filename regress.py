#!/usr/bin/env python3
"""업무 노트 앱 자동 검사.
사용: python3 regress.py 앱파일.html [--old 이전파일.html] [--shot 폴더]
앱 원본은 바꾸지 않고, 임시 사본을 가상 휴대폰 화면(크로미움)에서 열어 검사한다.
비밀번호·전화번호 값은 출력하지 않는다."""
import sys, os, re, json, tempfile, traceback
from playwright.sync_api import sync_playwright

args = sys.argv[1:]
def opt(n):
    if n in args:
        i = args.index(n); v = args[i+1]; del args[i:i+2]; return v
OLD, SHOT = opt("--old"), opt("--shot")
SRC = args[0]
BOOT = '/* ───────── boot ───────── */'
HOOK = 'window.__d=function(){return data};window.__open=function(id){openItem(id)};window.__gh=ghBuild;window.__study=openStudy;window.__tr=function(){return {T:TRAINS,TT:TT,S:STP,S2:STP2,P:PRE}};\n'
TMP = tempfile.mkdtemp()
def prep(path, name):
    s = open(path, encoding='utf8').read()
    assert s.count(BOOT) == 1, "앱 시작 표시를 못 찾음"
    p = os.path.join(TMP, name); open(p, 'w', encoding='utf8').write(s.replace(BOOT, HOOK + BOOT)); return 'file://' + p
RAW = open(SRC, encoding='utf8').read()
URL = prep(SRC, 'new.html')
R = []
def ck(name):
    def deco(fn):
        try: r = fn(); ok, msg = (r is None or r is True), ('' if r in (None, True) else str(r))
        except Exception as e: ok, msg = False, type(e).__name__ + ': ' + str(e).split('\n')[0][:200]
        R.append((ok, name, msg)); print(('통과 ' if ok else '실패 ') + name + ('' if ok else '  → ' + msg[:400])); return fn
    return deco

with sync_playwright() as p:
    br = p.chromium.launch(); errs = []
    def new(url=URL, w=375, h=812, at=None, dark=False):
        c = br.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, has_touch=True, is_mobile=True,
                           timezone_id='Asia/Seoul', locale='ko-KR', color_scheme='dark' if dark else 'light', accept_downloads=True)
        g = c.new_page(); g.on('pageerror', lambda e: errs.append(str(e)[:200])); g.set_default_timeout(5000)
        if at: g.clock.install(time=at)
        g.goto(url)
        if at: g.clock.run_for(1200)
        else: g.wait_for_timeout(800)
        return g
    g = new(); W = lambda ms=350: g.wait_for_timeout(ms)
    items = g.evaluate("()=>__d().items"); I = {i['id']: i for i in items}; groups = {x['id'] for x in g.evaluate("()=>__d().groups")}
    def op(i, ms=30): g.evaluate("i=>__open(i)", i); W(ms)
    def fresh(): g.reload(); W(800)
    def sheet(): return g.evaluate("()=>document.getElementById('sw').classList.contains('show')")
    def menu(k): g.click('#menuBtn'); W(); g.click(f'.mi[data-k="{k}"]'); W(700)
    def strs(v):
        if isinstance(v, str): yield v
        elif isinstance(v, dict):
            for x in v.values(): yield from strs(x)
        elif isinstance(v, list):
            for x in v: yield from strs(x)

    print('── 내용')
    @ck('항목이 90개 이상 있음')
    def _(): return len(items) >= 90 or len(items)
    @ck('항목 id가 겹치지 않음')
    def _(): return len(I) == len(items) or '겹침'
    @ck('모든 항목의 분류가 있음')
    def _(): return [i['id'] for i in items if i['group'] not in groups] or None
    @ck('모든 항목에 제목이 있음')
    def _(): return [i['id'] for i in items if not (i.get('title') or '').strip()] or None
    @ck('묶음 탭이 실제 항목을 가리키고 이름 수가 맞음')
    def _(): return [i['id'] for i in items if i.get('hub') and (any(x not in I for x in i['hub']) or len(i.get('hubn') or []) != len(i['hub']))] or None
    @ck('탭 안 항목의 상위 묶음이 있음')
    def _(): return [i['id'] for i in items if i.get('under') and (i['under'] not in I or i['id'] not in (I[i['under']].get('hub') or []))] or None
    @ck('순서의 바로가기가 실제 항목을 가리킴')
    def _(): return [(i['id'], s['link']) for i in items for s in i.get('steps') or [] if s.get('link') and s['link'] not in I] or None
    @ck('빈 순서가 없음')
    def _(): return [i['id'] for i in items if any(not (s.get('t') or '').strip() for s in i.get('steps') or [])] or None
    @ck('깨진 글자가 없음')
    def _(): return [i['id'] for i in items if any(re.search('\ufffd|undefined|\\[object|NaN', t) for t in strs(i))] or None
    @ck('멘트의 {빈칸}이 묻는 칸과 맞음')
    def _():
        bad = []
        for i in items:
            ks = {a['k'] for a in i.get('ask') or []}
            ks |= {'성함', '전화번호'}  # 개인정보라 칸 없이 말로만 넣는 자리
            if i.get('ask'): bad += [(i['id'], m) for s in i.get('steps') or [] for t in s.get('say') or [] for m in re.findall(r'\{([^}]+)\}', t) if m not in ks]
        return bad or None
    @ck("'선임' 표현이 없음")
    def _(): return [i['id'] for i in items if any('선임' in t for t in strs(i))] or None
    @ck('04:30 오픈에 서부 일이 없음')
    def _(): return not any('서부' in t for t in strs(I['r-0430'])) or '남아 있음'
    @ck('받지 말 번호: 26개 이상 · 형식 맞음 · 중복 없음')
    def _():
        T = I['c-block']['tips']; N = [t.split(': ')[0] for t in T]
        bad = [k for k, t in enumerate(T, 1) if not re.match(r'^0\d{1,2}-\d{3,4}-\d{4}: \S', t)]
        return (len(T) >= 26 and len(set(N)) == len(N) and not bad) or f'{len(T)}개, 형식 틀린 줄 {bad}'

    print('── 화면')
    @ck('홈에 분류와 타일이 다 나옴')
    def _():
        n = g.locator('#hbody .tile').count(); want = sum(1 for i in items if not i.get('under')); return n == want or f'{n}/{want}'
    @ck('모든 항목이 열리고 제목이 보임')
    def _():
        bad = []
        for i in items:
            op(i['id'], 15); t = g.evaluate("()=>document.getElementById('page').innerText.replace(/[\\s\\u2060]/g,'')")
            # 묶음은 첫 탭이 열리므로 그 탭의 제목으로 확인
            x = I[i['hub'][0]] if i.get('hub') else i; first = re.sub(r'[\s\u2060]', '', x['title'])[:6]
            if len(t) < 15 or first not in t: bad.append(i['id'])
        return bad or None
    def wide(pg):
        o = []
        for i in items:
            pg.evaluate("i=>__open(i)", i['id']); pg.wait_for_timeout(15)
            if pg.evaluate("()=>{const P=document.getElementById('page');return P.scrollWidth>P.clientWidth+1||document.documentElement.scrollWidth>innerWidth+1}"): o.append(i['id'])
        return o or None
    @ck('375 화면에서 옆으로 안 넘침')
    def _(): return wide(g)
    @ck('320 작은 화면에서 옆으로 안 넘침')
    def _():
        q = new(w=320, h=640); r = wide(q); h = q.evaluate("()=>document.getElementById('home').scrollWidth>321"); q.context.close(); return r or (h and '홈 넘침') or None
    @ck('어두운 화면에서도 글자와 배경이 구분됨')
    def _():
        q = new(dark=True); q.evaluate("__open('g-angry')"); q.wait_for_timeout(500)
        r = q.evaluate("""()=>{const L=c=>{const m=c.match(/[\\d.]+/g).map(Number);const s=/^color\\(/.test(c)?1:255;return(.3*m[0]+.59*m[1]+.11*m[2])/s};
          const h=document.querySelector('#page h1')||document.querySelector('#page h2');let b=h;while(b&&/rgba\\(0, 0, 0, 0\\)|transparent/.test(getComputedStyle(b).backgroundColor))b=b.parentElement;
          return Math.abs(L(getComputedStyle(h).color)-L(b?getComputedStyle(b).backgroundColor:'rgb(255,255,255)'))}""")
        q.context.close(); return r > .4 or f'명암 차이 {r:.2f}'
    @ck('확대 막기 설정이 있음')
    def _(): return ('user-scalable=no' in RAW and 'maximum-scale=1' in RAW) or '없음'

    print('── 동작')
    fresh()
    @ck('타일 누르면 열리고 뒤로 가면 홈')
    def _():
        g.click('.tile[data-id="h-call"]'); W(500); a = g.evaluate("location.hash"); g.go_back(); W(600); b = g.evaluate("location.hash")
        return (a.startswith('#s-') and not b.startswith('#s-')) or (a, b)
    @ck('묶음 탭 전환')
    def _():
        op('h-angry', 500); g.click('[data-hubp="h-angry|g-mind"]'); W(500); return I['g-mind']['title'].replace(' ', '')[:6] in re.sub(r'[\s\u2060]', '', g.inner_text('#page')) or '안 바뀜'
    @ck('스크롤해도 위쪽 줄(뒤로·고치기) 위로 겹쳐 나오는 것이 없음')
    def _():
        bad = []
        def over(tag):
            # 위쪽 줄 자리를 촘촘히 짚어서, 위쪽 줄이 아닌 것이 잡히면 겹친 것
            x = g.evaluate("""()=>{const P=document.getElementById('page'),n=P.querySelector('.pnav');if(!n)return null;const r=n.getBoundingClientRect();
              for(let y=r.top+4;y<r.bottom-2;y+=8)for(let x=r.left+4;x<r.right-2;x+=12){const e=document.elementFromPoint(x,y);if(e&&P.contains(e)&&!n.contains(e))return e.className||e.tagName}return null}""")
            if x: bad.append((tag, str(x)[:30]))
        def sweep(tag, step):
            H = g.evaluate("()=>{const P=document.getElementById('page');return P.scrollHeight-P.clientHeight}"); y = step
            while y <= min(H, 1600): g.evaluate("y=>{document.getElementById('page').scrollTop=y}", y); W(20); over(tag); y += step
        for i in items: op(i['id'], 20); sweep(i['id'], 250)
        for iid, sel, val in [('g-route', '#rtFind', '1204'), ('g-platform', '#pfIn', '1204')]:
            t = next((x['id'] for x in items if x.get('tool') == iid[2:]), None)
            for typing in (True, False):
                op(t, 400); g.fill(sel, val); W(300)
                if not typing: g.evaluate("()=>document.activeElement.blur()"); W(300)
                shown = g.evaluate("()=>[...document.querySelectorAll('.fxclr,.pclr')].some(b=>b.offsetWidth)")
                if not shown: bad.append((t, '× 버튼이 안 보임'))
                sweep(t + (' 입력 중' if typing else ' 입력 뒤'), 12)
        return sorted(set(bad)) or None
    fresh()
    def find(q): g.fill('#q', q); W(400); return g.evaluate("()=>[...document.querySelectorAll('#hbody [data-id]')].map(x=>x.dataset.id)")
    @ck('검색: 유실물')
    def _(): return any(x.startswith(('l-', 'h-lost')) for x in find('유실물')) or '결과 없음'
    @ck('검색: 받지 말 번호 끝 4자리')
    def _():
        bad = 0
        for t in I['c-block']['tips']:
            find(t.split(': ')[0][-4:]); r = g.locator('#hbody .row[data-id="h-call"], #hbody .row[data-id="c-block"]')
            if not r.count(): bad += 1
        if bad: return f'{bad}개 안 나옴'
        r.first.click(); W(500); ok = g.locator('.bki').count() == len(I['c-block']['tips']); g.go_back(); W(500); return ok or '눌러도 번호 목록이 안 열림'
    @ck('검색: 열차번호로 타는 홈')
    def _(): find('1201'); return g.locator('.pfq').count() == 1 or '안 나옴'
    @ck('검색 지우면 홈으로')
    def _(): g.fill('#q', ''); W(400); return g.locator('#hbody .tile').count() > 20 or '안 돌아옴'
    @ck('순서 체크가 저장됨')
    def _():
        read = lambda: (re.search(r'(\d+)/4', re.sub(r'[\s\u2060]', '', g.inner_text('#page')).split('순서')[-1]) or [0, '?'])[1]
        op('r-0430', 500); g.get_by_text('화장실 불 켜기').first.click(); W(400); a = read(); fresh(); op('r-0430', 500); b = read(); return (a, b) == ('1', '1') or (a, b)
    @ck('유실물 입력: 숫자판으로 넣으면 멘트에 반영')
    def _():
        fresh(); op('l-call', 500)
        if not g.locator('.ai').count(): g.click('#askOn'); W(400)
        g.click('.ai[data-k="열차번호"]'); W(300)
        for d in '1201': g.locator('.kpad button', has_text=re.compile(f'^{d}$')).click()
        W(300); v = g.input_value('.ai[data-k="열차번호"]'); t = g.inner_text('#page').replace('\u2060', ''); return (v == '1201' and '1201열차' in re.sub(r'\s', '', t)) or v
    fresh()
    @ck('외우기 5가지가 다 열림')
    def _():
        g.evaluate("__study('order')"); W(500); bad = []
        for m in ['order', 'say', 'blank', 'fact', 'num']:
            g.click(f'#stM button[data-m="{m}"]'); W(200)
            if len(g.inner_text('#stB')) < 15 or g.locator('#stB .sxe').count(): bad.append(m)
        return bad or None
    @ck('외우기: 순서 맞추기를 끝까지 풀 수 있음')
    def _():
        g.click('#stM button[data-m="order"]'); W(200)
        for k in range(g.locator('#stO button').count()): g.click(f'#stO button[data-i="{k}"]')
        W(200); return '한 번에' in g.inner_text('#stF') or g.inner_text('#stF')
    fresh()
    @ck('항목 고치기가 저장되고 다시 열어도 남음')
    def _():
        r = g.evaluate("()=>{const x=__d().items.find(i=>i.id==='g-mind');return x.title}")
        op('g-mind', 500); g.get_by_role('button', name='고치기').first.click(); W(500); assert sheet(), '고치기 창이 안 열림'
        f = g.locator('#sheet input, #sheet textarea'); k = next(j for j in range(f.count()) if f.nth(j).input_value() == r)
        f.nth(k).fill(r + ' 검사'); g.click('#sheet .save'); W(1000); fresh()
        return g.evaluate("()=>__d().items.find(i=>i.id==='g-mind').title") == r + ' 검사' or '저장 안 됨'
    @ck('백업 내용을 붙여 넣으면 그대로 복원됨')
    def _():
        fresh(); g.evaluate("()=>{while(location.hash.startsWith('#s-')){history.back();break}}"); W(500); menu('restore'); n = g.evaluate("()=>{const d=JSON.parse(JSON.stringify(__d()));d.items=d.items.filter(i=>i.id!=='o-tour');document.getElementById('rtext').value=JSON.stringify(d);return d.items.length}")
        g.click('#rok'); W(900); return g.evaluate("()=>__d().items.length") == n or '복원 안 됨'
    @ck('잘못된 백업은 거절하고 내용을 지킴')
    def _():
        n = g.evaluate("()=>__d().items.length"); menu('restore'); g.fill('#rtext', '{"x":1}'); g.click('#rok'); W(300); r = g.evaluate("()=>__d().items.length") == n; g.click('#rcancel'); W(400); return r or '바뀜'
    @ck('다시 열어도 내용이 저절로 바뀌지 않음')
    def _():
        a = g.evaluate("()=>JSON.stringify(__d().items)"); fresh(); return a == g.evaluate("()=>JSON.stringify(__d().items)") or '달라짐'
    @ck('비밀번호 화면이 열림')
    def _(): g.click('#vaultBtn'); W(700); return len(g.inner_text('#page')) > 20 or '빈 화면'

    print('── 기차 시간표')
    @ck('모든 열차에 시각·정차역 자료가 있음')
    def _():
        X = g.evaluate("__tr()"); return [n for n in X['T'] if n not in X['TT'] or not (n in X['S'] or n in X['S2']) or n not in X['P']] or [n for n in X['TT'] if n not in X['T']] or None
    def full(at):
        q = new(at=at); q.evaluate("i=>__open(i)", next(x['id'] for x in items if x.get('tool') == 'route')); q.clock.run_for(800)
        q.click('#ttAll'); q.clock.run_for(500)
        r = q.evaluate("()=>{const o={on:[],off:[]};let k='on';document.querySelectorAll('#rtRes .tth,#rtRes [data-ttn]').forEach(e=>{if(e.dataset.ttn)o[k].push(+e.dataset.ttn);else if(e.textContent.includes('안 다니는'))k='off'});return o}")
        n = len(q.evaluate("__tr()")['TT']); q.context.close(); return set(r['on']), set(r['off']), n
    for day, on, off in [('2026-12-23', {1172, 1173, 1221}, {1101, 1102, 1223, 2551, 2552, 2521, 2522}), ('2026-12-25', {1101, 1102, 1223, 2551, 2552}, {1172, 1173, 1221}),
                         ('2026-12-26', {1101, 1102, 1223, 2551}, {1172, 1173, 1221}), ('2026-12-28', {1172, 1173, 1221, 2551}, {1101, 1102, 1223})]:
        @ck(f'전체 시간표 {day}: 다니는 열차가 맞고 빠진 열차가 없음')
        def _():
            a, b, n = full(day + 'T09:00:00+09:00'); return (on <= a and b == off and not a & b and len(a | b) == n and 1181 in a) or (sorted(on - a), sorted(b ^ off), len(a | b), n)
    @ck('공휴일에는 전철 시간표가 토·일·공휴일로 열림')
    def _():
        q = new(at='2026-12-25T09:00:00+09:00'); q.evaluate("__open('g-timetable')"); q.clock.run_for(600)
        t = q.locator('[data-ttd].on').first.get_attribute('data-ttd'); q.context.close(); return t == 'we' or t

    print('── 시간별 홈 카드')
    for at, want in [('2026-12-23T04:10:00+09:00', 'r-0430'), ('2026-12-22T23:00:00+09:00', 'r-2345')]:
        @ck(f'{at[11:16]}에 다음 할 일이 {want[2:4]}:{want[4:]} 루틴')
        def _():
            q = new(at=at); r = q.evaluate("()=>{const c=document.getElementById('nowCard');return c&&c.dataset.id}"); q.context.close(); return r == want or r

    print('── 깃허브용 파일')
    @ck('잠근 파일에 내용이 그대로 안 보이고, 비밀번호로 열림')
    def _():
        q = new(); pw = '검사용 파란 고래 종이컵 열두시'
        h = q.evaluate("p=>Promise.resolve(__gh(p))", pw); q.context.close()
        leak = [t for t in (I['g-angry']['title'], I['c-block']['tips'][0].split(': ')[0]) if t in h]
        if leak: return '잠기지 않은 내용이 보임'
        f = os.path.join(TMP, 'gh.html'); open(f, 'w', encoding='utf8').write(h)
        q = new('file://' + f); q.fill('#ghpw', '틀린 비밀번호 열다섯 글자 넘게'); q.click('#ghgo'); q.wait_for_timeout(2500)
        if q.locator('#hbody .tile').count(): return '틀린 비밀번호로 열림'
        q.fill('#ghpw', pw); q.click('#ghgo'); q.wait_for_selector('#hbody .tile', timeout=15000); n = q.locator('#hbody .tile').count(); q.context.close(); return n > 20 or n

    @ck('검사하는 동안 앱 오류가 없음')
    def _(): return sorted(set(errs)) or None

    if SHOT:
        os.makedirs(SHOT, exist_ok=True); q = new(); q.screenshot(path=SHOT + '/home.png')
    if OLD:
        q = new(prep(OLD, 'old.html')); A = {i['id']: i for i in q.evaluate("()=>__d().items")}
        print('── 이전과 비교: 추가', [k for k in I if k not in A], '· 삭제', [k for k in A if k not in I], '· 수정', [k for k in I if k in A and A[k] != I[k]])
    br.close()
bad = [n for ok, n, _ in R if not ok]
print(f'\n통과 {len(R)-len(bad)} / 실패 {len(bad)} (전체 {len(R)})'); sys.exit(1 if bad else 0)
