#!/usr/bin/env python3
"""Bazos.sk Valetudo deal watcher. Python standard library only."""
import argparse
import fcntl
import json
import re
import sys
import time
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
BASE = 'https://elektro.bazos.sk/vysavace/'
STATE = ROOT / 'state.json'
VISION = None
VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
ID_RE = re.compile(r'/inzerat/(\d+)/', re.I)

def normalize(s):
    s = ''.join(c for c in unicodedata.normalize('NFKD', s.lower()) if not unicodedata.combining(c))
    return ' '.join(re.sub(r'[^a-z0-9+]+', ' ', s).split())

class Listings(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.items, self.current = [], [], None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = set(a.get('class', '').split())
        if self.current is None and 'inzeraty' in cls:
            self.current = {'title': [], 'heading': [], 'description': [], 'price': [], 'location': [], 'url': ''}
            self.root_depth = len(self.stack)
        if self.current is not None and tag == 'a' and ID_RE.search(a.get('href', '')):
            href = urljoin(BASE, a['href'])
            if urlsplit(href).hostname == 'elektro.bazos.sk':
                self.current['url'] = href
        if tag in VOID:
            if tag == 'br':
                self.handle_data(' ')
            return
        self.stack.append((tag, cls))
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if self.current is not None and len(self.stack) <= self.root_depth:
            item = {k: ' '.join(' '.join(v).split()) if isinstance(v, list) else v for k,v in self.current.items()}
            item['title'] = item.pop('heading') or item['title']
            if item['url'] and item['title']:
                item['id'] = ID_RE.search(item['url']).group(1)
                self.items.append(item)
            self.current = None
    def handle_data(self, data):
        if self.current is None:
            return
        classes = set().union(*(c for _,c in self.stack))
        tags = {t for t,_ in self.stack}
        if 'h2' in tags:
            self.current['heading'].append(data)
        for field, selectors in [('title', {'inzeratynadpis'}), ('description', {'popis','inzeratypopis'}), ('price', {'inzeratycena'}), ('location', {'inzeratylok'})]:
            if classes & selectors or (field == 'title' and 'h2' in tags):
                self.current[field].append(data)

def parse_page(html):
    p = Listings()
    p.feed(html)
    p.close()
    if not p.items or not any(i['price'] for i in p.items):
        raise ValueError('No valid listing cards/prices; Bazos layout, access or empty page needs checking')
    return p.items

def price_value(s):
    n = normalize(s)
    if n in ('zadarmo','zdarma','free','darujem'):
        return 0
    m = re.fullmatch(r'\s*(\d[\d \u00a0\u202f]*)(?:[,.](\d{1,2}))?\s*(?:€|eur)?\s*', s, re.I)
    if m:
        return float(m[1].replace(' ','').replace('\u00a0','').replace('\u202f','') + ('.'+m[2] if m[2] else ''))
    return None

# Match accessory-only titles without rejecting faulty complete robots or
# complete robots sold with spare parts. Slovak, Czech and common English terms.
PART_WORD = r"(?:prislusenstv\w*|prislusenstvi|nahradn\w* diel\w*|nahradn\w* dil\w*|filt(?:er|r)\w*|kef\w*|kartac\w*|vreck\w*|sack\w*|bater\w*|akumulator\w*|nabijack\w*|nabijeck\w*|nabijaci\w* stanic\w*|dokovaci\w* stanic\w*|lidar|motorcek\w*|motor\w*|koliesk\w*|kolečk\w*|koleck\w*|handrick\w*|hadrik\w*|mopovaci\w* (?:textili\w*|podlozk\w*|nadstavc\w*)|mopy|mop pads?|brush\w*|accessor\w*|spare parts?|replacement parts?|dust bags?|charging dock|floor cleaner solution)"
PARTS = re.compile(r"^(?:(?:predam|predavam|prodam|ponukam|originaln\w*|nov\w*|pouzivan\w*|sada|set|balenie|balik) )*(?:"+PART_WORD+r"|rozpredam|kupim|koupim|hladam|zhaniam)\b")
PART_ANY = re.compile(r"\b"+PART_WORD+r"\b")
BUNDLE = re.compile(r"(?:(?<![a-z0-9])\+|\b(?:s|so|vratane|vcetne|aj|a|with|including|plus)\b)\s*(?:(?:nov\w*|originaln\w*|nahradn\w*|extra|dals\w*|sada|set)\s+)*$")
def is_accessory(item):
    # A fallback for listing cards whose title contains the date and description.
    raw = re.split(r"\s+-?\s*\[\d{1,2}\.\s*\d{1,2}\.\s*\d{4}\]", item['title'], maxsplit=1)[0]
    title = normalize(raw)
    if PARTS.search(title) or re.match(r'^na diely (?:z|pre)\b', title):
        return True
    for m in PART_ANY.finditer(title):
        before = title[:m.start()]
        if m.group() == "lidar" and GENERIC_ROBOT.search(title):
            continue
        # A robot offered together with a spare filter/dock is not a parts-only ad.
        if BUNDLE.search(before) or re.search(r"\b(?:bez|chyba|chybaj\w*|without|nefunkcn\w*|pokazen\w*|na)\s*$",before):
            continue
        return True
    return False

# These unsupported brands are always blocked, including common spellings,
# inflections and model numbers joined to the brand (e.g. Roomba980).
# Brand families come from the supported catalog, not the entire market.
SUPPORTED_BRANDS = {
    "xiaomi":"Xiaomi", "mijia":"Xiaomi", "mi robot":"Xiaomi",
    "dreame":"Dreame", "dreamebot":"Dreame", "mova":"MOVA",
    "roborock":"Roborock", "viomi":"Viomi", "eureka":"Eureka",
    "cecotec":"Cecotec", "conga":"Cecotec", "proscenic":"Proscenic",
    "commodore":"Commodore", "ikohs":"IKOHS", "netbot":"IKOHS",
}
BUILTIN_BLOCKED_WORDS = (
    "iRobot", "Roomba", "Ecovacs", "Deebot", "Rowenta", "Sencor", "ETA",
    "Samsung", "LG", "Philips", "Bosch", "Siemens", "Electrolux", "AEG",
    "Dyson", "Miele", "Kärcher", "Concept", "Tesla", "Niceboy", "Eufy",
    "Anker", "Shark", "Neato", "ILIFE", "Lefant", "Lydsto",
    "Roidmi", "Dibea", "Mamibot", "Ariete", "Hoover", "Vileda",
    "Silvercrest", "SILVER CREST", "Tefal", "Medion", "Liectroux",
    "Yeedi", "Narwal", "SwitchBot", "TP-Link", "Tapo", "TCL",
    "HONOR", "Hobot", "Amibot", "Trifo", "Abir", "Bagotte",
)
# Use token boundaries for short brand names and names also used as ordinary words.
_BRAND_DENY = set(normalize(w) for w in BUILTIN_BLOCKED_WORDS) - {"irobot","roomba","ecovacs","deebot"}
UNSUPPORTED_BRAND = re.compile(
    r"(?:i\s*robot|roomb(?:a|y|u|ou|e)|ecovacs|deebot)|(?<![a-z0-9])(?:"
    + "|".join(re.escape(w) for w in sorted(_BRAND_DENY,key=len,reverse=True))
    + r")(?![a-z])"
)
# Common generic Slovak/Czech/English descriptions. Unknown product/brand tokens
# in otherwise unbranded headings are rejected conservatively.
GENERIC_ROBOT = re.compile(r"\b(?:robotick\w* vysavac\w*|robot vysavac\w*|robot(?:ic)? vacuum(?: cleaner)?|robotick\w* mop\w*)\b")
GENERIC_TOKEN = re.compile(
    r"(?:(?:robotick|roboti|vysavac|vysav|mop|nov|zanovn|pouziv|predaj|predam|predavam|prodam|"
    r"funkc|nefunkc|nefunc|pokaz|poskod|chybn|zachoval|kompaktn|sikovn|"
    r"zabalen|balen|krabic|original|komplet|automat|inteligent|smart|"
    r"laser|lidar|navigac|sac|vysok|vykon|vykonn|cist|uprat|"
    r"diel|dil|oprav|servis|stav|cena|dohod|daruj|lacn|"
    r"nabij|nabijac|dokov|dock|podlah|kober|domac|domov|"
    r"cier|biel|siv|sed|cerv|modr|zlat|strieb|vod|bezdr|"
    r"wifi|bluetooth|aplikac|ovlad|prislus|prislusen|stanic|"
    r"bateri|akumul|vhodn|nahradn|vstav|pln|"
    r"vysavaci|robot|vacuum|cleaner|new|used|broken|working|"
    r"sealed|unused|with|without|parts|repair)\w*|"
    r"(?:(?:[123]v[123])|[0-9]+|v|na|s|so|a|aj|bez|pre|pro|do|od|z|ze|"
    r"za|po|je|iba|len|velmi|ako|sa|ku|k|o|pri|super|top|ok|eur|"
    r"ne|nie|pred|vratane|ci|cz|sk|in|one))"
)

def brand_names(text):
    n = normalize(text)
    return {family for name, family in SUPPORTED_BRANDS.items()
            if re.search(r"(?<![a-z0-9])"+re.escape(name)+r"(?![a-z])",n)}

def generic_heading(text):
    return all(GENERIC_TOKEN.fullmatch(w) for w in normalize(text).split())

def unknown_declared_brand(text):
    # Explicit brand/manufacturer labels identify unknown brands even when
    # the title itself contains only generic words.
    for match in re.finditer(r"\b(?:znacka|vyrobca|vyrobce|brand|manufacturer)\s+(?:je\s+)?([a-z0-9]+(?:\s+[a-z0-9]+)?)",normalize(text)):
        declared = match.group(1)
        if not brand_names(declared) and not re.match(r"^(?:neznam\w*|neviem|nevim|unknown|neuveden\w*|nie|je)\b",declared):
            return True
    return False

def eligible(item, cfg):
    """Allow known catalog families/models or truly generic robot headings."""
    if ignored(item, cfg):
        return False
    title = str(item.get("title",""))
    desc = str(item.get("description",""))
    if unknown_declared_brand(title+" "+desc):
        return False
    if brand_names(title) or find_model(title, cfg):
        return True
    # A generic title may get its brand from the description, but a strange
    # explicit title such as 'roboticky vysavac Acme' is not brand-neutral.
    if not generic_heading(title):
        return False
    return bool(GENERIC_ROBOT.search(normalize(title+" "+desc)) or
                brand_names(desc) or find_model(desc, cfg))

def normalized_blocked_words(words):
    """Deduplicate normalized nonempty user phrases; reject invalid settings."""
    if not isinstance(words, list) or len(words) > 100:
        raise ValueError("Use up to 100 blocked words or phrases")
    clean, seen = [], set()
    for word in words:
        if not isinstance(word, str) or not word.strip() or len(word.strip()) > 80:
            raise ValueError("Each blocked word or phrase must be 1–80 characters")
        key = normalize(word)
        if not re.search(r"[a-z0-9]", key):
            raise ValueError("Blocked phrases must contain letters or numbers")
        if key not in seen:
            clean.append(word.strip())
            seen.add(key)
    return clean

def blocked(item, cfg=None):
    text = normalize(str(item.get("title", ""))+" "+str(item.get("description", "")))
    # The slug can still contain the advertised brand if a listing card is vague.
    slug = normalize(urlsplit(str(item.get("url", ""))).path)
    if UNSUPPORTED_BRAND.search(text) or UNSUPPORTED_BRAND.search(slug) or re.search(r"\b360\s+(?:s\d+|robot)\b",text):
        return True
    # Deliberately match fragments as well as whole words; no user regex.
    return any(term in text for w in (cfg or {}).get("blocked_words", []) if (term:=normalize(w)))

def ignored(item, cfg=None):
    return is_accessory(item) or blocked(item, cfg)

BAD_SUFFIX = re.compile(r'^\s*(?:maxv|max|pure|pro|plus|ultra|master|gen ?[234]|generation ?[234]|2nd|3rd|4th|complete|ae|s|se|roller|heat|prime|s8|\d)\b')
ROBOT = re.compile(r'\b(?:roboticky|roboticky vysavac|robot vysavac|robot vacuum|robot vacuum mop|roboticky mop|roboticky vysavac|roborock|dreame|mova|viomi|netbot|conga)\b')
EXPLICIT = re.compile(r'\b(?:[a-z]{1,4}\s?\d{1,4}[a-z0-9]*|\d{3,5})\b')

def explicit_model(text):
    return bool(EXPLICIT.search(text)) and not generic_heading(text)
def find_model(text, cfg):
    n = normalize(text)
    matches = []
    for model in cfg['models']:
        for alias in model['aliases']:
            a = normalize(alias)
            # Ignore a shorter match when another model suffix immediately follows.
            pattern = r'(?<![a-z0-9+])'+re.escape(a)+r'(?![a-z0-9+])'
            for m in re.finditer(pattern, n):
                suffix = n[m.end():]
                if BAD_SUFFIX.match(suffix):
                    continue
                matches.append((len(a), model['name'], model))
    if not matches:
        return None
    return max(matches, key=lambda x:(x[0],x[1]))[2]

def classify(item, cfg):
    title = normalize(item['title'])
    desc = normalize(item['description'])
    if not eligible(item, cfg):
        return None
    price = price_value(item['price'])
    model = find_model(title, cfg)
    if model is None and not explicit_model(title):
        model = find_model(desc, cfg)
    if model:
        if not model.get('enabled', True):
            return None
        limit = model['max_price']
        if price is None and (model['exceptional_only'] or not cfg['include_negotiable_known']):
            return None
        if price is not None and price > limit:
            return None
        label = model['name']
        reason = model['note']
        if model['exceptional_only']:
            label = 'Exceptional repeat: '+label
    elif (price is not None and price <= cfg['unknown_model_limit'] and (GENERIC_ROBOT.search(title+" "+desc) or brand_names(title+" "+desc)) and not explicit_model(title)):
        limit = cfg['unknown_model_limit']
        label = 'Unidentified robot – check model'
        reason = 'Compatibility unverified. Manual inspection required.'
    else:
        return None
    return dict(item, model=label, limit=limit, numeric_price=price, note=reason)

def get_page(page):
    url = BASE if page == 0 else BASE+str(page*40)+'/'
    req = Request(url, headers={'User-Agent':'ValetudoDealWatcher/1.0 (personal listing monitor)','Accept':'text/html'})
    with urlopen(req, timeout=9) as resp:
        return parse_page(resp.read(3_000_000).decode(resp.headers.get_content_charset() or 'utf-8', errors='replace'))

def read_state():
    if not STATE.exists():
        return {'notified':{},'queue':{},'pending':[],'history':2,'failures':0,'next_scan':0}
    return json.loads(STATE.read_text())

def save(st):
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.replace(STATE)

def price_string(i):
    return i['price'] or 'Price unknown'

def message(i):
    parts = ['🤖 '+i['model'], price_string(i)+' | '+(i['location'] or 'Slovakia'),
             i['title'], 'Alert ceiling: €'+str(i['limit']), i['note'], i['url']]
    return '\n'.join(x for x in parts if x)

def better(new, old):
    if old is None:
        return True
    p, q = new['numeric_price'], old['numeric_price']
    return p is not None and (q is None or p < q)

def output(st, cfg):
    if not st['pending']:
        entries = list(st['queue'].values())
        # Exact-model offers before unknowns, lowest relative cost first.
        entries.sort(key=lambda i:(i['model'].startswith('Unidentified'), i['numeric_price'] is None, (i['numeric_price'] or 0)/max(i['limit'],1)))
        st['pending'] = entries[:cfg['max_messages_per_scan']]
    save(st)
    return {'count':len(st['pending']), 'message':'\n\n'.join(message(i) for i in st['pending'])}

def refresh_queued(deal, cfg):
    """Revalidate pending deals against current prices and switches."""
    if not eligible(deal, cfg):
        return None
    label = deal["model"]
    prefixes = ("Exceptional repeat candidate: ", "Exceptional repeat: ", "Possible match: ")
    canonical = next((label[len(p):] for p in prefixes if label.startswith(p)), label)
    model = next((m for m in cfg["models"] if m["name"] == canonical), None)
    if model is None:
        # An unknown result might have been named by a later model definition.
        return classify(deal, cfg) if label.startswith("Unidentified") and cfg.get("alert_unidentified", False) else None
    if not model.get("enabled", True):
        return None
    p = price_value(deal["price"])
    if p is None and (model["exceptional_only"] or not cfg["include_negotiable_known"]):
        return None
    if p is not None and p > model["max_price"]:
        return None
    candidate = label.startswith(("Possible match: ", "Exceptional repeat candidate: "))
    prefix = ("Exceptional repeat candidate: " if model["exceptional_only"] else "Possible match: ") if candidate else ("Exceptional repeat: " if model["exceptional_only"] else "")
    return dict(deal, model=prefix+canonical, limit=model["max_price"], numeric_price=p)

def filter_queued(st, cfg):
    # Pending/retry entries must respect newly saved prices and blocked words.
    st['pending'] = [d for i in st['pending'] if (d:=refresh_queued(i,cfg))]
    st['queue'] = {k:d for k,i in st['queue'].items() if (d:=refresh_queued(i,cfg))}

def scan(st,cfg):
    filter_queued(st,cfg)
    if st['pending']:
        return output(st,cfg)
    if time.time() < st.get('next_scan',0):
        return output(st,cfg)
    if VISION is not None:
        VISION.start_scan()
    recent = max(1,min(3,int(cfg['recent_pages'])))
    history = max(recent, min(49,int(cfg['history_pages'])))
    cursor = max(recent,min(history,st.get('history',recent)))
    pages = list(range(recent))+[cursor]
    success = 0
    candidates = {}
    for page in pages:
        try:
            items = get_page(page)
            success += 1
        except Exception as e:
            print(f'Bazos page {page}: {e}',file=sys.stderr)
            # On blocking/network failures stop rather than repeatedly request.
            break
        for item in items:
            key = item['id']
            if not eligible(item,cfg):
                st['queue'].pop(key,None)
                continue
            candidates[key] = (item,classify(item,cfg))
        if page == cursor:
            st['history'] = recent if cursor >= history else cursor+1
        time.sleep(0.7)
    if VISION is not None and candidates:
        # Prepare the reference index even when all photos have readable labels.
        VISION.prepare_index()
    # Spend the bounded photo budget on vague names before obvious text matches.
    ordered = sorted(candidates.values(),key=lambda pair: pair[1] is not None and not pair[1]["model"].startswith("Unidentified"))
    manual_review = []
    for item, deal in ordered:
        key = item["id"]
        if VISION is not None:
            deal = VISION.review(item,deal)
        if deal and deal["model"].startswith("Unidentified") and not cfg.get("alert_unidentified",False):
            # Keep cheap, inconclusive candidates visible in HA without Signal noise.
            manual_review.append(deal)
            deal = None
        if deal and better(deal,st['notified'].get(key)):
            st['queue'][key] = deal
        else:
            st['queue'].pop(key,None)
    if success and success < len(pages):
        st['history'] = recent
    if success < len(pages):
        st['failures'] = st.get('failures',0)+1
        st['next_scan'] = time.time()+min(3600,300*2**min(st['failures'],3))
    else:
        st['failures'] = 0
        st['next_scan'] = 0
    result = output(st,cfg)
    result["review"] = manual_review[:30]
    if success < len(pages):
        print('Bazos scan incomplete; retry backoff active.',file=sys.stderr)
    return result

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['scan','ack','preview','test-page'])
    args = parser.parse_args()
    cfg=json.loads((ROOT/'models.json').read_text())
    if args.action == 'test-page':
        items=get_page(0)
        print(json.dumps({'cards':len(items),'examples':items[:3]},ensure_ascii=False,indent=2))
        return
    if args.action == 'preview':
        items=get_page(0)
        print(json.dumps([d for i in items if (d:=classify(i,cfg))],ensure_ascii=False,indent=2))
        return
    with (ROOT/'watcher.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st=read_state()
        if args.action == 'ack':
            for deal in st['pending']:
                key=deal['id']
                st['notified'][key]={'numeric_price':deal['numeric_price'],'at':time.time()}
                st['queue'].pop(key,None)
            st['pending']=[]
            # Ads typically expire after two months; keep IDs for 120 days.
            st['notified']={k:v for k,v in st['notified'].items() if v.get('at',0)>time.time()-120*86400}
            save(st)
            print('{"acked":true}')
        else:
            print(json.dumps(scan(st,cfg),ensure_ascii=False))

if __name__ == '__main__':
    main()
