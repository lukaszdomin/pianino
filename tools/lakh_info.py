"""Krok 2 spisu lakh-info.json (po tools/lakh_analyze.py, w folderze nadrzędnym repozytorium).

Dla każdego pliku, w kolejności z lakh.json (potem bimmuda.json), 7 znaków:
  [poziom melodii 0–3][poziom całości 0–3][liczba ścieżek, 36][czas/5 s, 2 znaki, 36][rodzaj][ocena 0–9]
Rodzaj: p – fortepian na dwie ręce, m – melodia rozpoznana, s – sama melodia, x – zepsuty, d – kopia innej wersji.
Do tego poprawione nazwy wykonawców („Jackson_Michael”, „ANKA_PAUL”, „Amos,_Tori” → imię i nazwisko).
"""
import json, re, unicodedata

R = 'pianino/'
L = json.load(open(R + 'lakh.json')); B = json.load(open(R + 'bimmuda.json')); O = json.load(open('an.json'))
FN = set('''aaron adam adriano al alan alain albert alex alexander alfred alice alicia alison amanda amy ana andre andrea andreas andrew andy angelo anita ann anna anne annie anthony antonello antonio antonin
aretha art arthur astrud barbara barry bela ben benny bernd bernard bert bette bill billy bing bo bob bobby bonnie brenda brian britney bruce bryan buddy burt carl carlos carly carole caroline cat celine cesar charles charlie cher chet chris christian christina christopher chuck claude cliff
clint cole connie count craig curtis cyndi dan daniel danny dave david dean debbie della demis diana dick dinah dionne dolly don donald donna donny duke dusty earl ed eddie eddy edith edvard edward elaine ella elmer elton elvis engelbert enrique ennio erasure eric erik ernest erroll eros errol etta eugene eva evelyn fabrizio fats felix floyd francesco francis franco frank frankie franz fred
freddie freddy frederic gary gene george georges georg gerry gianna gianni gilbert gino giorgio giovanni giuseppe glen glenn gloria gordon graham grover guy hank harold harry heino helen helene henry herb herbie herbert herman howard huey hugo ian irene irving isaac ivan jack jackie jacques james jamiroquai jan janet janis jason jay jean jeff jennifer jerry jesse jessica jim jimi jimmy jo joan joaquin joe joel johann johannes john johnny jon
jose joseph josh joshua juan judy julie julio jurgen justin kate kathy keith ken kenny kim klaus kris kylie lara larry laura lee len lenny leo leon leonard leroy les lionel lisa liza loreena lou louis lucio lucio ludwig luis luther lynn mango marc marco marcos maria mariah mark marlene martin marvin mary matt maurice maurizio max mel merle michael michel mick miguel mike miles mina muddy nana nancy nat natalie neil nek nelson nicki nina nino
olivia oscar otis ottmar otto ozzy pat patsy patti patty paul paula peggy percy perry pete peter petula phil pierre pino quincy ralph ramones randy raphael ray reba renato rene ricardo rich richard rick ricky riccardo rita rob robbie robert roberta roberto rod roger roland ron ronnie rosie roxanne roy ruben rudi russ ry sam samantha sammy sandra santo sarah scott sergei sergio shania sheena sheryl shirley simon smokey sonny sophie
stan stephen steve stevie sting sue suzanne sylvester tammy teddy terence terry tina toby tom tommy toni tony tori tracy trini udo umberto van vasco vic vicky victor vince vinicius waylon wayne whitney will willie willy wilson wolfgang woody zucchero antonín maurice camille edward gustav hector igor scarlatti domenico'''.split())
KEEP = set('''AC_DC Lee_Aaron Barclay_James_Harvest Bart_Herman Billie_Jo_Spears Boney_James Boy_George Captain_Jack Cheryl_Lynn DJ_Paul_Elstak Dr._John Fat_Larry_s_Band
Guesch_Patti Lipps,_Inc. Little_Eva Little_Richard Little_Tony Marky_Mark Mungo_Jerry Phyllis_Nelson Pink_Floyd Rickie_Lee_Jones Sammy_Davis,_Jr. Scatman_John Steely_Dan
Sugar_Lee_Hooper Sugar_Ray Vera_Lynn Vicki_Sue_Robinson Weird_Al_Yankovic Wet_Willie England_Dan Black_Rob'''.split())  # nazwy, które wyglądają na odwrócone, ale nie są

