"""Buduje vault.json – spis utworów z „Sesh's MIDI Vault” (gry, filmy, seriale, anime, rock) i polskich kolęd z Wikimedia Commons.

Pliki leżą w repozytorium Seshngames/Sesh-s-MIDI-Vault (wszystkie w głównym folderze), aplikacja pobiera je przez
raw.githubusercontent.com adresem przypiętym do commita. Nazwy plików są niejednolite (skróty, „Edit by …”), więc skrypt je porządkuje.
Pomijane: ćwiczenia, szkice (WIP), żarty, zepsute i bardzo krótkie pliki, powtórki oraz utwory, które są już w lakh.json / bimmuda.json.

Użycie (w folderze nadrzędnym repozytorium):
    git clone --depth 1 https://github.com/Seshngames/Sesh-s-MIDI-Vault vaultrepo
    python3 pianino/tools/vault_index.py
Wpis: [tytuł, wykonawca albo seria, plik bez .mid, info (7 znaków jak w lakh-info.json), rodzaj: g gra, f film/serial, a anime, m muzyka]
Kolędy (`k`): [tytuł, numer strony w Commons, ścieżka na upload.wikimedia.org, sekundy] – poziom liczy aplikacja po pobraniu.
"""
import asyncio, functools, http.server, json, os, re, subprocess, threading, unicodedata
from urllib.parse import quote
from playwright.async_api import async_playwright

REPO, CLONE, R = 'Seshngames/Sesh-s-MIDI-Vault', 'vaultrepo', 'pianino/'

# nazwa w pliku → nazwa w aplikacji
NAMES = dict(x.split('=') for x in '''LOZ=The Legend of Zelda|FF=Final Fantasy|FF III=Final Fantasy III|FF V=Final Fantasy V|FF VII=Final Fantasy VII|FF VIII=Final Fantasy VIII|SOD=System of a Down|GOT=Game of Thrones|HoMM2=Heroes of Might and Magic II
Witcher=The Witcher|Witcher 3=The Witcher|TF2=Team Fortress 2|WoW=World of Warcraft|Jo Jo's Bizarre Adventure=JoJo's Bizarre Adventure|EIFEL 65=Eiffel 65|RHCP=Red Hot Chili Peppers|QOTSA=Queens of the Stone Age|ACDC=AC/DC|Amon_Amarth=Amon Amarth
Mario=Super Mario|Mario Bros=Super Mario|Mario Bros III=Super Mario|Mario 64=Super Mario|Super Mario Sunshine=Super Mario|DOOM=Doom|DOOM 2=Doom|DOOM 64=Doom|DOOM 2016=Doom|Diablo 2=Diablo|Lynrd Skynrd=Lynyrd Skynyrd|Lindsay Stirling=Lindsey Stirling
The Weekend=The Weeknd|Rhianna=Rihanna|Evanescense=Evanescence|The Beegees=Bee Gees|Back Street Boys=Backstreet Boys|Beach Boys=The Beach Boys|Rolling Stones=The Rolling Stones|The Eagles=Eagles|Guns n Roses=Guns N' Roses|50 CENT=50 Cent|2pac=2Pac|Aha=a-ha
Xibit=DMX|Mark Morisson=Mark Morrison|Dethklokk=Dethklok|Dragonage Inquisition=Dragon Age Inquisition|Kingdom Come Deleiverance=Kingdom Come: Deliverance|Darksouls=Dark Souls|Darksouls II=Dark Souls II|Smash Bros=Super Smash Bros|Kings Field=King's Field|Bass Hunter=Basshunter
Pirates of the Carribean=Pirates of the Caribbean|Attack On Titan=Attack on Titan|He Man=He-Man|Cup Head=Cuphead|Bare Naked Ladies=Barenaked Ladies|Battle Toads=Battletoads|Rayman Ledgends=Rayman Legends|Red Dead 2=Red Dead Redemption 2|Starcraft Broodwar=StarCraft
West World=Westworld|DBZ ultimate battle=Dragon Ball Z|Dragon Ball Super=Dragon Ball|Dragon Ball Z=Dragon Ball|Wii Channels=Nintendo Wii|X FILES=The X-Files|The Jungle Books=The Jungle Book|Dwayne Johnson=Moana|Halo 2=Halo|Halo 3=Halo|Halo CE=Halo|Halo Reach=Halo|Halo 3 ODST=Halo
Halo Combat Evolved=Halo|Halo Music Evolved=Halo|The Talking Heads=Talking Heads|White Stripes=The White Stripes|B52s=The B-52's|Israel Kamakawiwoole=Israel Kamakawiwoʻole|Spyro The Dragon=Spyro|Spyro 2=Spyro|Silent Hill 2=Silent Hill|Silent Hill 3=Silent Hill|Bach=Johann Sebastian Bach
Beethoven=Ludwig van Beethoven|Paganini=Niccolò Paganini|Prokofiev=Sergei Prokofiev|Rachmaninov=Sergei Rachmaninoff|Shostakovich=Dmitri Shostakovich|Tarrega=Francisco Tárrega|Gershwin=George Gershwin|Takeo Ischi=Takeo Ischi|L70ETC=World of Warcraft
Yugioh=Yu-Gi-Oh!|My Neighbour Totoro=My Neighbor Totoro|Kirby 64=Kirby|PPK=PPK|AQUA=Aqua|Elena Siegman=Elena Siegman|Dragonforce=DragonForce|Doom=Doom|Pokemon Stadium=Pokemon|Pokemon Mystery Dungeon=Pokemon|Metal Slug 3=Metal Slug|Two Steps From Hell=Two Steps from Hell|Men At Work=Men at Work|NHK ni Youkoso OP 1=NHK ni Youkoso'''.replace('\n', '|').split('|'))

