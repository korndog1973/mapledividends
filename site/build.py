"""Static site generator: data/parsed.json -> dist/ . Pure Python + Jinja2."""
import json, os, re, shutil, datetime, statistics, collections, sys
from jinja2 import Environment, FileSystemLoader, select_autoescape
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST=os.path.join(ROOT,'dist'); SITE_URL=os.environ.get('SITE_URL','https://mapledividends.com')
TODAY=datetime.date.fromisoformat(os.environ['BUILD_DATE']) if os.environ.get('BUILD_DATE') else datetime.date.today()
def fresh_when(now=None):
    """'before the opening bell' only for a weekday build before 6:30am Pacific; every other build is 'after the close'."""
    from zoneinfo import ZoneInfo
    pt=ZoneInfo('America/Vancouver')
    now=datetime.datetime.now(pt) if now is None else (now.astimezone(pt) if now.tzinfo else now.replace(tzinfo=pt))
    if now.weekday()<5 and (now.hour,now.minute)<(6,30): return 'before the opening bell'
    return 'after the close'
START=os.environ.get("START","2025-07-01")
# Cloudflare Web Analytics (free, cookieless). The beacon token is public (it ships in every page); paste it here or set
# the CF_BEACON_TOKEN repo variable. Empty = no beacon.
BEACON_TOKEN=os.environ.get('CF_BEACON_TOKEN') or ''
# IndexNow key (Bing/Yandex/etc.). The key file site/static/<key>.txt is published at /<key>.txt.
US_REGS=None  # set by syrup.build_us: per-company U.S. declarations (Leaky Maple full-history pool)
CA_REGS=[]  # per-company TSX declarations (Leaky Maple full-history pool)
US_CHANGES=None  # set by syrup.build_us: Stars & Syrup raises/cuts for the Leaky Maple U.S. tab
INDEXNOW_KEY='898225b7cda0c6da25d61f8790afcf9d'
# Broker referral links shown in the "Start investing" box (home + company pages). Empty string = that broker isn't shown;
# if both are empty the box and the referral wording on the disclosure pages disappear.
MOOMOO_REF_URL='https://www.moomoo.com/ca/events/referral?global_content=%7B%22invite%22%3A77345465%7D'  # Craig's Dec 23 Canada invite
WEALTHSIMPLE_REF_URL = ''  # Personal referrals are now limited to people the referrer knows; only enable a separately authorized public partnership link.
WS_DISCLOSURE='Any opinions expressed in this content are solely my own and not the views or opinions of Wealthsimple. If you click on referral links in this piece and sign up for a Wealthsimple account I may receive a commission.'
MOOMOO_OFFER_ENDS=datetime.date(2027,1,10)  # Canadian December referral campaign
REFERRALS=[r for r in (
    dict(name='Moomoo',url=MOOMOO_REF_URL,blurb='Cash Sweep advertises a 6% annualized cash rebate on eligible idle CAD/USD cash up to C$10,000 during a qualifying Moomoo Engine trial or membership; 0% above the cap or without membership. <a href="/brokers/#moomoo-cash-sweep">See conditions and example →</a>',
         perk='6% annualized on eligible idle cash up to C$10,000 during qualifying Engine membership; terms apply',ends=MOOMOO_OFFER_ENDS,disclosure='Canadian residents who meet age and account requirements only. The invitation page may be unavailable in some locations. Check current terms in the app before registering.',
         paid='MapleDividends (CHASELIST) may receive a trading coupon or other referral reward if you qualify under the current promotion'),
    dict(name='Wealthsimple',url=WEALTHSIMPLE_REF_URL,blurb='Canadian investing app with TFSA, RRSP and FHSA accounts.',
         perk='Check current Wealthsimple referral eligibility and reward terms',ends=None,disclosure=WS_DISCLOSURE,
         paid='MapleDividends (CHASELIST) may receive a referral reward if eligible under the current terms'),
) if r['url'] and (not r['ends'] or TODAY<=r['ends'])]
env=Environment(loader=FileSystemLoader(os.path.join(ROOT,'site','templates')),autoescape=select_autoescape(['html']))
import zlib
def ref_pick(key):
    """One broker per page, rotated by a stable hash of the page key (ticker/path) so neighbouring pages differ."""
    return REFERRALS[zlib.crc32(str(key).encode())%len(REFERRALS)] if REFERRALS else None
env.globals['ref_pick']=ref_pick
from markupsafe import Markup, escape
def nbd(v):
    """Table date cells: keep 'Oct 30,' together so a narrow phone column wraps to 2 lines (Oct 30, / 2026), never 3."""
    return Markup(escape(str(v)).replace(' ','\u00a0',1))
env.filters['nbd']=nbd
def display_name(n):
    """Readable company names from SEC's index style: 'Toronto-Dominion Bank (The)' -> 'The Toronto-Dominion Bank',
    'Bank Of Commerce' -> 'Bank of Commerce', 'Services inc.' -> 'Services Inc.'. Display only; data files are untouched."""
    n=n.strip()
    if n.endswith(' (The)'): n='The '+n[:-6].strip()
    n=re.sub(r'(?<=\w) Of (?=\w)',' of ',n)
    n=re.sub(r'\binc\.$','Inc.',n)
    return n