FLIP = set('''Baglioni Claudio|Barber Samuel|Brooks Garth|Checker Chubby|Clerc Julien|Delfonics the|FAURE Gabriel|Fossati Ivano|Foundations The|Gillespie Dizzy|Greenbaum Norman|Hawkins Erskine|Holiday Billie
Houston Thelma|Jones Grace|Kamoze Ini|Karas Anton|Kelly R|Laine Cleo|Lewis Ramsey|Malmsteen Yngwie|Powell Bud|Price Lloyd|Reinhardt Django|Stevens Shakin|Theodorakis Mikis|Tyner Mccoy|Valens Ritchie
Williams Deniece|Zamfir Gheorghe|Big Mr.'''.replace('\n', '|').split('|'))  # odwrócone, których nie łapie lista imion


def cap(w):
    return w if len(w) < 2 or not w.isupper() else '-'.join(x[:1] + x[1:].lower() for x in w.split('-'))


def fix(a):
    s = re.sub(r'\s+', ' ', a.replace('_', ' ')).strip()
    if a in KEEP or re.search(r'\d| and | & ', s):
        return s
    m = re.match(r'^([^,.]+)[,.] ?([^,]+)$', s) if ',' in s or re.match(r'^\w{3,}\. \w', s) else None
    if m:
        return ' '.join(cap(w[:1].upper() + w[1:]) for w in (m[2] + ' ' + m[1]).split())
    w = s.split()
    if s in FLIP:
        return ' '.join(cap(x[:1].upper() + x[1:]) for x in w[1:] + w[:1])
    if 2 <= len(w) <= 4:
        low = [x.lower() for x in w]
        if low[0] != 'the' and low[1] in FN and low[0] not in FN:
            return ' '.join(cap(x[:1].upper() + x[1:]) for x in w[1:] + w[:1])
    return s


names = {}
for a, _ in L['a']:
    d = fix(a)
    if d != re.sub(r'\s+', ' ', a.replace('_', ' ')).strip():
        names[a] = d


def norm(s):
    s = unicodedata.normalize('NFD', s.lower().replace('ł', 'l'))
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r"['’`]", '', s).replace('&', ' and ')).strip()


D36 = '0123456789abcdefghijklmnopqrstuvwxyz'
YES = re.compile(r'melod|vocal|voice|vox|sing|lead', re.I)
stat = {}


def code(x, key):
    if 'e' in x or x['mn'] < 12 or x['d'] < 12:
        k, sc = 'x', 0
    else:
        named = bool(YES.search(x['nm']))
        k = 's' if key.startswith('bb') and '|' not in key else 'p' if x['all'] and x['two'] else 's' if x['t'] == 1 else 'm'
        sc = 4 + (2 if 90 <= x['d'] <= 420 else -2 if x['d'] < 45 or x['d'] > 900 else 0) + (2 if named else 0) + (1 if x['dr'] and x['t'] > 3 else 0)
        # melodia powinna iść przez większość utworu i nie być akordami
        cover = x['md'] / max(1, x['d'])
        sc += -2 if cover < 0.45 else 0
        sc += -1 if x['mn'] < 60 else 0
        if k == 'p': sc += 1
        sc = max(1, min(9, sc))
    t = min(359, round(x.get('d', 0) / 5) if x.get('d', 0) < 6480 else 1295)
    return ['%d%d%s%s%s' % (x.get('m', 0), x.get('f', 0), D36[min(35, x.get('t', 0))], D36[t // 36], D36[t % 36]), k, sc, (key, x.get('t'), x.get('d'))]


def mark(codes):
    """Ten sam utwór, tyle samo ścieżek i czas co do sekundy = ta sama wersja pod inną nazwą: zostaje najlepiej oceniona."""
    top = {}
    for n, c in enumerate(codes):
        if c[1] != 'x' and (c[3] not in top or c[2] > codes[top[c[3]]][2]): top[c[3]] = n
    res = ''
    for n, c in enumerate(codes):
        k = c[1] if c[1] == 'x' or top[c[3]] == n else 'd'
        stat[k] = stat.get(k, 0) + 1
        res += c[0] + k + str(c[2])
    return res


out, i = [], 0
for a, ts in L['a']:
    for f in ts:
        out.append(code(O[i], norm(names.get(a, a)) + '|' + norm(re.sub(r'\.\d+$', '', f)))); i += 1
bb = [code(x, 'bb%d' % k) for k, x in enumerate(O[i:])]
json.dump({'sha': L['sha'], 'n': names, 'l': mark(out), 'b': mark(bb)}, open(R + 'lakh-info.json', 'w'), ensure_ascii=False, separators=(',', ':'))
print(stat, len(names))