GAMES = set('''The Legend of Zelda|Runescape|Heroes of Might and Magic II|Animal Crossing|Final Fantasy|Final Fantasy III|Final Fantasy V|Final Fantasy VII|Final Fantasy VIII|Doom|Double Dragon|Fire Emblem|Mario & Luigi Partners In Time|Pokemon|Everquest|Super Mario|Mega Man II|The Witcher|Deltarune
Dragon Age Inquisition|Halo|Mario Kart 64|Silent Hill|Among Us|Dr. Mario|Driver 2|Fable|Minecraft|Quake II|S.T.A.L.K.E.R. Clear Sky|S.T.A.L.K.E.R.|Stronghold|Team Fortress 2|World of Warcraft|Age of Empires|Age of Empires 2|Age of Mythology|Bard's Tale|Battletoads|DDR|Deus Ex|Diablo|Donkey Kong 64
Gunbound|Kingdom Come: Deliverance|Kirby|Luigi's Mansion|Metal Slug|Portal|Portal 2|Secret of Mana|Sims 2|Super Smash Bros|Spyro|Street Fighter II|Terraria|Touhou|Wario Land 3|Wario Land 4|Yakuza|Arcade|Banjo Tooie|Beat Eat Nest|Bioshock Infinite|Cuphead|Dark Souls|Dark Souls II|Dwarf Fortress
Europa Universalis IV|For Honor|GTA IV|King's Field|Mabinogi Saga|Mario Party 2|Mario Party Advance|Metal Gear Solid 3|Mortal Kombat|Mount and Blade Warband|Neverwinter Nights|Pacman|Papers Please|Persona 5|Rayman Legends|Red Dead Redemption 2|Shovel Knight|StarCraft|Stardew Valley|Super Metroid|TABS|Tetris
Turok Evolution|Ultima Online|Undertale|Voile The Magical Library|WIPEOUT|Warframe|Nintendo Wii|Worms|Yoshi's Island|Fortnite|Video Game Medley'''.replace('\n', '|').split('|'))
FILMS = set('''TRON Legacy|Game of Thrones|Monty Python|The Office|Rick and Morty|Star Trek|Stargate Atlantis|Thomas The Tank Engine|28 Days Later|Pulp Fiction|Scooby Doo|Westworld|Animaniacs|Babar|Batman|Beavis and Butthead|Conan the Barbarian|Danger Mouse|Dukes of Hazzard|Futurama|Gravity Falls|Happy Tree Friends|He-Man
Jackass|James Bond|King of the Hill|Lone Ranger|Moana|Napoleon Dynamite|Pingu|Pink Panther|Pirates of the Caribbean|Power Rangers|Ratatouille|Requiem for a Dream|Robin Hood Men in Tights|Rocky Horror Picture Show|Sherlock|South Park|Team America|That 70s Show|The Jungle Book|The Mandalorian|The X-Files|Willy Wonka
Woody Woodpecker|X-Men|Star Wars|Indiana Jones|Family Guy|Halloween|Jurassic Park|Mission: Impossible|The Addams Family|Fresh Prince of Bel Air|Sesame Street|Seinfeld|Terminator 2|Tales from the Crypt|The Good, the Bad and the Ugly|Harry Potter|Aladdin|Deliverance|The Red Green Show|The Price is Right|Shrek'''.replace('\n', '|').split('|'))
ANIME = set('''Samurai Champloo|JoJo's Bizarre Adventure|Whisper of the Heart|My Neighbor Totoro|Fist of the North Star|Initial D|Spirited Away|Attack on Titan|Death Note|Dragon Ball|Kill La Kill|Mobile Suit Gundam 0083|One Piece|Vinland Saga|Berserk|Hajime no ippo|Nintama|Osomatsu san|Spice and Wolf|The Promised Land|Tokyo Ghoul|Yu-Gi-Oh!'''.split('|'))