def name_key(n): return n.lower().removeprefix('the ')
import seo
env.globals['breadcrumb_ld']=lambda path,leaf: seo.ld_breadcrumbs(SITE_URL,path,leaf)
def ticker_extras(c,Lh,regs,path,market='TSX'):
    """FAQ + Dataset/FAQPage JSON-LD + per-ticker OG card for a company page (facts already on the page only)."""
    t=c['ticker']; s=slug(t)
    up=sorted([r for r in regs if D(r['record'])>=TODAY],key=lambda r:r['record'])
    nxt=dict(up[0],amount_h=money(up[0]['amount'],up[0]['currency'])) if up else None
    faqs=seo.faq(c,Lh,nxt,dh)
    if nxt and t=='ENB' and market=='TSX':
        faqs[0]=(f"When is the next ENB ex-dividend date?",f"The latest declared record date is {dh(nxt['record'])}; this is also the expected TSX ex-dividend date under T+1. The declared dividend of {nxt['amount_h']} is scheduled for payment on {dh(nxt['pay'])}. Confirm with your broker.")
    # Dated, issuer-specific context; do not imply future dividends beyond the declared one.
    if market=='TSX' and t=='ENB':
        faqs.extend([
            ("What did Enbridge announce about its 2027 dividend?",
             "On December 2, 2026, Enbridge reported a 3.1% increase to C$1.00 per common share for the March 1, 2027 payment. This was its 32nd consecutive annual raise. C$4.00 is the annualized rate, not a promise of four future payments."),
            ("How does the 2027 dividend compare with Enbridge's cash-flow outlook?",
             "Management's December 2026 guidance for 2027 distributable cash flow (a non-GAAP measure) was C$5.90–6.30 per share. The C$4.00 annualized dividend equals about 63.5–67.8% of that range. That is a calculation from guidance, not actual earnings or a guarantee. Financing costs, regulatory decisions and project execution can affect future cash flow."),
            ("What would 100 Enbridge shares pay at the new quarterly rate?",
             "At C$1.00 per share, 100 shares eligible for the declared March payment would receive C$100 before applicable taxes. Future payments can change, and the stock price can rise or fall."),
        ])
    og=f"/og/{'us-' if market!='TSX' else ''}{s}.png"
    seo.og_image(os.path.join(DIST,og.strip('/')),f"{t} dividend dates" if market=='TSX' else f"{t} dividend dates {TODAY.year}",[c['name'][:44],f"Latest: {Lh['amount_h']} · ex-date {Lh['ex_h']}",f"Pay date {Lh['pay_h']} · {Lh['freq']}"],'mapledividends.com · from company filings')
    srcs=list(dict.fromkeys(r['source'] for r in regs))
    return dict(faqs=faqs,ld=seo.ld_company(SITE_URL,path,c,Lh,faqs,srcs,TODAY.isoformat(),market),og_image=og,og_alt=f"{c['name']} ({t}) latest dividend {Lh['amount_h']}, ex-date {Lh['ex_h']}",crumb=t)
D=datetime.date.fromisoformat
def short_name(n):
    """Searcher-friendly name for titles: drop a leading 'The' and legal suffixes (display only)."""
    n=re.sub(r'^The\s+','',n.strip())
    for _ in range(2): n=re.sub(r',?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Limited|Ltd\.?|Co\.?|Company|plc|PLC|S\.A\.|N\.V\.|Trust|Fund)$','',n).strip()
    return n
def seo_title(name,t,year=None):
    # TSX pages stay evergreen across December/January, and use common bank names
    # where the legal name is less familiar. The issuer/ticker stays explicit.
    sn=({'CM':'CIBC','BNS':'Scotiabank','TD':'TD Bank'}.get(t) if year is None else None) or short_name(name)
    lead=sn if sn.upper()==t.upper() else f"{sn} ({t})"
    return f"{lead} dividend: ex-date, amount & history" if year is None else f"{lead} dividend {year}: next ex-dividend date, amount & history"
def seo_desc(name,t,Lh,fq,mkt,L_record,tail):
    nxt=D(L_record)>=TODAY
    f=(fq.lower()+' ') if fq and fq!='Not stated' else ''
    return (f"{short_name(name)} ({mkt}: {t}) latest declared {f}dividend: {Lh['amount_h']}. "
            f"{'Upcoming' if nxt else 'Latest'} ex-dividend date {Lh['ex_h']}; declared pay date {Lh['pay_h']}. {tail}")
def dh(d): d=D(d) if isinstance(d,str) else d; return d.strftime('%b %-d, %Y')
CUR_NOTE={'filing':"currency per the filing's general statement",'company':"currency per the company's other filings",'override':"currency from our company notes; this filing doesn't state it"}
def money(a,cur):
    s=f"{a:.6f}".rstrip('0'); s=s if len(s.split('.')[1])>=2 else f"{a:.2f}"
    return (f"US${s}" if cur=='USD' else f"C${s}" if cur=='CAD' else f"${s}")
def slug(t): return re.sub(r'[^a-z0-9]+','-',t.lower()).strip('-')
def unit_of(sn):
    s=sn.lower(); return 'unit' if re.search(r'per (?:trust |class [a-z] )?unit',s) else 'share'
def freq(c):
    regs=c['regular']; kw=regs[0].get('frequency_kw') if regs else None
    if kw: return kw
    ds=sorted(D(r['record']) for r in regs)
    if len(ds)>=3:
        g=statistics.median([(b-a).days for a,b in zip(ds,ds[1:])])
        for lo,hi,lab in [(25,35,'Monthly'),(80,100,'Quarterly'),(170,200,'Semi-annual'),(350,380,'Annual')]:
            if lo<=g<=hi: return lab
    return 'Not stated'