# pliki bez „Wykonawca - Tytuł”: nazwa po uporządkowaniu → (wykonawca albo seria, tytuł)
ONE = {k: (a, t) for k, a, t in (x.split('=') for x in '''Adele Someone like you=Adele=Someone Like You|Beethoven_Symphony_No._5_1st_movement_Piano_solo=Ludwig van Beethoven=Symphony No. 5, 1st movement|DUEL OF FATES=Star Wars=Duel of the Fates|Duel of the Fates=Star Wars=Duel of the Fates|Duel on Mustafar Medley=Star Wars=Duel on Mustafar Medley
Darude_Sandstorm_-_Piano=Darude=Sandstorm|Diggy Diggy Hole=Yogscast=Diggy Diggy Hole|Dueling Banjos=Deliverance=Dueling Banjos|Epic Sax Guy=SunStroke Project=Epic Sax Guy|Erik Satie Gymnopedie No.1=Erik Satie=Gymnopedie No. 1|Erik Satie=Erik Satie=Gymnopedies|Family Guy Theme=Family Guy=Theme
Flight of the Bumblebee FINAL=Nikolai Rimsky-Korsakov=Flight of the Bumblebee|Fortnite Default Dance=Fortnite=Default Dance|Fortnite Dance=Fortnite=Dance|Fresh Prince of Bel Air=Fresh Prince of Bel Air=Theme|Fresh Prince of Bel Air 2=Fresh Prince of Bel Air=Theme|Green Sleeves Fast=Melodia ludowa=Greensleeves|Greensleeves=Melodia ludowa=Greensleeves
Hallelujah=Leonard Cohen=Hallelujah|Halloween Theme=Halloween=Theme|Hark the Herald Angels Sing 2=Christmas carol=Hark the Herald Angels Sing|Heartache_Undertale_OST_14=Undertale=Heartache|House_Stark_Piano_Medley_Game_of_Thrones=Game of Thrones=House Stark Medley|Indiana Jones=Indiana Jones=Theme|Indys First Adventure=Indiana Jones=Indy's First Adventure
Iron_Maiden_Medley=Iron Maiden=Medley|Jurassic Park Theme=Jurassic Park=Theme|King of the Hill Theme 2=King of the Hill=Theme|La Vie En Rose=Edith Piaf=La Vie en Rose|Levan Polkka=Melodia ludowa=Ievan Polkka|Listen to Your Heart=Roxette=Listen to Your Heart|Macarena2=Los Del Rio=Macarena|Mario Theme V2=Super Mario=Theme|Mii_Channel=Nintendo Wii=Mii Channel
Mission Impossible=Mission: Impossible=Theme|Moblin=The Legend of Zelda=Moblin|Monster Mash=Bobby Pickett=Monster Mash|Monster Mash 2=Bobby Pickett=Monster Mash|Old Town Road=Lil Nas X=Old Town Road|Pachelbel_Canon_in_D_Fast_Easy_Version=Johann Pachelbel=Canon in D (easy)|Puff the Magic Dragon=Peter, Paul and Mary=Puff the Magic Dragon
Ride of the Valkyries=Richard Wagner=Ride of the Valkyries|Scatman=Scatman John=Scatman|Scotland the Brave=Melodia ludowa=Scotland the Brave|Seasame Street Theme=Sesame Street=Theme|Seinfeld Theme=Seinfeld=Theme|Shape Of My Heart=Sting=Shape of My Heart|Star of the County Down=Melodia ludowa=Star of the County Down|Swallowtail Jig=Melodia ludowa=Swallowtail Jig
Tales of the Cryptkeeper Theme=Tales from the Crypt=Theme|Terminator 2 Theme=Terminator 2=Theme|The Good The Bad & The Ugly=The Good, the Bad and the Ugly=Theme|The Good The Bad & The Ugly 2=The Good, the Bad and the Ugly=Theme|The Most Mysterious Song On The Internet=FEX=Subways of Your Mind|The Parting Glass=Melodia ludowa=The Parting Glass
The Price is Right=The Price is Right=Theme|Through The Fire And Flames=DragonForce=Through the Fire and Flames|Trainer_Red_Battle=Pokemon=Trainer Red Battle|Tunak Tunak Tun=Daler Mehndi=Tunak Tunak Tun|Tunak Tunak Tun 2=Daler Mehndi=Tunak Tunak Tun|Twinkle Twinkle Little Star=Melodia ludowa=Twinkle Twinkle Little Star|UNDER PRESSURE=Queen=Under Pressure
UR A WIZARD HARRY=Harry Potter=Hedwig's Theme|Waluigi Pinball=Mario Kart DS=Waluigi Pinball|Williams,_John_-_The_Imperial_March=Star Wars=The Imperial March|Imperial March=Star Wars=The Imperial March|The Empire Strikes Back Finale=Star Wars=The Empire Strikes Back Finale|Wonderwall_-_Oasis-_Piano=Oasis=Wonderwall|palästinalied=Melodia ludowa=Palästinalied
A Whole New World=Aladdin=A Whole New World|Adam's Family Theme=The Addams Family=Theme|All I want for christmas is you=Mariah Carey=All I Want for Christmas Is You|BABY SHARK=Pinkfong=Baby Shark|DespacitoGuitar=Luis Fonsi=Despacito|Don't Worry Be Happy=Bobby McFerrin=Don't Worry Be Happy|Dragostea Din Tei=O-Zone=Dragostea Din Tei
Europe The Final Countdown=Europe=The Final Countdown|Genie in a bottle=Christina Aguilera=Genie in a Bottle|Hurt=Johnny Cash=Hurt|In The Hall Of The Mountain King=Edvard Grieg=In the Hall of the Mountain King|Minecraft_Theme_Sweden_Calm=Minecraft=Sweden|Moskau=Dschinghis Khan=Moskau|Rachmaninov Piano Concerto 2=Sergei Rachmaninoff=Piano Concerto No. 2
Rasputin=Boney M.=Rasputin|Requiem For a Dream=Requiem for a Dream=Lux Aeterna|Requiem For a Dream 2=Requiem for a Dream=Lux Aeterna|Rock me Amadeus=Falco=Rock Me Amadeus|Sonate No. 14=Ludwig van Beethoven=Moonlight Sonata, 1st movement|Soviet Anthem=Hymn=Hymn ZSRR|National Anthem=Hymn=O Canada|Shreksophone=Shrek=Shreksophone
TRON Legacy=TRON Legacy=Theme|West World Theme 1=Westworld=Theme|Video Game Medly 1=Video Game Medley=Medley|James Bond=James Bond=Theme|Pink Panther=Pink Panther=Theme|Scooby Doo=Scooby Doo=Theme|Dragon Ball=Dragon Ball=Theme|Mary Had A Little Lamb=Melodia ludowa=Mary Had a Little Lamb|Futurama=Futurama=Theme|Pingu=Pingu=Theme
Battle Hymn=Melodia ludowa=Battle Hymn of the Republic|Tetris=Tetris=Theme|Rolandskvadet=Melodia ludowa=Rolandskvadet|Yankovic,_Weird_Al_-_What_If_God_Smoked_Cannabis_=Bob Rivers=What If God Smoked Cannabis|Damdarian=Różne=Damdarian|Medieval Moonlight=Różne=Medieval Moonlight|Trotto Medieval Dance=Melodia ludowa=Trotto
Vinland Saga OP MUKANJYO=Vinland Saga=Mukanjyo|Nightsong=Różne=Nightsong|Pen Pineapple Apple Pen (PPAP)=Pikotaro=PPAP|A Pittance of Time=Terry Kelly=A Pittance of Time|Fresh Prince=Fresh Prince of Bel Air=Theme|DEVILOVANIA=Undertale=Devilovania|Dance Till You're Dead 1=Różne=Dance Till You're Dead|Dance Till You're Dead 2=Różne=Dance Till You're Dead
Time of your life=Green Day=Good Riddance (Time of Your Life)|Time of your life 2=Green Day=Good Riddance (Time of Your Life)|Taps=Hymn=Taps|TAPS=Hymn=Taps|The Dissapearance of Hatsune Miku=Hatsune Miku=The Disappearance of Hatsune Miku'''.replace('\n', '|').split('|'))}
# ćwiczenia, szkice, żarty i pliki, o których nic nie wiadomo
SKIP = re.compile(r"\bWIP\b|exercises|arpeggios|the lick|artificial intelligence|EEEAAAOOO|HEYYEY|ram ranch|pornhub|big matsuno|bad time trio|galaxy collapse|kyujin|town2|battle of sudden|tino mori|vampire masquerade|retribution for|royal (cadence|entrance)|hubble ascending|video game medl|ultimate russian|prelude_in_b|wedding march|DDR Captain|red green|stfu|movie themes|megafresh|\bsoviet|prussian|national anthem|\bhighs\b|\blows\b|no bass|bass no\b", re.I)
FIX = [(r'\bLTTP\b', 'A Link to the Past'), (r'\bOOT\b', 'Ocarina of Time'), (r'\bWW\b', 'The Wind Waker'), (r'\bMM\b', "Majora's Mask"), (r'\bALBW\b', 'A Link Between Worlds'), (r'\bPH\b', 'Phantom Hourglass'), (r'\bOverwold\b', 'Overworld'),
       (r"^Chop Suey$", 'Chop Suey!'), (r'^I-E-A-I-A-I-O$', 'I-E-A-I-A-I-O'), (r'^Rains of Castamere3', 'Rains of Castamere'), (r'^S7 Truth$', 'Truth'), (r"^Moana – ", ''), (r'^Camille – ', ''), (r'^Tetris Main Theme$|^THEME SIMPLE$', 'Theme'), (r'^UNDERWATER$', 'Underwater'), (r'^Paper$', 'Papercut'), (r'^Main Theme – ', 'Theme – '), (r'^Level(\d)$', r'Level \1'), (r'^(?i:gotta catch em all)$', 'Gotta Catch \'Em All'), (r' \(YT Bellamy$', ''), (r'Hapiness', 'Happiness'), (r'Necesseties', 'Necessities'), (r'^Hokuto no ken – (Ai Wo Torimodose).*', r'\1'), (r'\bDescipl', 'Discipl'), (r'\bOne More Light\b', 'One More Light'), (r'^Late Goodbye cut$', 'Late Goodbye'), (r'^Stanke Eater$', 'Snake Eater')]
CAROLS = [['Dzisiaj w Betlejem', 29938267, 'e/e3/Dzisiaj_w_Betlejem.mid', 170], ['Gdy się Chrystus rodzi', 29938269, '5/5a/Gdy_się_Chrystus_rodzi.mid', 229], ['Gdy śliczna Panna', 29938270, 'a/ab/Gdy_śliczna_Panna.mid', 232],
          ['Jezus malusieńki', 29938273, 'c/cf/Jezus_malusieńki.mid', 242], ['Lulajże, Jezuniu', 29938275, '5/56/Lulajże,_Jezuniu.mid', 186], ['Mizerna, cicha', 29938276, '3/38/Mizerna,_cicha.mid', 159],
          ['Oj, maluśki, maluśki', 29938277, 'c/c2/Oj,_maluśki,_maluśki.mid', 204], ['Przybieżeli do Betlejem', 29938280, 'c/c9/Przybieżeli_do_Betlejem.mid', 167], ['Pójdźmy wszyscy do stajenki', 29938279, '6/6d/Pójdźmy_wszyscy_do_stajenki.mid', 127],
          ['W żłobie leży', 29938285, 'd/df/W_żłobie_leży.mid', 150], ['Wśród nocnej ciszy', 29938288, '9/98/Wśród_nocnej_ciszy.mid', 153]]