GAP={'Monthly':31,'Quarterly':91,'Semi-annual':182,'Annual':365}
def change(regs,fq=None):
    """Most recent change in the regular dividend: the FIRST declaration at the current rate vs the declaration before it.
    If the two are further apart than the payment frequency allows, a declaration is missing from our data, so we
    don't know when the change was announced (gap=True) and it is kept off the dated raises/cuts list."""
    if len(regs)<2: return dict(kind='none',label='No earlier dividend in our data',pct=None)
    last=[r['amount'] for r in regs[:4]]
    steps=[b-a for a,b in zip(last[1:],last)]  # newer minus older
    if len(last)>=3 and len(set(last))==len(last) and any(x>0 for x in steps) and any(x<0 for x in steps):
        return dict(kind='none',label='Amount changes every period (variable dividend), so we don\'t count it as a raise or cut',pct=None)
    i=1
    while i<len(regs) and abs(regs[i]['amount']-regs[0]['amount'])<1e-9: i+=1
    if i==len(regs): return dict(kind='same',label=f"Unchanged since {dh(regs[-1]['record'])} (start of our data)",pct=0)
    a,b=regs[i-1],regs[i]
    if a['currency'] and b['currency'] and a['currency']!=b['currency']: return dict(kind='none',label='Not comparable (currency)',pct=None)
    if b['amount']==0: return dict(kind='none',label='n/a',pct=None)
    p=(a['amount']-b['amount'])/b['amount']*100
    spacing=[(D(x['record'])-D(y['record'])).days for x,y in zip(regs,regs[1:])]
    g=GAP.get(fq) or (min(spacing) if len(spacing)>=2 else None)  # frequency not stated: use the tightest spacing we've seen
    days=(D(a['record'])-D(b['record'])).days
    gap=bool(g and days>1.6*g)
    first=a.get('first_filed') or a['file_date']
    base=dict(pct=p,decl=a,prev=b,first_filed=first,gap=gap)
    if abs(p)>50:
        sn=a.get('snippet','').lower()
        ok=(a.get('decrease_kw') or re.search(r'reset|reduc|\bcut\b|decreas',sn)) if p<0 else (a.get('increase_kw') or re.search(r'increas|\brais',sn))
        if not ok: return dict(base,kind='verify',label='Large change, being checked')
    verb='Raised' if p>0 else 'Cut'
    if gap: label=f"{verb} {abs(p):.1f}% (from {money(b['amount'],b['currency'])}) sometime between {dh(b['record'])} and {dh(a['record'])} record dates; a declaration in between is missing from our data"
    else: label=f"{verb} {abs(p):.1f}% (from {money(b['amount'],b['currency'])}), announced {dh(first)}"
    return dict(base,kind='raise' if p>0 else 'cut',label=label)
def write(path,html):
    p=os.path.join(DIST,path.strip('/'),'index.html') if not path.endswith('.html') else os.path.join(DIST,path.strip('/'))
    os.makedirs(os.path.dirname(p),exist_ok=True); open(p,'w').write(html)
# Two ENB declarations checked directly against SEC 8-K exhibits on 2026-12-24.
# The parser may miss the "from $0.97 to $1.00" wording or the common-share table;
# preserve these exact records on a failed pipeline/build as well. Never replace a parsed record.
def supplement_enb(data):
    c=data.get('ENB')
    if not c:
        return
    rows=[
        (0.97,'2026-11-13','2026-12-01','2026-11-06',
         'https://www.sec.gov/Archives/edgar/data/895728/000119312526450711/enb-ex99_1.htm',False),
        (1.00,'2027-02-16','2027-03-01','2026-12-02',
         'https://www.sec.gov/Archives/edgar/data/895728/000110465926133818/tm2630833d4_ex99-1.htm',True),
    ]
    regs=c['regular']
    recs={r['record'] for r in regs}
    for amt,rec,pay,fd,src,inc in rows:
        if rec in recs:
            continue
        regs.append(dict(amount=amt,currency='CAD',currency_basis='filing',record=rec,pay=pay,
                         file_date=fd,first_filed=fd,form='8-K',source=src,
                         ticker='ENB',verified=True,errors=[],tight=True,support=1,tight_support=1,
                         frequency_kw='Quarterly',special=False,special_strong=False,
                         increase_kw=inc,decrease_kw=False,drip_kw=False,drip_disc=None,
                         snippet='Confirmed regular quarterly dividend per common share in SEC Exhibit 99.1.'))
    regs.sort(key=lambda r:(r['record'],r['file_date']),reverse=True)