ORDER = ['Wśród nocnej ciszy', 'Lulajże, Jezuniu', 'Przybieżeli do Betlejem', 'Dzisiaj w Betlejem', 'Pójdźmy wszyscy do stajenki', 'W żłobie leży', 'Gdy się Chrystus rodzi', 'Jezus malusieńki', 'Mizerna, cicha', 'Gdy śliczna Panna', 'Oj, maluśki, maluśki']


def norm(s):  # to samo co lakhNorm() w aplikacji
    s = unicodedata.normalize('NFD', s.lower().replace('ł', 'l'))
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r"['’`]", '', s).replace('&', ' and ')).strip()


def key(a, t):  # to samo co nxId()
    return ' '.join(sorted(w for w in norm(a).split() if w not in ('the', 'and'))) + '|' + norm(t)


def parse(f):
    """nazwa pliku → (wykonawca, tytuł) albo None"""
    s = re.sub(r"\s*-?\s*\(?\b(edit(ed)?|modified)\b( and rearranged)? +by.*$", '', f, flags=re.I)
    s = re.sub(r'[\s-]+(Sesh|Plasmus642|PatryksMIDI|Pianoer1|Wildrage|TiskoZ|Livin|Meds|Grey42|Song by Semi|\(ver 3 by madm0zart\)|10CD|\d\d-\d\d|\(?N-?F\)?|Fixed|\{v2\})(?=$|\s+-)', '', s).strip(' -')
    if SKIP.search(s): return None
    s = re.sub(r'^(Amon_Amarth|Amon Amarth) [-—] ', 'Amon Amarth - ', s)
    p = [x.strip() for x in re.split(r'\s+[-—]\s*|\s*-\s+', s) if x.strip()]
    if s in ONE: return ONE[s]
    if not p: return None
    if p[0] in ONE and (len(p) == 1 or not re.search(r'theme|main|opening|minecraft', p[1], re.I)) and p[0] not in ('TRON Legacy', 'Dragon Ball', 'Futurama', 'Pingu', 'James Bond', 'Tetris'): return ONE[p[0]]
    if len(p) == 1: return None
    a, t = NAMES.get(p[0], p[0]), p[1:]
    if p[0] == 'MIDI Masters': a, t = NAMES.get(t[0], t[0]), t[1:]
    if a == 'World of Warcraft' and p[0] == 'L70ETC': t = [t[0]]
    # dopiski o instrumencie to inna wersja tego samego utworu, a nie inny tytuł
    inst = r'(solo |full |acoustic |finger |alto |string |brass |simple |both |all |for one |two |\d |alternative )*(guitar|sax|piano|pianos|violin|flute|brass|orchestra|orchestral|instruments?|synth|harpsicord|trumpet|trombone|quartet|duet|trio|arranged|remix|mandolins?|drip|cut|cello contrabass|wood wind)( piano| quartet| vers| solo)*'
    while len(t) > 1 and re.fullmatch(inst, t[-1], re.I): t.pop()
    t = ' – '.join(t)
    t = re.sub(r'\s+(v ?\d|V\d|vers ?\d|version \d|\(?(solo )?piano( vers)?\)?|acoustic guitar|DUET|TRIO|cut|Fixed|Arranged|2 violin|Version)$', '', t, flags=re.I)
    t = re.sub(r'\s+(v\d|piano)$', '', re.sub(r'_+', ' ', t), flags=re.I).strip(' -')
    if re.fullmatch('main theme', t, re.I): t = 'Theme'
    t = re.sub(r'\s+–\s*(NF.*|Piano( \d| Sax| Strings| Xose| Flute Clarinet| – .*)?|Nohpets|Simple|Acoustic|Viola|Melody|TTBB|Eosthyr|Claude the Pianist|One guitar|Version 2.*|Vocals Sax|piano and flute|Plasmus642|Stripped Bass|Kishi Bashi|\(Better version\).*|(?=$))$', '', t)
    if a not in GAMES and a not in FILMS and a not in ANIME and a != 'Tool': t = re.sub(r'(?<!No\.)\s+\d$|(?<=Thunderstruck)2$', '', t)
    t = re.sub(r'\s+(guitar|for one guitar)$', '', t, flags=re.I) if a in ('Tool', 'Eagles', 'John Denver') else t
    for x, y in FIX: t = re.sub(x, y, t)
    return a, t[:1].upper() + t[1:]