def main():
    data=json.load(open(os.path.join(ROOT,'data','parsed.json')))
    supplement_enb(data)
    for c in data.values(): c['name']=display_name(c['name'])
    if os.path.exists(DIST): shutil.rmtree(DIST)
    os.makedirs(DIST)
    for f in os.listdir(os.path.join(ROOT,'site','static')): shutil.copy(os.path.join(ROOT,'site','static',f),DIST)
    import roast  # Joke of the Day 🥞 (data/jokes.json), one per build date
    common=dict(year=TODAY.year,joke=roast.joke(ROOT,TODAY),beacon_token=BEACON_TOKEN,referrals=REFERRALS,site_url=SITE_URL,build_id=TODAY.strftime('%Y%m%d'),build_date_human=dh(TODAY),fresh_when=fresh_when())
    urls=[]; companies=[]; upcoming=[]; changes=[]; recent=[]; allchg=[]; pending=[]
    seo.og_image(os.path.join(DIST,'og.png'),'Canadian dividend dates',['TSX ex-dates, pay dates, raises & cuts','checked against company filings'],'mapledividends.com · free · not advice')
    for t,c in sorted(data.items(),key=lambda kv:name_key(kv[1]['name'])):
        regs=c['regular']
        if not regs: continue
        s=slug(t); L=regs[0]; fq=freq(c); ch=change(regs,fq)
        CA_REGS.append(dict(slug=s,ticker=t,name=c['name'],regs=regs,fq=fq))
        Lh=dict(amount_h=money(L['amount'],L['currency']),currency=L['currency'],currency_note=CUR_NOTE.get(L.get('currency_basis')) if L['currency'] else None,unit=unit_of(L['snippet']),ex_h=dh(L['record']),record_h=dh(L['record']),pay_h=dh(L['pay']),
                freq=fq,change=ch,filed_h=dh(L['file_date']),form=L['form'],source=L['source'])
        hist=[dict(record_h=dh(r['record']),pay_h=dh(r['pay']),amount_h=money(r['amount'],r['currency']),type='Regular',source=r['source'],rec=r['record']) for r in regs]
        hist+=[dict(record_h=dh(r['record']),pay_h=dh(r['pay']),amount_h=money(r['amount'],r['currency']),type='Special',source=r['source'],rec=r['record']) for r in c['special']]
        hist.sort(key=lambda h:h['rec'],reverse=True)
        drip=None
        for r in regs:
            if r.get('drip_kw'):
                drip=dict(text=("The company's filing mentions a dividend reinvestment plan"+(f" with a {r['drip_disc']}% discount" if r.get('drip_disc') else "")+f" (filing dated {dh(r['file_date'])})."),source=r['source']); break
        if t=='ENB':
            drip=dict(text="Enbridge's investor-relations page confirms that its company-run DRIP has been suspended since November 2018, until further notice. Ask your broker whether it offers its own reinvestment service.",
                      source='https://www.enbridge.com/investment-center/stock-and-dividend-information/dividend-reinvestment-and-share-purchase-plans')
        name=c['name']
        title=seo_title(name,t)
        desc=seo_desc(name,t,Lh,fq,'TSX',L['record'],"Dividend history, raises and cuts, and DRIP info from company filings.")
        pending.append((s,t,f"/dividends/{s}/",dict(title=title,description=desc,path=f"/dividends/{s}/",c=c,L=Lh,history=hist,drip=drip,start_h=dh(START),**ticker_extras(c,Lh,regs+c['special'],f"/dividends/{s}/"),**dict(common,year=max(TODAY.year,D(L['record']).year) if t=='ENB' else TODAY.year))))
        urls.append((f"/dividends/{s}/",L['file_date']))
        companies.append(dict(slug=s,ticker=t,name=name,amount_h=Lh['amount_h'],freq=fq,ex_h=Lh['ex_h'],pay_h=Lh['pay_h']))
        for r, regular in [(r,True) for r in regs]+[(r,False) for r in c['special']]:
            if TODAY-datetime.timedelta(days=30)<=D(r['record'])<TODAY: recent.append(dict(slug=s,ticker=t,name=name,ex=r['record'],ex_h=dh(r['record']),pay_h=dh(r['pay']),amount_h=money(r['amount'],r['currency'])+(' (special)' if r in c['special'] else ''),freq=fq))
            if D(r['record'])>=TODAY: upcoming.append(dict(slug=s,ticker=t,name=name,ex=r['record'],ex_h=dh(r['record']),pay_h=dh(r['pay']),amount_h=money(r['amount'],r['currency'])+(' (special)' if r in c['special'] else ''),freq=fq,regular=regular))
        # dated by the filing that FIRST announced the new rate; changes whose timing we can't pin down (missing declaration) are left off
        if ch['kind'] in ('raise','cut') and not ch['gap']:
            fd=D(ch['first_filed']); wk=fd-datetime.timedelta(days=fd.weekday()); a,b=ch['decl'],ch['prev']
            row=dict(slug=s,ticker=t,name=name,kind=ch['kind'],kind_h='Deadly 💀' if ch['kind']=='raise' else 'Not Deadly 👎',pct_h=f"{ch['pct']:+.1f}%",prev_h=money(b['amount'],b['currency']),amount_h=money(a['amount'],a['currency']),ex_h=dh(a['record']),week=wk,filed=ch['first_filed'],pct=ch['pct'],filed_h=dh(ch['first_filed']),source=a['source'])
            allchg.append(row)  # every datable raise/cut (Leaky Maple falls back to the latest one if the window is empty)
            if fd>=TODAY-datetime.timedelta(weeks=12): changes.append(row)
    upcoming.sort(key=lambda e:(e['ex'],e['name'])); changes.sort(key=lambda c:c['filed'],reverse=True)
    from weekly import weekly_digest
    weekly = weekly_digest(TODAY, upcoming, changes, CA_REGS, money, dh)
    # internal links: 'Same sector' + 'Next ex-dates' blocks, then render the deferred company pages
    latest={r['ticker']:r for r in companies}
    for s_,t_,p_,kw in pending:
        nx=[dict(url=f"/dividends/{e['slug']}/",ticker=e['ticker'],ex_h=e['ex_h']) for e in upcoming if e['ticker']!=t_]
        nx=list({x['ticker']:x for x in reversed(nx)}.values())[::-1][:8]
        title_n='Next ex-dates'
        if len(nx)<5:
            more=[dict(url=f"/dividends/{e['slug']}/",ticker=e['ticker'],ex_h=e['ex_h']) for e in sorted(recent,key=lambda e:e['ex'],reverse=True) if e['ticker']!=t_ and e['ticker'] not in {x['ticker'] for x in nx}]
            nx+=list({x['ticker']:x for x in reversed(more)}.values())[::-1][:8-len(nx)]; title_n='Next and recent ex-dates'
        sk=seo.sector_of(t_)
        sl=[dict(url=f"/dividends/{latest[x]['slug']}/",ticker=x,ex_h=latest[x]['ex_h']) for x in (seo.SECTORS[sk]['tickers'] if sk else []) if x in latest and x!=t_]
        write(p_,env.get_template('company.html').render(next_links=nx,next_title=title_n,sector_links=sl,sector_key=sk,sector_name=seo.SECTORS[sk]['name'] if sk else None,**kw))
    recent.sort(key=lambda e:(e['ex'],e['name']),reverse=True)
    rgroups=[dict(date_h=dh(k),rows=list(v)) for k,v in __import__('itertools').groupby(recent,key=lambda e:e['ex'])]
    groups=[dict(date_h=dh(k),rows=list(v)) for k,v in __import__('itertools').groupby(upcoming,key=lambda e:e['ex'])]
    weeks=[dict(week_h=dh(k),rows=list(v)) for k,v in __import__('itertools').groupby(changes,key=lambda c:c['week'])]
    import syrup; us_static,us_urls=syrup.build_us(sys.modules[__name__],common)  # Stars & Syrup (U.S. section)
    import compare; compare_path=compare.build(sys.modules[__name__],common)
    import leaky; lm,lm_static=leaky.build(sys.modules[__name__],common,allchg,US_CHANGES,CA_REGS,US_REGS)  # Leaky Maple vs Golden Pour
    import power; pg_static,pg=power.build(sys.modules[__name__],common)  # Data Centre & AI Power Tracker
    import ask; ask.build(sys.modules[__name__])  # Ask MapleDividends chat data (dist/ask-data.json, read by functions/api/ask.js)
    write('/',env.get_template('index.html').render(leaky=lm,power=pg,weekly=weekly,ld=seo.ld_home(SITE_URL),title="Canadian dividend calendar: TSX ex-dates, raises & cuts | MapleDividends",description="Upcoming TSX dividend and payment dates, raises and cuts, and DRIP details for Canadian stocks, checked against company filings.",path='/',upcoming=upcoming,changes=changes,n_companies=len(companies),**common))
    import market_risk
    write('/market-risk/',env.get_template('market_risk.html').render(title='Cross-asset market risk monitor | MapleDividends',description='Track official OFR financial stress, category and regional contributions, and stress persistence. Educational context, not investing advice.',crumb='Market risk monitor',path='/market-risk/',risk=market_risk.load(),**common))
    write('/calendar/',env.get_template('calendar.html').render(title="TSX ex-dividend calendar: upcoming dates & payments | MapleDividends",crumb="Ex-dividend calendar",description="Find upcoming Canadian TSX ex-dividend dates, declared amounts and scheduled pay dates from company filings. Updated as declarations are verified.",path='/calendar/',groups=groups,rgroups=rgroups,today_h=dh(TODAY),**common))
    write('/raises-and-cuts/',env.get_template('raises.html').render(title=f"Deadly / Not Deadly: Canadian dividend raises & cuts {TODAY.year} | MapleDividends",crumb="Raises & cuts",description="Deadly or Not Deadly: weekly list of TSX dividend raises and cuts (increases and decreases), checked against company filings.",path='/raises-and-cuts/',weeks=weeks,**common))
    write('/companies/',env.get_template('companies.html').render(title="TSX dividend stocks: Canadian dividend payers | MapleDividends",crumb="Companies",description="Compare Canadian TSX dividend stocks by latest declared dividend amount, frequency, ex-date and scheduled pay date, linked to company filings.",path='/companies/',rows=companies,**common))
    ws=next((r for r in REFERRALS if r['name']=='Wealthsimple'),None)  # Canada Strong Fund Watch: one Wealthsimple referral line
    write('/canada-strong-fund/',env.get_template('canada_fund.html').render(title="Canada Strong Fund & Notes: can I buy yet? Early 2027 | MapleDividends",crumb="Canada Strong Fund Watch",description="Not yet. Budget 2026 says Canadians can buy in through Canada Strong Notes, a principal protected note, targeted for early 2027. What's known on terms, TFSA and fees, with sources.",path='/canada-strong-fund/',updated_h=dh(CSF_UPDATED),ws=ws,src=CSF_SOURCES,**common))
    thl=json.load(open(os.path.join(ROOT,'data','tariff_hit_list.json')))  # Tariff Hit List: hand-checked rows, every one sourced
    thl_rows=sorted(thl['rows'],key=lambda r:r['date'],reverse=True)
    for r in thl_rows: r.setdefault('date_h',dh(r['date']))
    write('/tariff-hit-list/',env.get_template('tariff_hit_list.html').render(title=f"Canadian stocks hit hardest by tariffs {TODAY.year}: TSX Tariff Hit List | MapleDividends",crumb="Tariff Hit List",description="TSX companies that have put a number on what U.S. tariffs cost them, from their own earnings releases and filings, with each dividend's current status. Sourced and dated.",path='/tariff-hit-list/',updated_h=dh(thl['updated']),rows=thl_rows,ws=ws,**common))
    for p,(tt,dd,content) in PAGES.items():
        write(p,env.get_template('page.html').render(title=tt+" | MapleDividends",description=dd,path=p,content=content,**common))
    hub_static=[]
    for k,sec in seo.SECTORS.items():
        rows=[latest[x] for x in sec['tickers'] if x in latest]
        up=[e for e in upcoming if e['ticker'] in sec['tickers']]
        write(f'/sectors/{k}/',env.get_template('hub.html').render(title=f"{sec['name']}: dividend dates & payments | MapleDividends",description=f"{sec['intro']} Covers {', '.join(r['ticker'] for r in rows)}.",
              path=f'/sectors/{k}/',crumb=sec['short'],h1=f"{sec['name']}: dividend dates and payments",intro=sec['intro'],rows=rows,upcoming=up,base='/dividends/',sectors=seo.SECTORS,here=k,
              missing=[x for x in sec['tickers'] if x not in latest],**common)); hub_static.append(f'/sectors/{k}/')
    write('/sectors/',env.get_template('hub.html').render(title="Canadian dividend stocks by sector | MapleDividends",description="Canadian dividend payers grouped by sector: banks, pipelines, utilities and telecom, with ex-dates and pay dates from company filings.",
          path='/sectors/',crumb='Sectors',h1='Canadian dividend stocks by sector',intro='Pick a sector to see each company\'s latest declared dividend, ex-date and pay date.',rows=[],upcoming=[],base='/dividends/',sectors=seo.SECTORS,here=None,missing=[],**common)); hub_static.append('/sectors/')
    usrows=[]
    for r in sorted(US_REGS or [],key=lambda r:r['name'].lower()):
        L0=r['regs'][0]; usrows.append(dict(slug=r['slug'],ticker=r['ticker'],name=r['name'],amount_h=money(L0['amount'],L0['currency']),freq=r['fq'],ex_h=dh(L0['record']),pay_h=dh(L0['pay'])))
    usup=sorted([dict(slug=r['slug'],ticker=r['ticker'],name=r['name'],ex=x['record'],ex_h=dh(x['record']),pay_h=dh(x['pay']),amount_h=money(x['amount'],x['currency'])) for r in (US_REGS or []) for x in r['regs'] if D(x['record'])>=TODAY],key=lambda e:e['ex'])
    write('/us/',env.get_template('hub.html').render(title=f"U.S. dividend stocks for Canadians: dividend dates {TODAY.year} | MapleDividends",description=f"{len(usrows)} U.S. dividend stocks popular with Canadian investors: latest dividend, ex-date and pay date from SEC filings. Note the 15% U.S. withholding tax in a TFSA.",
          path='/us/',crumb='U.S. dividend stocks',h1=f"U.S. dividend stocks: dividend dates {TODAY.year}",intro="U.S. companies Canadians often hold, with each one's latest declared dividend. Amounts are in US$. U.S. dividends in a TFSA usually have 15% U.S. tax withheld; in an RRSP they generally don't (Canada–U.S. tax treaty). Not tax advice.",
          rows=usrows,upcoming=usup,base='/us/',sectors=seo.SECTORS,here=None,missing=[],more_link=('/stars-and-syrup/','Stars & Syrup: U.S. raises and cuts'),**common)); hub_static.append('/us/')
    popular=[latest[x] for x in ['ENB','TD','BNS','BMO','CM','FTS','CNR','BCE','T','TRP','EMA','SU'] if x in latest]
    nf="<h1>Page not found</h1><p>That page doesn't exist (or moved). These might help:</p><div class='nf-grid'><a href='/calendar/'>📅 Ex-dividend calendar</a><a href='/companies/'>🍁 All TSX companies</a><a href='/sectors/'>🏦 Stocks by sector</a><a href='/us/'>🇺🇸 U.S. dividend stocks</a><a href='/raises-and-cuts/'>💀 Raises &amp; cuts</a><a href='/'>🏠 Home</a></div>"
    nf+="<h2>Popular dividend pages</h2><ul class='pills'>"+''.join(f"<li><a href='/dividends/{r['slug']}/'>{r['ticker']}</a> <span class='muted small'>{r['name']}</span></li>" for r in popular)+"</ul>"
    nf+="<p class='small muted'>Looking for a company we don't cover yet? Email "+CONTACT_TXT+".</p>"
    write('/404.html',env.get_template('page.html').render(title="Page not found | MapleDividends",description="Page not found.",path='/404.html',noindex=True,content=nf,**common))
    static=['/market-risk/','/',compare_path,'/calendar/','/raises-and-cuts/','/companies/','/canada-strong-fund/','/tariff-hit-list/']+hub_static+lm_static+us_static+pg_static+list(PAGES); urls+=us_urls
    sm=['<?xml version="1.0" encoding="UTF-8"?>','<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sm+=[f"<url><loc>{SITE_URL}{u}</loc><lastmod>{TODAY.isoformat()}</lastmod></url>" for u in static]
    sm+=[f"<url><loc>{SITE_URL}{u}</loc><lastmod>{lm}</lastmod></url>" for u,lm in urls]
    sm.append('</urlset>'); open(os.path.join(DIST,'sitemap.xml'),'w').write('\n'.join(sm))
    open(os.path.join(DIST,'robots.txt'),'w').write(f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {SITE_URL}/sitemap.xml\n")
    open(os.path.join(DIST,'_headers'),'w').write("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n/style.css\n  Cache-Control: public, max-age=31536000, immutable\n")
    n=sum(1 for _ in __import__('glob').glob(os.path.join(DIST,'**','*.html'),recursive=True))
    stats=dict(build_date=TODAY.isoformat(),html_pages=n,company_pages=len(companies),upcoming_exdates=len(upcoming),raises_cuts_12w=len(changes))
    json.dump(stats,open(os.path.join(ROOT,'data','build_stats.json'),'w'),indent=1); print(stats)
CONTACT="hello@mapledividends.com"
CONTACT_TXT="hello [at] mapledividends.com"  # written out so Cloudflare email obfuscation doesn't create /cdn-cgi/ links Google reports as 4xx
CSF_UPDATED=datetime.date(2026,11,12)  # bump when the Canada Strong Fund Watch facts change
CSF_SOURCES=dict(cbc='https://www.cbc.ca/news/politics/sovereign-wealth-fund-update-9.7387449',backgrounder='https://budget.canada.ca/2026/report-rapport/pdf/backgrounder-canada-strong-fund.pdf',keymeasures='https://www.canada.ca/en/department-finance/news/2026/11/budget-2026-key-measures.html')
PAGES={
 '/brokers/':("Canadian dividend brokerages: Moomoo and Wealthsimple","Compare Canadian brokerage features and learn how Moomoo Cash Sweep and Wealthsimple referral rewards work, including eligibility, limitations and disclosures.",f"""<h1>Canadian brokerages for dividend investors</h1>
<p>Compare the features that matter for Canadian dividend investors, including trading commissions, currency conversion, registered accounts and dividend reinvestment. We do not rank brokers based on referral compensation or recommend opening an account.</p>
<section class="card" id="moomoo-cash-sweep">
<h2>Does Moomoo Canada pay 6% on uninvested cash?</h2>
<p><strong>Yes, on qualifying balances during a Moomoo Engine trial or membership, subject to current terms.</strong> Moomoo Canada advertises a 6% annualized Cash Sweep rebate on eligible settled CAD and USD cash, capped at C$10,000 equivalent. It is a promotional cash rebate, not a dividend or a guaranteed bank savings rate.</p>
<p>New eligible clients receive a 30-day Engine trial. Without active membership, the published base rate is 0%; amounts above C$10,000 also earn 0%. Membership fees, rate changes and eligibility can affect the actual benefit.</p>
<h3>How much is 6% for 30 days?</h3>
<p>For example, C$10,000 of qualifying settled cash held for 30 days at the stated rate would generate about C$49.32 (C$10,000 × 0.06 × 30 ÷ 365), before any membership costs. It's not a C$600 bonus. The actual rebate depends on eligible daily balances and current terms.</p>
<h3>Who can qualify, and how do I check?</h3>
<p>Moomoo Canada's referral promotion is for eligible Canadian residents who have reached the provincial age of majority. New-user and account requirements apply. The December referral campaign runs through January 10, 2027 Eastern Time; trading coupon rewards are conditional and are not cash paid upfront. The Cash Sweep trial is a separate benefit: verify your current offer in the app.</p>
<p>Official sources (reviewed December 23, 2026): <a href="https://www.moomoo.com/ca/support/topic10_174" rel="noopener">Cash Sweep rules</a> · <a href="https://www.moomoo.com/ca/support/topic10_115" rel="noopener">Referral terms</a> · <a href="https://www.moomoo.com/ca/account/cash" rel="noopener">Cash account information</a>. Terms can change.</p>
{('<p class="ref-paid"><strong>Referral disclosure:</strong> MapleDividends (CHASELIST) may receive trading coupons or another reward if you qualify through our invitation.</p><p><a href="'+MOOMOO_REF_URL+'" rel="sponsored nofollow noopener">View Moomoo Canada referral offer →</a>. The invitation page may be unavailable in some locations; if so, use Moomoo’s official app or information pages to check eligibility.</p>') if any(r['name']=='Moomoo' for r in REFERRALS) else '<p>The December referral campaign has ended. Refer to the official Cash Sweep rules for current availability.</p>'}
</section>
<section class="card" id="wealthsimple-referrals">
<h2>How does the Wealthsimple referral bonus work in Canada?</h2>
<p>Under the program effective December 17, 2026, qualifying referrals receive randomly assigned cash bonuses. Both participants may receive C$10 to C$5,000, independently determined; Wealthsimple reports that approximately 89% receive C$10 or C$15 and the average is about C$15.</p>
<h3>Who qualifies for the bonus?</h3>
<p>Eligible Canadian adults must meet account and residency requirements. New clients generally need at least C$100 in qualifying external deposits within 30 days of linking the referral. The referring customer must also meet a C$100 net deposit requirement. Reveal and eligible chequing account conditions apply. The full terms describe exceptions and restrictions.</p>
<h3>Can I share a personal referral code publicly?</h3>
<p>Wealthsimple restricts personal referrals to friends and family with whom the referrer has an existing personal relationship and direct two-way communication. Public promotion to unknown readers is not a substitute for a separately approved partner arrangement. MapleDividends does not publish a personal Wealthsimple referral link or claim a guaranteed reward.</p>
<p>Some existing clients may receive an additional invitation-only promotion; check the offer and eligibility in the Wealthsimple app.</p>
<p><a href="https://www.wealthsimple.com/en-ca/referrals" rel="noopener">Official Wealthsimple referral program →</a> · <a href="https://help.wealthsimple.com/hc/en-ca/articles/59924120241307-Wealthsimple-Variable-Referral-Rewards-Promotion" rel="noopener">Current terms and reward probabilities</a> (reviewed December 24, 2026).</p>
</section>
<section class="card"><h2>What should I compare before choosing a Canadian brokerage?</h2>
<ul><li><strong>Commissions and fees:</strong> look at your typical trade sizes and any account or subscription fees.</li><li><strong>Currency conversion:</strong> check costs for holding and converting CAD and USD, including U.S. dividend payments.</li><li><strong>Dividend reinvestment:</strong> ask whether automatic DRIP is available, which holdings qualify and whether fractional shares are supported.</li><li><strong>Account types and tax:</strong> confirm whether the broker offers the account you need and consult a qualified tax professional if needed.</li></ul>
<p>Check official information from <a href="https://www.moomoo.com/ca/" rel="noopener">Moomoo Canada</a>, <a href="https://www.wealthsimple.com/en-ca" rel="noopener">Wealthsimple</a>, <a href="https://www.questrade.com/" rel="noopener">Questrade</a> or <a href="https://nbdb.ca/" rel="noopener">National Bank Direct Brokerage</a> before making a decision.</p>
<p><a href="/calendar/">Canadian dividend calendar</a> · <a href="/dividend-calculator/">Dividend calculator</a> · <a href="/affiliate-disclosure/">Affiliate disclosure</a></p></section>
<p class="muted">General information, not investment advice. Confirm all rates, fees, account requirements and promotion terms directly with the provider before acting.</p>"""),
 '/about/':("About MapleDividends","About MapleDividends, a free Canadian dividend tracker.",f"""<h1>About MapleDividends</h1>
<p>MapleDividends is a free tracker of dividends paid by TSX-listed Canadian companies: upcoming ex-dividend dates, pay dates, raises, cuts and DRIP details.</p>
<p>It's built and run in Vancouver, B.C. We care about accuracy more than coverage. Every dividend we show links to the company filing it came from, and we leave out anything we couldn't check.</p>
<p>Coverage is limited for now. We start with TSX companies that also file with the U.S. SEC, then add others as we find reliable sources we're allowed to use. See <a href="/methodology/">how we get the data</a>.</p>
<p>Spotted an error? Email {CONTACT_TXT} and include the company and a link to its announcement.</p>{'''
<p>The site is free. Some pages include broker referral links, and we may earn a bonus if you open an account through one. That never affects the data. See our <a href="/affiliate-disclosure/">affiliate disclosure</a>.</p>''' if REFERRALS else ''}"""),
 '/methodology/':("How we get the data","Where MapleDividends dividend data comes from and how it's checked.","""<h1>How we get the data</h1>
<ol><li><strong>Source.</strong> We read company filings (press-release exhibits on forms 6-K and 8-K) published on the U.S. SEC's public EDGAR system. Many TSX companies also list in the U.S. and file their dividend announcements there.</li>
<li><strong>Parsing.</strong> Our software pulls out the dividend amount, record date and pay date as the company wrote them. We don't estimate or forecast dividends.</li>
<li><strong>Checks.</strong> We only publish a declaration when the amount is in a sensible range, the record date is close to the filing date, and the pay date falls on or after the record date (within 120 days). Declarations about preferred shares, debentures and similar securities are excluded. If a filing lists several amounts for the same date (for example, different share classes), we leave them out until a person checks them.</li>
<li><strong>Ex-dates.</strong> Since Canada moved to T+1 settlement on May 27, 2024, the ex-dividend date for regular cash dividends is generally the same as the record date. Special or very large dividends can be different.</li>
<li><strong>Currency.</strong> Many Canadian companies pay dividends in U.S. dollars. We show US$ or C$ when the filing says which (next to the amount, or in a general statement such as "all amounts are in U.S. dollars"), or when we've confirmed it by hand for that company. If we can't tell, we show a plain $ amount exactly as written.</li>
<li><strong>DRIP.</strong> We only show DRIP details the company itself states in a filing. Otherwise the page says "check plan".</li></ol>
<p>Limits: the history only goes back to the filings we've processed (since July 2025), and companies that don't file with the SEC aren't covered yet.</p>"""),
 '/disclaimer/':("Disclaimer: not financial advice","MapleDividends disclaimer.",f"""<h1>Disclaimer</h1>
<p><strong>Not financial advice.</strong> Everything on MapleDividends is general information for educational purposes. It isn't investment, tax or legal advice, and it isn't a recommendation to buy or sell any security. We're not a registered dealer or adviser.</p>
<p>Our data comes from public company filings and is processed automatically. It may contain errors, leave things out, or be out of date. Companies can change or cancel dividends at any time. Before you make any decision, check the company's own announcement, your broker, and if needed a qualified professional.</p>
<p>We aren't liable for any loss that comes from using this site. Past dividends don't guarantee future dividends.</p>
<p>Questions or corrections: {CONTACT_TXT}.</p>"""),
 '/privacy/':("Privacy policy","MapleDividends privacy policy.",f"""<h1>Privacy policy</h1>
<p>Last updated: {dh(TODAY)}.</p>
<p><strong>What we collect.</strong> This site has no accounts, no advertising trackers and no analytics cookies. Our host (Cloudflare) may process standard technical data such as IP addresses to deliver and protect the site. See Cloudflare's privacy policy.</p>{'''
<p><strong>Visitor statistics.</strong> We use Cloudflare Web Analytics to count page views. It doesn't use cookies or local storage and doesn't track you across sites.</p>''' if BEACON_TOKEN else ''}
<p><strong>Market ticker (TradingView).</strong> The price strip at the top of each page is a free third-party widget from TradingView. It loads in a frame from TradingView's servers (tradingview.com and tradingview-widget.com), so your browser sends them standard technical data such as your IP address, browser type and the page you're on. TradingView may use cookies or local storage under its own privacy policy (tradingview.com/privacy-policy/). Prices in the strip are delayed and come from TradingView, not from company filings.</p>
<p><strong>Market movers (TradingView).</strong> The <a href="/leaky-maple/">Leaky Maple vs Golden Pour</a> page also shows TradingView's free "Stock Market" movers widget (top gainers and losers). It loads from the same TradingView servers, under the same TradingView privacy policy, only when you scroll to it. Its prices are delayed and are price moves, not dividends.</p>
<p><strong>Newsletter.</strong> If you sign up for our email newsletter, we'll collect your email address to send it. It is stored with our email provider, Kit (kit.com). You can unsubscribe at any time using the link in every email. We don't sell your information.</p>
{'''<p><strong>Referral and affiliate links.</strong> Some pages include broker referral links (see our <a href="/affiliate-disclosure/">affiliate disclosure</a>). We don't share any of your information with the broker. If you click one, the broker may use cookies or a referral code to credit the referral, under its own privacy policy.</p>''' if REFERRALS else '''<p><strong>Affiliate links.</strong> If you click an affiliate link (see our <a href="/affiliate-disclosure/">affiliate disclosure</a>), the partner may use cookies to credit the referral.</p>'''}
<p><strong>Contact.</strong> For privacy questions or requests to access or delete your information, email {CONTACT_TXT}.</p>"""),
 '/affiliate-disclosure/':("Affiliate disclosure","How MapleDividends makes money.",f"""<h1>Affiliate disclosure</h1>
<p>MapleDividends is operated by CHASELIST, a B.C. sole proprietorship.</p>
<p>MapleDividends is free to use. To pay for it, we may include affiliate or referral links to Canadian financial services, such as online brokerages. If you open an account through one of these links, we may get paid a fee by that company, at no cost to you.</p>
<p>Affiliate relationships never change the dividend data we publish, which comes only from company filings. We'll label affiliate links clearly where they appear.</p>
{('<p>Current referral links: ' + ', '.join(r['name'] for r in REFERRALS) + '. These are personal referral links: if you open and fund an account through one, the broker may give us a bonus (and often gives you one too, under its own terms). They appear in the "Start investing" box, which is labelled as referral links. This isn\'t advice to open any account.</p>' + ''.join('<p class="ws-disc"><strong>' + r['name'] + ':</strong> ' + r['disclosure'] + '</p>' for r in REFERRALS if r.get('disclosure')) + '<ul>' + ''.join('<li>Referral link: ' + r['paid'] + '.</li>' for r in REFERRALS) + '</ul>') if REFERRALS else '<p>As of today, this site has no affiliate links.</p>'}"""),
}
if __name__=='__main__': main()