JS = """async us=>{const o=[];for(let i=0;i<us.length;i++){try{const b=await(await fetch('/'+us[i])).arrayBuffer(),s=parseMidi(b,'x');s.src='';const tr=new Set(defaultTracks(s)),mel=s.notes.filter(n=>tr.has(n.track)),
 used=new Set(s.notes.map(n=>n.track)),f=songLevel(s),m=songLevel(Object.assign({},s,{notes:mel})),h=hands(s,mel.map(n=>({m:n.note,track:n.track})));let l=0;for(const n of mel)if(h({m:n.note,track:n.track})==='L')l++;
 o[i]={m:m.lvl,f:f.lvl,d:Math.round(f.dur),md:Math.round(m.dur),t:used.size,mn:mel.length,p:tr.size===used.size&&l>0&&l<mel.length,z:b.byteLength,nm:s.tracks[[...tr][0]]||'',sum:s.notes.reduce((a,n)=>(a*31+n.note)%1000003,7)}}catch(e){o[i]={e:String(e)}}}return o}"""


async def analyze(files):
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=os.getcwd()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    async with async_playwright() as p:
        b = await p.chromium.launch(); pg = await b.new_page()
        await pg.route('**/fonts.g*/**', lambda r: r.abort())
        await pg.goto(f'http://127.0.0.1:{srv.server_port}/pianino/index.html')
        out = []
        for i in range(0, len(files), 60): out += await pg.evaluate(JS, [CLONE + '/' + quote(f + '.mid') for f in files[i:i + 60]])
        await b.close()
    return out


D36 = '0123456789abcdefghijklmnopqrstuvwxyz'


def main():
    git = lambda *a: subprocess.check_output(['git', '-C', CLONE, '-c', 'core.quotepath=off', *a], text=True)
    sha = git('rev-parse', 'HEAD').strip()
    files = [f[:-4] for f in git('ls-tree', '-z', '--name-only', 'HEAD').split('\0') if f.endswith('.mid')]
    lakh = json.load(open(R + 'lakh.json')); names = json.load(open(R + 'lakh-info.json'))['n']
    have = {key(names.get(a, a), re.sub(r'\.\d+$', '', t)) for a, ts in lakh['a'] for t in ts} | {key(x[1], x[0]) for x in json.load(open(R + 'bimmuda.json'))['s']}
    par = [(f, parse(f)) for f in files]
    lost = [f for f, p in par if not p]
    old = [f for f, p in par if p and key(*p) in have]
    par = [(f, p) for f, p in par if p and key(*p) not in have]
    info = asyncio.run(analyze([f for f, _ in par]))
    out, sums, bad, dup = [], set(), [], []
    for (f, (a, t)), x in zip(par, info):
        if 'e' in x or x['d'] < 25 or x['mn'] < 30 or x['z'] > 1500000: bad.append(f); continue
        if x['sum'] in sums: dup.append(f); continue
        sums.add(x['sum'])
        k = 'p' if x['p'] else 's' if x['t'] == 1 else 'm'
        sc = 4 + (2 if 90 <= x['d'] <= 420 else -2 if x['d'] < 45 or x['d'] > 900 else 0) + (2 if re.search(r'melod|vocal|voice|lead', x['nm'], re.I) else 0) - (2 if x['md'] < 0.45 * x['d'] else 0) + (k == 'p')
        d = min(1295, round(x['d'] / 5))
        g = 'g' if a in GAMES or a.startswith('Mario Kart') else 'f' if a in FILMS else 'a' if a in ANIME else 'm'
        out.append([t, a, f, '%d%d%s%s%s%s%d' % (x['m'], x['f'], D36[min(35, x['t'])], D36[d // 36], D36[d % 36], k, max(1, min(9, sc))), g])
    out.sort(key=lambda s: (norm(s[1]), norm(s[0]), s[2]))
    carols = sorted(CAROLS, key=lambda c: ORDER.index(c[0]))
    json.dump({'repo': REPO, 'sha': sha, 'n': len(out), 's': out, 'k': carols}, open(R + 'vault.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    print(len(files), 'plików →', len(out), 'w spisie,', len({key(s[1], s[0]) for s in out}), 'utworów; już były:', len(old), '; te same nuty:', len(dup), '; krótkie/zepsute:', len(bad), '; pominięte:', len(lost))
    print('POMINIĘTE:', ' | '.join(lost)); print('KRÓTKIE:', ' | '.join(bad))


main()
