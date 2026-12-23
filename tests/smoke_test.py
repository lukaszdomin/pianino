"""Szybki test aplikacji z zasymulowanym keyboardem (bez prawdziwego sprzętu).

Uruchomienie:  python3 tests/smoke_test.py
Wymaga: playwright (pip install playwright) i przeglądarki Chrome/Chromium.
Symuluje starą implementację Web MIDI jak w Web MIDI Browser (tylko forEach,
port „Bluetooth Session 1”, zdarzenia przez onmidimessage i addEventListener).
"""
import asyncio
import os
import shutil
import sys

from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def serve():
    """Lokalny serwer HTTP z folderem aplikacji (jak GitHub Pages), żeby działał fetch('lakh.json')."""
    import functools
    import http.server
    import threading

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return 'http://127.0.0.1:%d/index.html' % srv.server_address[1]

MOCK = """
window.__sent = [];
class In extends EventTarget {
  constructor() { super(); this.id = 'bt1'; this.name = 'Bluetooth Session 1'; this.onmidimessage = null; }
  fire(d) { const ev = new Event('midimessage'); ev.data = new Uint8Array(d);
            if (this.onmidimessage) this.onmidimessage(ev); this.dispatchEvent(ev); }
}
const i = new In(); window.__in = i;
const o = {id: 'bt1', name: 'Bluetooth Session 1', send: b => window.__sent.push(Array.from(b))};
navigator.requestMIDIAccess = async () => ({sysexEnabled: true,
  outputs: {forEach: cb => cb(o, o.id)}, inputs: {forEach: cb => cb(i, i.id)}});
"""


import json
import struct

# Najmniejszy poprawny plik MIDI: jedna nuta C4
TINY_MIDI = (b'MThd' + struct.pack('>IHHH', 6, 0, 1, 96) +
             b'MTrk' + struct.pack('>I', 12) + bytes([0x00, 0x90, 60, 100, 0x60, 0x80, 60, 0, 0x00, 0xFF, 0x2F, 0x00]))


def hard_midi():
    """Gęsty plik: 4-dźwiękowe akordy co 1/16 s na całej klawiaturze → poziom „Trudne”."""
    ev = b''
    for i in range(160):
        chord = [36 + (i * 7) % 24, 52 + (i * 5) % 20, 72 + (i * 3) % 12, 84 + (i * 11) % 12]
        for n in chord:
            ev += bytes([0x00, 0x90, n, 90])
        for k, n in enumerate(chord):
            ev += bytes([12 if k == 0 else 0x00, 0x80, n, 0])
    ev += bytes([0x00, 0xFF, 0x2F, 0x00])
    return b'MThd' + struct.pack('>IHHH', 6, 0, 1, 96) + b'MTrk' + struct.pack('>I', len(ev)) + ev


HARD_MIDI = hard_midi()


def track(name, prog, ch, notes, step):
    """Ścieżka MIDI: nazwa, program (instrument), kanał, lista nut lub akordów, odstęp w tickach."""
    nm = name.encode()
    ev = bytes([0x00, 0xFF, 0x03, len(nm)]) + nm + bytes([0x00, 0xC0 | ch, prog])
    for item in notes:
        chord = item if isinstance(item, (list, tuple)) else [item]
        for n in chord:
            ev += bytes([0x00, 0x90 | ch, n, 90])
        for k, n in enumerate(chord):
            ev += bytes([step if k == 0 else 0x00, 0x80 | ch, n, 0])
    ev += bytes([0x00, 0xFF, 0x2F, 0x00])
    return b'MTrk' + struct.pack('>I', len(ev)) + ev


def song_midi(*tracks):
    return b'MThd' + struct.pack('>IHHH', 6, 1, len(tracks), 96) + b''.join(tracks)


# Piosenka: bas (nisko), pad (akordy), melodia na „Lead 2 (sawtooth)” wysoko – ścieżka bez nazwy „Melody”
POP_MIDI = song_midi(
    track('Bass', 33, 1, [36, 43, 41, 38] * 12, 96),
    track('Pad', 89, 2, [[60, 64, 67], [57, 60, 64]] * 12, 192),
    track('Synth', 81, 3, [72, 74, 76, 79, 76, 74, 72, 71] * 6, 96),
)
# Fortepian na dwie ręce: obie ścieżki zostają zaznaczone
PIANO_MIDI = song_midi(
    track('Right', 0, 0, [72, 74, 76, 77] * 6, 96),
    track('Left', 0, 0, [48, 55] * 12, 96),
)


def tempo_track(bpm):
    us = round(60e6 / bpm)
    ev = bytes([0x00, 0xFF, 0x51, 0x03]) + us.to_bytes(3, 'big') + bytes([0x00, 0xFF, 0x2F, 0x00])
    return b'MTrk' + struct.pack('>I', len(ev)) + ev


# Techno: 130 BPM, perkusja (kanał 10), bas syntezatorowy i melodia na „Lead 2 (sawtooth)”
DANCE_MIDI = song_midi(
    tempo_track(130),
    track('Drums', 0, 9, [36, 38] * 30, 48),
    track('Bass', 38, 1, [36, 36, 43, 41] * 12, 48),
    track('Lead', 81, 0, [72, 74, 76, 79, 76, 74, 72, 71] * 6, 48),
)
# Zespół: perkusja, gitary, bas, bez syntezatorów (100 BPM)
BAND_MIDI = song_midi(
    tempo_track(100),
    track('Drums', 0, 9, [36, 38] * 30, 96),
    track('Bass', 33, 1, [36, 43, 41, 38] * 12, 96),
    track('Guitar', 27, 2, [[60, 64, 67], [57, 60, 64]] * 12, 192),
    track('Melody', 65, 3, [72, 74, 76, 79, 76, 74, 72, 71] * 6, 96),
)
HITS = {'commons': 0, 'bitmidi': 0, 'lakh': 0, 'piano': 0}


def fake_soundfont():
    """Paczka próbek w formacie midi-js-soundfonts: 88 nut A0–C8, każda to 0,3 s sinusa w WAV (zamiast MP3)."""
    import base64
    import math
    names = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']
    rate, n = 8000, 2400
    out = []
    for midi in range(21, 109):
        f = 440 * 2 ** ((midi - 69) / 12)
        pcm = b''.join(struct.pack('<h', int(3000 * math.sin(2 * math.pi * f * i / rate))) for i in range(n))
        wav = (b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * 2, 2, 16) +
               b'data' + struct.pack('<I', len(pcm)) + pcm)
        out.append('"%s%d": "data:audio/wav;base64,%s"' % (names[midi % 12], midi // 12 - 1, base64.b64encode(wav).decode()))
    return ("if (typeof(MIDI) === 'undefined') var MIDI = {};\nMIDI.Soundfont.acoustic_grand_piano = {\n" + ',\n'.join(out) + '\n}').encode()


SOUNDFONT = fake_soundfont()


async def route_piano(page):
    async def piano(route):
        HITS['piano'] += 1
        await route.fulfill(status=200, headers=CORS, content_type='text/javascript', body=SOUNDFONT)
    await page.route('https://raw.githubusercontent.com/gleitz/**', piano)
CORS = {'Access-Control-Allow-Origin': '*'}
COMMONS_JSON = {'query': {'pages': {'111': {'pageid': 111, 'index': 1, 'title': 'File:Chopin-nocturne-test.mid',
    'imageinfo': [{'url': 'https://upload.wikimedia.org/x/Chopin-nocturne-test.mid?utm=1', 'size': 1234,
                   'duration': 95, 'descriptionurl': 'https://commons.wikimedia.org/wiki/File:x'}]}}}}
BITMIDI_JSON = {'result': {'pageTotal': 1, 'results': [
    {'id': 222, 'name': 'Chopin_Waltz_Test.mid', 'downloadUrl': '/uploads/222.mid', 'url': '/x', 'plays': 1500}]}}


async def mock_catalog(page, bitmidi_ok=True):
    async def commons(route):
        await route.fulfill(status=200, headers=CORS, content_type='application/json', body=json.dumps(COMMONS_JSON))

    async def bitmidi(route):
        if bitmidi_ok:
            await route.fulfill(status=200, headers=CORS, content_type='application/json', body=json.dumps(BITMIDI_JSON))
        else:
            await route.fulfill(status=500, headers=CORS, body='err')

    async def midi(route):
        HITS['commons'] += 1
        await route.fulfill(status=200, headers=CORS, content_type='audio/midi', body=TINY_MIDI)

    async def midi_hard(route):
        HITS['bitmidi'] += 1
        await route.fulfill(status=200, headers=CORS, content_type='audio/midi', body=HARD_MIDI)

    await page.unroute('**/*')
    await page.route('https://commons.wikimedia.org/**', commons)
    await page.route('https://bitmidi.com/api/**', bitmidi)
    await page.route('https://upload.wikimedia.org/**', midi)
    await page.route('https://bitmidi.com/uploads/**', midi_hard)

    async def midi_pop(route):
        HITS['lakh'] += 1
        await route.fulfill(status=200, headers=CORS, content_type='audio/midi', body=POP_MIDI)
    await page.route('https://raw.githubusercontent.com/**', midi_pop)
    await route_piano(page)  # zarejestrowane później = ma pierwszeństwo przed midi_pop


async def add_song(page, data, title, src=None, select=True):
    """Dodaje plik MIDI do „Moje utwory” tak jak Katalog (ręczne wgrywanie zostało usunięte)."""
    await page.evaluate("""([b, t, s, sel]) => { const p = addUserSong(new Uint8Array(b).buffer, t, s || undefined);
                           if (sel) selectSong(p); }""", [list(data), title, src, select])


async def go_home(page):
    """Wraca do biblioteki (osobny ekran), jeśli jesteśmy na ekranie grania."""
    if await page.is_visible('#backBtn'):
        await page.click('#backBtn')
    if await page.evaluate("homeTab") != 'lib':
        await page.click('#homeTabs [data-tab=lib]')


async def open_catalog(page):
    await go_home(page)
    await page.click('#openCatalog')
    await page.wait_for_function("!!nx.list", timeout=8000)


LIB_TITLES = ['ABBA – Dancing Queen', 'Haddaway – What Is Love', 'Madonna – La Isla Bonita', 'Toto – Africa',
              'Darude – Sandstorm', 'Daft Punk – One More Time', 'Corona – The Rhythm of the Night',
              '2 Unlimited – No Limit', 'Eiffel 65 – Blue (Da Ba Dee)', 'Chopin – Nocturne Op. 9 No. 2 in E-flat major',
              'Für Elise full version', 'Satie – Gymnopédie No. 1']


COUNT_PX = """([r, g, b]) => {
  const cv = document.querySelector('#viewCv');
  const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data; let n = 0;
  for (let i = 0; i < d.length; i += 4)
    if (d[i + 3] > 200 && Math.abs(d[i] - r) < 12 && Math.abs(d[i + 1] - g) < 12 && Math.abs(d[i + 2] - b) < 12) n++;
  return n;
}"""
# paleta „Światło”: RIGHT / LEFT – prawa (koralowa) / lewa (niebieska) ręka, NOW_R – aktualny pasek prawej ręki w wodospadzie,
# MISS – pomyłka (różowo-czerwona)
RIGHT, LEFT, NOW_R, MISS = [255, 122, 69], [58, 160, 255], [255, 176, 112], [255, 46, 116]


async def tap_outside(page):
    """Stuknięcie obok menu „Opcje” (w tytuł utworu w nagłówku) – zamyka menu."""
    box = await page.locator('#songTitle').bounding_box()
    await page.mouse.click(box['x'] + 10, box['y'] + box['height'] / 2)


async def opt(page, selector):
    """Kliknięcie w menu „Opcje” (tryb, tempo, transpozycja, dźwięk, widok) – otwiera je, gdy jest zamknięte."""
    if await page.evaluate("document.querySelector('#opts').hidden"):
        await page.click('#optsBtn')
    await page.click(selector)


async def hands_tests(page, check):
    """Podział nut na ręce (kolory w wodospadzie): nazwy ścieżek, średnia wysokość, jedna ścieżka na obie ręce."""
    r = await page.evaluate("""() => {
      const run = (tracks, notes) => { const s = {tracks}, f = hands(s, notes); return notes.map(n => f(n)).join(''); };
      const gama = BUILTIN.find(b => b.title.startsWith('Gama')), list = gama.notes.map(n => ({m: n.note, track: n.track}));
      const f = hands(gama, list);
      return {
        gama: list.every(n => f(n) === (n.track === 1 ? 'L' : 'R')),
        twoUnnamed: run(['Track 1', 'Track 2'], [{m: 72, track: 0}, {m: 76, track: 0}, {m: 45, track: 1}, {m: 48, track: 1}]),
        bothHigh: run(['Melody', 'Chords'], [{m: 76, track: 0}, {m: 79, track: 0}, {m: 62, track: 1}, {m: 64, track: 1}]),
        onePiano: run(['Piano'], [{m: 48, track: 0}, {m: 52, track: 0}, {m: 72, track: 0}, {m: 76, track: 0}]),
        melody: run(['Lead'], [{m: 67, track: 0}, {m: 71, track: 0}, {m: 59, track: 0}, {m: 72, track: 0}, {m: 74, track: 0}, {m: 76, track: 0}, {m: 77, track: 0}]),
      }; }""")
    check(r['gama'], 'ręce: „Prawa ręka” / „Lewa ręka” z nazw ścieżek')
    check(r['twoUnnamed'] == 'RRLL', 'ręce: dwie ścieżki bez nazw – niższa to lewa ' + r['twoUnnamed'])
    check(r['bothHigh'] == 'RRLL', 'ręce: obie ścieżki wysoko – niższa (akordy) to lewa ' + r['bothHigh'])
    check(r['onePiano'] == 'LLRR', 'ręce: jedna ścieżka na obie ręce – podział na C4 ' + r['onePiano'])
    check(r['melody'] == 'RRRRRRR', 'ręce: sama melodia – cała prawą ręką ' + r['melody'])


def vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def sysex_midi(tail_secs=0, hang=False):
    """Format 0, 96 ticków na ćwierćnutę, 120 BPM (96 ticków = 0,5 s). SysEx na początku (reset GM i GS, jak w plikach z internetu)
    i w środku, 16 nut co 0,5 s od 0,12 s (23 ticki po pierwszym SysEx) → koniec po 8,12 s. tail_secs: jedna samotna nuta tyle sekund po końcu (śmieci na końcu pliku);
    hang: nuta bez Note Off, a koniec ścieżki 5 minut później."""
    gm = bytes([0xF0, 0x05, 0x7E, 0x7F, 0x09, 0x01, 0xF7])
    gs = bytes([0xF0, 0x0A, 0x41, 0x10, 0x42, 0x12, 0x40, 0x00, 0x7F, 0x00, 0x41, 0xF7])
    ev = bytes([0x00]) + gm + bytes([0x17]) + gs + bytes([0x00, 0xC0, 81])
    for i in range(16):
        n = 60 + i % 12
        if i == 8:
            ev += bytes([0x00]) + gs
        ev += bytes([0x00, 0x90, n, 90, 96, 0x80, n, 0])
    if hang:
        ev += bytes([0x00, 0x90, 50, 90])
    if tail_secs:
        ev += vlq(tail_secs * 192) + bytes([0x90, 70, 90, 48, 0x80, 70, 0])
    ev += vlq(300 * 192 if hang else 0) + bytes([0xFF, 0x2F, 0x00])
    return b'MThd' + struct.pack('>IHHH', 6, 0, 1, 96) + b'MTrk' + struct.pack('>I', len(ev)) + ev


async def parser_tests(page, check):
    """Czas utworu z pliku MIDI: SysEx nie rozjeżdża parsera (Pokaz trwał godzinę), śmieci na końcu pliku są odcięte."""
    r = await page.evaluate("""(files) => files.map(f => { const s = parseMidi(new Uint8Array(f).buffer, 't');
        const end = s.notes.reduce((m, n) => Math.max(m, n.end), 0), first = Math.min(...s.notes.map(n => n.start));
        return {n: s.notes.length, first: +first.toFixed(2), end: +end.toFixed(2), inst: s.inst[0]}; })""",
        [list(sysex_midi()), list(sysex_midi(tail_secs=600)), list(sysex_midi(tail_secs=20)), list(sysex_midi(hang=True))])
    plain, tail, near, hang = r
    check(plain['n'] == 16 and plain['first'] == 0.12 and 8 < plain['end'] <= 8.12, 'SysEx w pliku: 16 nut od 0,12 s do 8,1 s ' + str(plain))
    check(plain['inst'] == 81, 'SysEx w pliku: instrument dalej czytany (Lead 2) ' + str(plain['inst']))
    check(tail['n'] == 16 and tail['end'] <= 8.12, 'samotna nuta 10 minut po końcu odcięta ' + str(tail))
    check(near['n'] == 17 and near['end'] > 27, 'nuta 20 s po końcu zostaje (to może być prawdziwe zakończenie) ' + str(near))
    check(hang['n'] == 17 and hang['end'] <= 8.12 + 8.01, 'nuta bez Note Off nie brzmi 5 minut ' + str(hang))


async def options_menu_tests(page, check):
    """Odtwarzacz w nagłówku: na wierzchu Start/cofnij/dalej/od początku/suwak, reszta w panelu „Opcje” z prawej strony."""
    check(not await page.is_visible('#modeSeg') and not await page.is_visible('#speed') and not await page.is_visible('#viewSeg'),
          'tryb, tempo i widok schowane w menu „Opcje”')
    for sel in ('#playBtn', '#restartBtn', '#prevBtn', '#nextBtn', '#pos', '#optsBtn'):
        check(await page.is_visible(sel), 'na wierzchu: ' + sel)
    lay = await page.evaluate("""() => { const t = document.querySelector('#transport').getBoundingClientRect(),
        h = document.querySelector('header').getBoundingClientRect(), v = document.querySelector('#view').getBoundingClientRect();
        return {inHeader: t.top >= h.top && t.bottom <= h.bottom, free: t.bottom <= v.top}; }""")
    check(lay['inHeader'] and lay['free'], 'odtwarzacz w nagłówku, nie zasłania nut ' + str(lay))
    check(await page.get_attribute('#playBtn', 'aria-label') in ('Start', 'Pauza') and await page.query_selector('#playBtn svg'),
          'Start/Pauza: ikona i opis dla czytnika')
    await page.click('#optsBtn')
    await page.wait_for_timeout(300)  # panel wjeżdża z boku
    pop = await page.evaluate("""() => { const p = document.querySelector('#opts').getBoundingClientRect();
        return Math.abs(p.right - innerWidth) < 2 && p.top <= 0 && p.bottom >= innerHeight - 1 && p.width <= 450; }""")
    check(pop, 'panel „Opcje” wysuwa się z prawej strony, na całą wysokość')
    check(await page.is_visible('#modeSeg') and await page.is_visible('#speed') and await page.is_visible('#trUp')
          and await page.is_visible('#sound') and await page.is_visible('#viewSeg'), 'menu „Opcje” pokazuje wszystkie opcje')
    sum0 = await page.text_content('#optsSum')
    await page.click('#trUp')
    check('+1' in await page.text_content('#optsSum'), 'podsumowanie na przycisku pokazuje transpozycję (%s)' % await page.text_content('#optsSum'))
    await page.click('#trDown')
    check(await page.text_content('#optsSum') == sum0, 'transpozycja wraca do 0')
    await tap_outside(page)  # stuknięcie obok menu
    check(not await page.is_visible('#opts'), 'stuknięcie obok zamyka menu')
    await page.click('#optsBtn')
    await page.click('#closeOpts')
    check(not await page.is_visible('#opts') and not await page.is_visible('#optsDim'), 'przycisk „×” zamyka panel')


async def start_tests(page, check):
    """Ekran startowy: karuzela okładek, wybór ręki, „Posłuchaj” i „Graj”; na końcu przechodzi do zakładki „Biblioteka”."""
    check(await page.is_visible('#start') and not await page.is_visible('#home'), 'po otwarciu widać ekran startowy')
    r = await page.evaluate("""() => ({cards: document.querySelectorAll('.fcard').length, title: document.querySelector('#hero h2').textContent,
        painted: [...document.querySelectorAll('.fcard canvas')].every(c => c.width > 300)})""")
    check(r['cards'] == 5 and r['painted'] and r['title'] == 'Wlazł kotek na płotek', 'karuzela: 5 okładek, pierwszy utwór na środku ' + str(r))
    box = await page.locator('#flow').bounding_box()
    cx, cy = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    await page.mouse.move(cx, cy); await page.mouse.down(); await page.mouse.move(cx - 60, cy); await page.mouse.move(cx - 150, cy); await page.mouse.up()
    check(await page.text_content('#hero h2') == 'Panie Janie', 'przesunięcie palcem w lewo → następny utwór')
    await page.wait_for_timeout(600)
    await page.mouse.click(cx - box['height'] * 0.75, cy)
    check(await page.text_content('#hero h2') == 'Wlazł kotek na płotek', 'stuknięcie w okładkę obok przenosi ją na środek')
    seg = await page.eval_on_selector_all('#heroSeg button', 'e => e.map(b => b.textContent)')
    check(seg == ['Posłuchaj', 'Ćwicz'], 'sama melodia: bez wyboru ręki ' + str(seg))
    i = await page.evaluate("flow.items.findIndex(x => x.title.startsWith('Dla Elizy'))")
    await page.evaluate(f'flowTo({i})')
    seg = await page.eval_on_selector_all('#heroSeg button', 'e => e.map(b => b.textContent)')
    check(seg == ['Posłuchaj', 'Prawa ręka', 'Lewa ręka', 'Obie ręce'], 'dwie ręce: wybór na ekranie startowym ' + str(seg))
    await page.click('#heroSeg [data-v=L]')
    await page.click('#heroPlay')
    await page.wait_for_timeout(100)
    r = await page.evaluate("({t: song.title.slice(0, 9), hand: practiceHand(), mode: S.mode, playing, home: document.body.classList.contains('home')})")
    check(r == {'t': 'Dla Elizy', 'hand': 'L', 'mode': 'wait', 'playing': True, 'home': False}, '„Graj” otwiera utwór lewą ręką i startuje ' + str(r))
    await page.click('#topl [data-hand=both]')
    check(await page.evaluate("practiceHand()") == 'both', 'wybór ręki na ekranie grania')
    await page.click('#backBtn')
    check(await page.is_visible('#start') and 'Dla Elizy' in await page.text_content('#hero h2'), 'powrót na ekran startowy, ten sam utwór na środku')
    await page.click('#heroSeg [data-v=demo]')
    await page.click('#heroPlay')
    await page.wait_for_timeout(300)
    check(await page.evaluate("S.mode === 'demo' && playing && S.view === 'fall'"), '„Posłuchaj” od razu gra utwór w Pokazie')
    await page.click('#backBtn')
    check(await page.get_attribute('#heroSeg .on', 'data-v') == 'both', 'po Pokazie znowu domyślnie ćwiczenie')
    await page.click('#heroPlay')
    await page.wait_for_timeout(50)
    check(await page.evaluate("S.mode") == 'wait', 'po „Posłuchaj” wraca poprzedni tryb ćwiczenia')
    await page.click('#backBtn')
    await page.evaluate("S.last = null; saveS()")
    await page.click('#homeTabs [data-tab=lib]')
    check(await page.is_visible('#home') and not await page.is_visible('#start'), 'zakładka „Biblioteka”')


async def view3d_tests(page, check):
    """Wodospad 3D: nuta do zagrania stoi nad swoim klawiszem, przełącznik 3D/2D zapamiętany, iskry gasną."""
    await page.wait_for_timeout(300)
    n0 = (await page.evaluate('steps[stepIdx].notes'))[0]
    probe = f"""(() => {{ const g = kGeom.get({n0}), cv = document.querySelector('#viewCv'), c = cv.getContext('2d');
        const at = x => c.getImageData(Math.round(x * cv.width), cv.height - 14, 1, 1).data; const a = at(g.l + g.w * 0.25), b = at(g.l + g.w * 3.5);
        return {{on: a[0] + a[1] + a[2], off: b[0] + b[1] + b[2]}}; }})()"""
    r = await page.evaluate(probe)
    check(r['on'] > 550 and r['off'] < 350, '3D: jasna nuta stoi nad właściwym klawiszem ' + str(r))
    ov = await page.evaluate("document.querySelector('#view').getBoundingClientRect().top <= 1 && document.querySelector('#kbd').getBoundingClientRect().bottom <= innerHeight + 1")
    check(ov, '3D: scena sięga pod nagłówek, klawiatura mieści się na ekranie')
    await page.click('#topl [data-dim="2"]')
    check(await page.evaluate("!S.fall3d && !document.body.classList.contains('d3') && JSON.parse(localStorage.getItem('sk_settings')).fall3d === false"), 'przełącznik 2D (zapamiętany)')
    await page.click('#topl [data-dim="3"]')
    check(await page.evaluate("S.fall3d && document.body.classList.contains('d3')"), 'przełącznik z powrotem na 3D')
    await page.evaluate(f"spark({n0})")
    await page.wait_for_timeout(1800)
    check(await page.evaluate("sparks.length") == 0, '3D: iskry gasną same')


async def view_tests(page, check):
    """Widok nut nad klawiaturą: pięciolinia, wodospad, wyłączony. Oda do radości gra, krok 2, Cis4 wciśnięte jako pomyłka."""
    px = lambda col: page.evaluate(COUNT_PX, col)
    check(await page.evaluate("S.view === 'fall' && S.fall3d && document.body.classList.contains('d3')") and await page.is_visible('#viewCv'), 'domyślnie wodospad 3D')
    await view3d_tests(page, check)
    await opt(page, '#viewSeg [data-view=staff]')
    await tap_outside(page)
    check(await page.evaluate("document.querySelector('#viewCv').width > 0"), 'pięciolinia ma rozmiar')
    await page.wait_for_timeout(300)
    check(await px(RIGHT) > 30, 'pięciolinia: aktualna nuta w kolorze prawej ręki (pomarańczowa)')
    check(await px(MISS) > 30, 'pięciolinia: pomyłka (trzymany klawisz) różowo-czerwona')
    await page.evaluate('__in.fire([0x80,61,0])')
    await page.wait_for_timeout(100)
    check(await px(MISS) == 0, 'po puszczeniu klawisza nuta pomyłki znika')
    st = await page.evaluate('steps[stepIdx].notes')
    pos_before = await page.evaluate('vw.pos')
    for n in st:
        await page.evaluate(f'__in.fire([0x90,{n},90]); __in.fire([0x80,{n},0])')
    await page.wait_for_timeout(500)
    check(await page.evaluate('vw.pos') == pos_before + 1, 'po trafieniu pięciolinia przesuwa się o krok')

    await opt(page, '#viewSeg >> text=Wodospad')
    await page.click('#dimOpt [data-dim="2"]')
    await page.wait_for_timeout(200)
    check(await page.evaluate("JSON.parse(localStorage.getItem('sk_settings')).view") == 'fall', 'wybór widoku zapamiętany')
    check(await page.evaluate("document.querySelector('#view').className") == 'fall', 'wodospad włączony')
    check(await px(NOW_R) > 30, 'wodospad: nuta do zagrania przy klawiaturze (jaśniejsza, z poświatą)')
    check(await px(RIGHT) > 30 and await px(LEFT) == 0, 'wodospad: melodia (prawa ręka) pomarańczowa, bez lewej ręki')
    lay = await page.evaluate("""() => { const t = document.querySelector('#transport'), v = document.querySelector('#view').getBoundingClientRect(),
        k = document.querySelector('#kbd').getBoundingClientRect();
        return {inHeader: !!t.closest('header'), full: v.width >= innerWidth - 1,
                tall: v.height / (k.top - document.querySelector('header').getBoundingClientRect().bottom)}; }""")
    check(lay['inHeader'] and lay['full'] and lay['tall'] > 0.8,
          'wodospad: odtwarzacz w nagłówku, wodospad zajmuje prawie cały ekran ' + str(lay))
    check(await page.evaluate("document.querySelectorAll('#felt i').length") >= 1, 'filc świeci nad zapalonym klawiszem')
    n0 = (await page.evaluate('steps[stepIdx].notes'))[0]
    check(await page.evaluate(f"""(() => {{ const g = kGeom.get({n0}), cv = document.querySelector('#viewCv');
        const x = Math.round((g.l + g.w / 2) * cv.width), d = cv.getContext('2d').getImageData(x, cv.height - 12, 1, 1).data;
        return d[0] > 240 && d[1] > 150 && d[1] < 200 && d[2] < 140; }})()"""), 'wodospad: pasek stoi nad właściwym klawiszem')
    await page.evaluate('__in.fire([0x90,37,90])')
    await page.wait_for_timeout(50)
    check(await px(MISS) > 10, 'wodospad: pomyłka zaznaczona na dole toru')
    await page.evaluate('__in.fire([0x80,37,0])')

    await opt(page, '#viewSeg >> text=Bez nut')
    check(not await page.is_visible('#view') and not await page.evaluate("document.body.classList.contains('withView')"), 'bez nut: widok schowany')

    # tryb „W tempie”: pięciolinia przesuwa się płynnie z czasem
    await opt(page, '#viewSeg >> text=Nuty')
    await opt(page, '#modeSeg >> text=W tempie')
    await page.click('#playBtn')
    await page.wait_for_timeout(900)
    p = await page.evaluate('vw.pos')
    check(0 < p < 3 and p != int(p), 'w tempie pięciolinia przesuwa się płynnie (pozycja %.2f)' % p)
    await page.click('#playBtn')
    await opt(page, '#modeSeg >> text=Czekaj na mnie')
    await page.click('#playBtn')


async def look_tests(page, check):
    """Wygląd z makiet D1–D5 (otwarta „Gama C-dur (obie ręce)”, właśnie zagrana bez pomyłek): gwiazdki i rekord, seria trafień,
    „Bez nut” jako duże karty, efekty świetlne, klawiatura dopasowana do utworu, okładki i serduszka w bibliotece."""
    r = await page.evaluate("""() => ({stars: document.querySelectorAll('#resStars .ico.on').length, best: S.best[song.id],
        title: document.querySelector('#resTitle').textContent, next: document.querySelector('#nextSongBtn').textContent,
        tiles: document.querySelectorAll('#resText > div').length})""")
    check(r['stars'] == 3 and r['best'] and r['best']['stars'] == 3 and r['best']['pct'] == 100 and r['title'] == 'Brawo!' and r['tiles'] == 3,
          'wynik: 3 gwiazdki za 100%, zapisany najlepszy wynik ' + str(r))
    check(r['next'].startswith('Dalej: '), 'wynik: przycisk „Dalej: następny utwór” (%s)' % r['next'])
    sc = await page.evaluate("(() => { good = 8; bad = 2; tHit.clear(); return scoreOf(); })()")
    check(sc['pct'] == 80 and sc['stars'] == 1, 'gwiazdki: 80% → 1 gwiazdka ' + str(sc))
    check(not await page.evaluate("saveBest({stars: 1, pct: 80, streak: 3})") and await page.evaluate("S.best[song.id].stars") == 3,
          'słabszy wynik nie nadpisuje rekordu')
    await page.evaluate("resetScore()")

    # seria trafień i celność w rogu
    await page.click('#playBtn')
    check(await page.is_visible('#hud') and await page.text_content('#hudStreak') == '0', 'licznik serii widoczny podczas grania')
    st = await page.evaluate('steps[stepIdx].notes')
    for n in st:
        await page.evaluate(f'__in.fire([0x90,{n},90]); __in.fire([0x80,{n},0])')
    check(await page.text_content('#hudStreak') == str(len(st)) and await page.text_content('#hudPct') == '100%', 'trafienia zwiększają serię')
    await page.evaluate('__in.fire([0x90,61,90]); __in.fire([0x80,61,0])')
    check(await page.text_content('#hudStreak') == '0' and await page.evaluate('bestStreak') == len(st), 'pomyłka zeruje serię, najlepsza zostaje')

    # „Bez nut”: duże karty dla każdej ręki i kolejka
    await opt(page, '#viewSeg [data-view=off]')
    await tap_outside(page)
    cards = await page.eval_on_selector_all('#nowNotes .ncard', 'els => els.map(e => [e.className, e.querySelector("b").textContent])')
    exp = await page.evaluate("(() => { const st = steps[stepIdx]; return ['L', 'R'].filter(h => st.notes.some(m => st.hands[m] === h)).length; })()")
    check(len(cards) == exp and len(cards) >= 1 and all(c[1] for c in cards), 'bez nut: karta z nutą dla każdej ręki ' + str(cards))
    check(await page.eval_on_selector_all('#nextNotes i', 'e => e.length') >= 1 and await page.is_visible('#nowNotes'), 'bez nut: kolejka następnych nut')
    await opt(page, '#viewSeg [data-view=fall]')
    await tap_outside(page)
    check(await page.is_visible('#legend') and 'Lewa ręka' in await page.text_content('#legend'), 'wodospad: legenda kolorów rąk')
    n0 = (await page.evaluate('steps[stepIdx].notes'))[0]
    await page.evaluate(f'__in.fire([0x90,{n0},90]); __in.fire([0x80,{n0},0])')
    check(await page.evaluate('sparks.length') >= 1, 'wodospad: iskry po trafieniu')

    # efekty świetlne: wyłączenie chowa licznik i poświatę
    await opt(page, '#fx')
    r = await page.evaluate("({fx: S.fx, body: document.body.classList.contains('fx'), hud: document.querySelector('#hud').hidden})")
    check(r == {'fx': False, 'body': False, 'hud': True}, 'efekty wyłączone: bez licznika i poświaty ' + str(r))
    await page.click('#fx')
    check(await page.evaluate('S.fx') and await page.evaluate("document.body.classList.contains('fx')"), 'efekty znowu włączone')

    # klawiatura dopasowana do utworu
    full = await page.evaluate('keyEls.size')
    await page.click('#kbdFit')
    r = await page.evaluate("({n: keyEls.size, lo: kRange && kRange.lo, hi: kRange && kRange.hi, lit: [...lit].every(m => keyEls.has(m)), step: stepIdx})")
    check(r['n'] < full and r['lo'] <= 48 and r['hi'] >= 72 and r['lit'], 'klawiatura dopasowana: mniej klawiszy, wszystkie nuty utworu widać ' + str(r))
    check('Klawiatura:' in await page.text_content('#legend'), 'wodospad: zakres dopasowanej klawiatury w legendzie')
    await page.click('#kbdFit')
    check(await page.evaluate('keyEls.size') == full and await page.evaluate('kRange') is None, 'cała klawiatura po wyłączeniu')
    await tap_outside(page)
    await opt(page, '#viewSeg [data-view=staff]')
    await tap_outside(page)
    if await page.evaluate('playing'):
        await page.click('#playBtn')

    # biblioteka: kolorowa okładka, gwiazdki za wynik, „Nowy”, filtr ulubionych
    await go_home(page)
    r = await page.evaluate("""() => { const c = [...document.querySelectorAll('#lib .song')].find(e => e.textContent.includes('Gama C-dur'));
        return {stars: c.querySelectorAll('.sstars .ico.on').length, cov: c.style.getPropertyValue('--cov').includes('gradient'),
                nowy: document.querySelectorAll('#lib .song .snew').length}; }""")
    check(r['stars'] == 3 and r['cov'] and r['nowy'] >= 4, 'biblioteka: okładka w kolorze utworu, gwiazdki za wynik, „Nowy” przy nieukończonych ' + str(r))
    await page.click('#libFavBtn')
    r = await page.evaluate("({n: document.querySelectorAll('#lib .song').length, fav: Object.keys(S.fav).length, txt: document.querySelector('#lib').textContent.slice(0, 120)})")
    check(r['n'] == r['fav'] and (r['fav'] or 'ulubionych' in r['txt']), 'filtr „Ulubione”: tylko ulubione ' + str(r))
    await page.click('#libFavBtn')
    check(not await page.evaluate('S.libFav') and await page.eval_on_selector_all('#lib .song', 'e => e.length') >= 6, 'filtr „Ulubione” wyłączony')
    await page.click('#lib .song:has-text("Gama C-dur (obie ręce)")')


async def loop_tests(page, check):
    """„Zapętl utwór” w trybie „Czekaj na mnie” (otwarta „Gama C-dur (obie ręce)”): po ostatnim kroku – bez okna wyniku,
    dymek z celnością rundy i po chwili znowu pierwszy krok; wyłączenie pętli wraca do okna wyniku."""
    await page.click('#optsBtn')
    check(await page.is_visible('#loopOpt') and not await page.is_checked('#loop'), 'pętla: przełącznik w menu Opcje, domyślnie wyłączony')
    await page.click('#loop')
    check(await page.evaluate('S.loop') and 'W pętli' in await page.text_content('#optsSum'), 'pętla: włączona, na przycisku „W pętli”')
    await tap_outside(page)

    async def play_all():
        for _ in range(40):
            st = await page.evaluate('steps[stepIdx] ? steps[stepIdx].notes : null')
            if not st:
                break
            for n in st:
                await page.evaluate(f'__in.fire([0x90,{n},90])')

    await page.click('#playBtn')
    await play_all()
    await page.wait_for_timeout(100)
    check(not await page.evaluate("document.querySelector('#result').classList.contains('open')") and await page.evaluate('playing'),
          'pętla: po ostatnim kroku nie ma okna wyniku, granie trwa')
    check('Runda 1' in await page.text_content('#toast'), 'pętla: dymek z wynikiem rundy (%s)' % await page.text_content('#toast'))
    await page.wait_for_timeout(1700)
    r = await page.evaluate("({step: stepIdx, playing, lit: [...lit].sort(), first: [...steps[0].notes].sort(), round, good, bad})")
    check(r['step'] == 0 and r['playing'] and r['lit'] == r['first'] and r['round'] == 2 and r['good'] == 0 and r['bad'] == 0,
          'pętla: wraca na początek, świeci pierwszy krok, liczniki od nowa ' + str(r))
    await page.evaluate(f"__in.fire([0x90,{r['first'][0]},90])")
    check(await page.evaluate('hit.size') >= 1 or await page.evaluate('stepIdx') == 1, 'pętla: w drugiej rundzie trafienia się liczą')

    # pauza w przerwie przed powrotem nie wznawia sama
    await play_all()
    await page.click('#playBtn')
    await page.wait_for_timeout(1700)
    check(not await page.evaluate('playing'), 'pętla: pauza w przerwie zatrzymuje granie')

    # wyłączona pętla → jak dawniej okno wyniku
    await opt(page, '#loop')
    await tap_outside(page)
    check(not await page.evaluate('S.loop') and 'W pętli' not in await page.text_content('#optsSum'), 'pętla: wyłączona')
    await page.click('#playBtn')
    await play_all()
    await page.wait_for_timeout(100)
    check(await page.evaluate("document.querySelector('#result').classList.contains('open')"), 'bez pętli: po końcu okno wyniku')
    await page.click('#closeRes')
    await opt(page, '#modeSeg [data-mode=tempo]')
    check(await page.is_hidden('#loopOpt'), 'pętla: przełącznika nie ma w trybie „W tempie”')
    await page.click('#modeSeg [data-mode=wait]')
    await tap_outside(page)


async def accomp_tests(page, check):
    """Gra jedną ręką z akompaniamentem (otwarta „Gama C-dur (obie ręce)”): wybór ręki w menu Opcje, druga ręka gra keyboard
    (ciszej, w „Czekaj” do następnego kroku), światła i trafienia tylko dla ćwiczonej ręki, echo z keyboardu pomijane,
    zapamiętanie ręki dla utworu, Pokaz gra obie ręce."""
    view0 = await page.evaluate('S.view')
    await page.click('#optsBtn')
    check(await page.is_visible('#handOpt') and await page.is_hidden('#accOpt')
          and await page.text_content('#handSeg button.on') == 'Obie ręce', 'ręce: wybór widać przy utworze na dwie ręce (domyślnie obie)')
    await page.click('#handSeg >> text=Prawa')
    r = await page.evaluate("""() => ({ns: ns.length, mine: ns.every(n => n.m >= 60 && n.h === 'R'), acc: acc.length,
        accL: acc.every(n => n.h === 'L'), steps: steps.length, saved: S.songHand[song.id]})""")
    check(r == {'ns': 15, 'mine': True, 'acc': 15, 'accL': True, 'steps': 15, 'saved': 'R'},
          'prawa ręka: ćwiczę prawą, lewa idzie do akompaniamentu ' + str(r))
    check(await page.is_visible('#accOpt') and 'lewą rękę zagra keyboard' in await page.text_content('#accWhy'),
          'akompaniament: opis „lewą rękę zagra keyboard” ' + await page.text_content('#accWhy'))
    check('Prawa ręka' in await page.text_content('#optsSum'), 'na przycisku Opcje „Prawa ręka”')
    await tap_outside(page)

    # „Czekaj na mnie”: świeci tylko prawa ręka; po zagraniu kroku lewa ręka gra do następnego kroku i czeka
    await page.evaluate('__sent.length = 0')
    await page.click('#playBtn')
    await page.wait_for_timeout(100)
    check(await page.evaluate('[...lit]') == [60] and [0xA2, 48 - 21, 1] not in await page.evaluate('__sent'),
          'czekaj: świeci tylko prawa ręka (C4), lewa nie')
    bad0 = await page.evaluate('bad')
    await page.evaluate('__sent.length = 0; __in.fire([0x90,60,90]); __in.fire([0x90,48,90]); __in.fire([0x80,60,0])')
    sent = await page.evaluate('__sent')
    check([0x90, 48, 54] in sent, 'czekaj: po zagraniu C4 keyboard gra lewą rękę (C3) ciszej (siła 54)')
    check(await page.evaluate('bad') == bad0 and await page.evaluate('stepIdx') == 1,
          'echo: nuta odesłana przez keyboard nie liczy się jako pomyłka')
    check(await page.evaluate("document.querySelector('.key[data-n=\"48\"]').classList.contains('acc')"),
          'czekaj: klawisz akompaniamentu na ekranie wciśnięty')
    await page.wait_for_timeout(1000)
    sent = await page.evaluate('__sent')
    check([0x80, 48, 0] in sent and not any(m[0] == 0x90 and m[1] == 50 for m in sent),
          'czekaj: akompaniament puszcza C3 i czeka na mój następny krok (D3 jeszcze nie gra)')
    await page.evaluate('__sent.length = 0; __in.fire([0x90,62,90]); __in.fire([0x80,62,0])')
    check(any(m[:2] == [0x90, 50] for m in await page.evaluate('__sent')), 'czekaj: po D4 gra D3')
    await page.click('#playBtn')
    check(await page.evaluate('accVis.size') == 0, 'pauza wycisza akompaniament')

    # „W tempie”: lewa ręka gra na zegarze, światła tylko prawej
    await opt(page, '#modeSeg >> text=W tempie')
    await tap_outside(page)
    await page.evaluate('__sent.length = 0')
    await page.click('#playBtn')
    await page.wait_for_timeout(900)
    sent = await page.evaluate('__sent')
    ons = [m[1] for m in sent if m[0] == 0x90]
    check(48 in ons and 50 in ons and all(n < 60 for n in ons), 'w tempie: keyboard gra lewą rękę na zegarze ' + str(ons))
    check(not any(m[0] == 0xA2 and m[2] > 0 and m[1] + 21 < 60 for m in sent), 'w tempie: diody tylko prawej ręki')
    await page.click('#playBtn')
    # bez keyboardu w Pokazie (albo z dźwiękiem z iPada) akompaniament gra iPad
    r = await page.evaluate("""() => { const calls = [], t0 = window.tone; S.sound = true; window.tone = (...a) => calls.push(a);
        __sent.length = 0; accNote(acc[0]); window.tone = t0; S.sound = false; accVis.clear();
        return {ipad: calls.length, kbd: __sent.filter(m => m[0] === 0x90).length}; }""")
    check(r == {'ipad': 1, 'kbd': 0}, 'z dźwiękiem z iPada akompaniament gra iPad ' + str(r))

    # wyłączenie akompaniamentu
    await opt(page, '#accomp')
    check(await page.evaluate('acc.length') == 0 and not await page.evaluate('S.accomp')
          and 'wyłączone' in await page.text_content('#accWhy'), 'akompaniament można wyłączyć')
    await page.click('#accomp')
    check(await page.evaluate('acc.length') == 15, 'i włączyć z powrotem')

    # Pokaz gra obie ręce, bez wyboru ręki
    await page.click('#modeSeg >> text=Pokaz')
    check(await page.is_hidden('#handOpt') and await page.is_hidden('#accOpt') and await page.evaluate('ns.length') == 30
          and await page.evaluate('acc.length') == 0, 'pokaz: obie ręce, bez akompaniamentu i wyboru ręki')
    await page.click('#modeSeg >> text=Czekaj na mnie')
    await page.click('#viewSeg >> text=' + {'off': 'Bez nut', 'staff': 'Nuty', 'fall': 'Wodospad'}[view0])
    await tap_outside(page)

    # wybór ręki zapamiętany dla utworu
    await page.click('#backBtn')
    await page.click('#lib >> text=Gama C-dur (obie ręce)')
    check(await page.evaluate('practiceHand()') == 'R' and await page.evaluate('ns.length') == 15, 'ręka zapamiętana dla utworu')
    await opt(page, '#handSeg >> text=Obie')
    check(await page.evaluate('ns.length') == 30 and await page.evaluate('acc.length') == 0 and 'Gama' not in str(await page.evaluate('S.songHand')),
          'obie ręce: wszystko moje, bez akompaniamentu')
    await tap_outside(page)


async def demo_tests(page, check):
    """Tryb „Pokaz”: aplikacja sama gra utwór na keyboardzie (Note On / Note Off), klawisze na ekranie się wciskają,
    nuty spływają w wodospadzie, trafień nie liczymy; pauza wycisza keyboard."""
    view0 = await page.evaluate('S.view')
    await opt(page, '#modeSeg >> text=Pokaz')
    check(await page.evaluate("S.mode") == 'demo' and await page.evaluate("S.view") == 'fall', 'pokaz: włącza się wodospad')
    check('Pokaz' in await page.text_content('#optsSum') and await page.text_content('#stats') == '', 'pokaz: opis na przycisku, bez statystyk')
    await tap_outside(page)
    await page.evaluate('__sent.length = 0')
    await page.click('#playBtn')
    await page.wait_for_timeout(700)
    sent = await page.evaluate('__sent')
    pc = [i for i, m in enumerate(sent) if m == [0xC0, 0]]
    ons = [m for m in sent if m[0] == 0x90]
    check(pc and [0xB0, 0, 16] in sent[:pc[0]] and pc[0] < sent.index(ons[0]) if ons else False,
          'pokaz: przed nutami przełącza keyboard na fortepian (Bank Select 16 + Program Change C0 00)')
    first = await page.evaluate('ns[0].m')
    check(len(ons) >= 2 and ons[0][1] == first and ons[0][2] > 0, 'pokaz: wysyła nuty do keyboardu (Note On %s)' % ons[:3])
    check(any(m[0] == 0x80 for m in sent), 'pokaz: puszcza nuty (Note Off)')
    check(any(m[0] == 0xA2 and m[2] > 0 for m in sent), 'pokaz: diody na keyboardzie świecą')
    press = await page.evaluate("[...document.querySelectorAll('.key.press')].map(e => +e.dataset.n)")
    sounding = await page.evaluate('[...demoOn.keys()]')
    check(len(press) >= 1 and set(press) <= set(sounding) | set(await page.evaluate('[...lit]')), 'pokaz: grane klawisze na ekranie wciśnięte ' + str(press))
    check(await page.evaluate("getComputedStyle(document.querySelector('.key.press')).transform") != 'none', 'pokaz: wciśnięty klawisz jest niżej')
    check(await page.evaluate(COUNT_PX, NOW_R) > 30, 'pokaz: aktualna nuta świeci w wodospadzie')
    good0 = await page.evaluate('good + bad')
    await page.evaluate('__in.fire([0x90,61,90]); __in.fire([0x80,61,0])')
    check(await page.evaluate('good + bad') == good0, 'pokaz: klawisze z keyboardu nie liczą się jako pomyłki')
    await page.evaluate('__sent.length = 0')
    await page.click('#playBtn')  # pauza
    sent = await page.evaluate('__sent')
    check(await page.evaluate('demoOn.size') == 0 and [0xB0, 123, 0] in sent and not await page.query_selector('.key.press'),
          'pokaz: pauza wycisza keyboard (Note Off + All Notes Off)')
    # bez keyboardu gra iPad
    r = await page.evaluate("""() => { const o = out, calls = []; const t0 = window.tone; out = null; window.tone = (...a) => calls.push(a);
        demoNote(ns[0]); window.tone = t0; out = o; return {sent: demoOn.size}; }""")
    check(r['sent'] == 0, 'pokaz: bez keyboardu nic nie wysyła')
    # brzmienie Pokazu: brzmienie utworu, „nie zmieniaj” (brzmienie z keyboardu), Pokaz na iPadzie (keyboard tylko świeci)
    r = await page.evaluate("""() => { const res = {}; const run = (k, d, v) => { S.kbdMode = k; S.demoOut = d;
          if (v) S.songVoice[song.id] = v; else delete S.songVoice[song.id];
          __sent.length = 0; kbdVoice(true); demoNote(ns[0]);
          const x = {pc: __sent.filter(m => m[0] === 0xC0).map(m => m[1]), on: __sent.filter(m => m[0] === 0x90).length}; demoSilence(); return x; };
        res.ep = run('song', 'kbd', 'epiano'); res.kbd = run('kbd', 'kbd'); res.ipad = run('song', 'ipad');
        S.kbdMode = 'song'; S.demoOut = 'kbd'; delete S.songVoice[song.id]; return res; }""")
    check(r['ep'] == {'pc': [4], 'on': 1}, 'pokaz: gra brzmieniem utworu (pianino elektryczne → C0 04) ' + str(r['ep']))
    check(r['kbd'] == {'pc': [], 'on': 1}, 'pokaz: „nie zmieniaj” nie zmienia programu keyboardu ' + str(r['kbd']))
    check(r['ipad'] == {'pc': [], 'on': 0}, 'pokaz na iPadzie nie wysyła nut ani programu do keyboardu ' + str(r['ipad']))
    await opt(page, '#modeSeg >> text=Czekaj na mnie')
    await opt(page, '#viewSeg >> text=' + {'off': 'Bez nut', 'staff': 'Nuty', 'fall': 'Wodospad'}[view0])
    await tap_outside(page)
    await page.click('#playBtn')


async def voice_tests(page, check):
    """Brzmienie dobrane do utworu: propozycja aplikacji, zmiana dla utworu w menu Opcje, Program Change dla keyboardu,
    synteza na iPadzie."""
    # propozycje dla różnych utworów
    sug = await page.evaluate("""() => { const v = s => suggestVoice(s).v, B = t => BUILTIN.find(b => b.title.startsWith(t));
        const fake = (title, src) => ({title, src, notes: [], tracks: [], inst: []});
        return {kotek: v(B('Wlazł kotek')), oda: v(B('Oda do radości')), gama: v(B('Gama')),
          darude: v(fake('Darude – Sandstorm', 'lakh:x')), bach: v(fake('Bach – Invention 1', 'commons:1')),
          toccata: v(fake('Bach – Toccata and Fugue in D minor', 'bitmidi:1')), jingle: v(fake('Jingle Bells', 'bitmidi:2')),
          bb2017: v(fake('Ed Sheeran – Shape of You', 'billboard:2017/1/2017_01_full.mid')),
          bb1972: v(fake('Roberta Flack – The First Time', 'billboard:1972/1/1972_01_full.mid')),
          bb1958: v(fake('Domenico Modugno – Volare', 'billboard:1958/1/1958_01_full.mid')),
          chopin: v(fake('Chopin – Nocturne Op. 9 No. 2', 'lakh:x'))}; }""")
    want = {'kotek': 'box', 'oda': 'piano', 'gama': 'piano', 'darude': 'synth', 'bach': 'harpsi', 'toccata': 'organ', 'jingle': 'box',
            'bb2017': 'pop', 'bb1972': 'epiano', 'bb1958': 'piano', 'chopin': 'piano'}
    check(sug == want, 'propozycje brzmienia z tytułu, wykonawcy i roku przeboju ' + str({k: v for k, v in sug.items() if want[k] != v}))
    r = await page.evaluate("""([d, b, p]) => { const P = (x, t) => parseMidi(new Uint8Array(x).buffer, t);
        const dance = P(d, 'Nieznany 1'), band = P(b, 'Nieznany 2'), pop = P(p, 'Nieznany 3');
        return {dance: suggestVoice(dance), band: suggestVoice(band).v, pop: suggestVoice(pop).v, drums: dance.drums, bpm: dance.bpm}; }""",
        [list(DANCE_MIDI), list(BAND_MIDI), list(POP_MIDI)])
    check(r['drums'] == 60 and r['bpm'] == 130, 'parser liczy perkusję i tempo (%s, %s BPM)' % (r['drums'], r['bpm']))
    check(r['dance']['v'] == 'synth' and 'perkusja' in r['dance']['why'], 'techno z pliku (syntezator + perkusja, 130 BPM) → syntezator dance ' + str(r['dance']))
    check(r['band'] == 'epiano' and r['pop'] == 'pop', 'zespół → pianino elektryczne, wolna piosenka z syntezatorami → syntezator pop ' + str(r))

    # utwór z syntezatorem: przy otwarciu keyboard przełącza się na „Lead 1 (square)” (C0 50)
    await page.wait_for_timeout(600)  # dokończ wcześniejsze komendy brzmienia
    await page.evaluate('__sent.length = 0; kbdHello = false')  # jak po nowym połączeniu
    await add_song(page, POP_MIDI, 'Piosenka z syntezatorem')
    await page.wait_for_function("song && song.title === 'Piosenka z syntezatorem'")
    sent = await page.evaluate('__sent')
    check([0xC0, 80] in sent and [0xB0, 0, 0] in sent, 'otwarcie utworu przełącza keyboard na jego brzmienie (C0 50)')
    # brzmienie klawiszy: SysEx keyboardu (start sesji raz, włącz warstwę, ustaw brzmienie, zapytaj o ustawienia)
    await page.wait_for_timeout(600)
    sent = await page.evaluate('__sent')
    SX = lambda *b: [0xF0, 0x00, 0x20, 0x2B, 0x69, *b, 0xF7]
    want = [SX(0x00, 0x00, 0x55), SX(0x06, 0x00, 0x00, 0x01), SX(0x06, 0x01, 0x00, 0, 0, 80), SX(0x1D, 0x01)]
    idx = [sent.index(w) if w in sent else -1 for w in want]
    check(all(i >= 0 for i in idx) and idx == sorted(idx), 'brzmienie klawiszy: SysEx start sesji → warstwa → brzmienie 0/0/80 → pytanie ' + str(idx))
    await page.evaluate('__sent.length = 0; kbdProgram(19, "test")')
    await page.wait_for_timeout(400)
    sent = await page.evaluate('__sent')
    check(SX(0x00, 0x00, 0x55) not in sent and SX(0x06, 0x01, 0x00, 0, 0, 19) in sent, 'brzmienie klawiszy: start sesji tylko raz na połączenie')
    # odpowiedź keyboardu 5D 01: warstwy, głośności, warstwa 0: LSB, MSB, program
    await page.evaluate('__in.fire(' + str(SX(0x5D, 0x01, 1, 0, 0, 100, 100, 100, 0, 0, 19, 0, 0, 0, 0, 0, 0, 54, *([0] * 10))) + ')')
    await page.evaluate('__in.fire(' + str(SX(0x5D, 0x01, 1, 0, 0, 100, 100, 100, 0, 16, 0, 0, 0, 0, 0, 0, 0, 54, *([0] * 10))) + ')')
    logs = await page.evaluate("LOG.join('\\n')")
    check('zgodne z wybranym' in logs and 'INNE niż wysłane 0/0/19' in logs, 'dziennik: czy keyboard przyjął brzmienie')
    check(await page.evaluate("D.kbdTone") == 'bank 16/0, program 0', 'odpowiedź keyboardu odczytana (%s)' % await page.evaluate("D.kbdTone"))
    await page.evaluate('kbdVoice(true)')
    await page.wait_for_timeout(400)
    check('Syntezator pop' in await page.text_content('#optsSum'), 'na przycisku Opcje nazwa brzmienia (%s)' % await page.text_content('#optsSum'))
    await page.click('#optsBtn')
    ui = await page.evaluate("""() => ({n: document.querySelectorAll('#voiceSeg button').length,
        on: [...document.querySelectorAll('#voiceSeg button.on')].map(b => b.dataset.voice),
        star: [...document.querySelectorAll('#voiceSeg button')].filter(b => b.querySelector('.star')).map(b => b.dataset.voice),
        why: document.querySelector('#voiceWhy').textContent})""")
    check(ui['n'] == 7 and ui['on'] == ['pop'] and ui['star'] == ['pop'] and 'syntezatory' in ui['why'],
          'menu Opcje: 7 brzmień, wybrana i z gwiazdką propozycja ' + str(ui))
    # zmiana brzmienia dla utworu
    await page.evaluate('__sent.length = 0')
    await page.click('#voiceSeg button[data-voice="organ"]')
    await page.wait_for_timeout(200)
    sent = await page.evaluate('__sent')
    sv = await page.evaluate("JSON.parse(localStorage.getItem('sk_settings')).songVoice[song.id]")
    check(sv == 'organ' and await page.evaluate("voiceOf(song)") == 'organ', 'wybór brzmienia zapamiętany dla utworu (%s)' % sv)
    check([0xC0, 19] in sent and any(m[0] == 0x90 for m in sent), 'zmiana brzmienia: keyboard przełączony (C0 13) i zagrana próbka')
    ui = await page.evaluate("""() => ({on: [...document.querySelectorAll('#voiceSeg button.on')].map(b => b.dataset.voice),
        why: document.querySelector('#voiceWhy').textContent})""")
    check(ui['on'] == ['organ'] and 'Wybrane przez Ciebie' in ui['why'], 'menu pokazuje wybór ręczny ' + str(ui))
    # synteza na iPadzie: organy to kilka oscylatorów, nie próbki fortepianu
    made = await page.evaluate("""() => { ensureAudio(); let osc = 0, buf = 0; const o = actx.createOscillator, b = actx.createBufferSource;
        actx.createOscillator = function () { osc++; return o.call(this); }; actx.createBufferSource = function () { buf++; return b.call(this); };
        tone(60, 0.3); const res = {osc, buf}; VOICE_IDS.filter(v => v !== 'piano').forEach(v => tone(62, 0.3, 0, 0.2, null, v));
        res.all = osc; actx.createOscillator = o; actx.createBufferSource = b; return res; }""")
    check(made['osc'] == 5 and made['buf'] == 0 and made['all'] > 15, 'iPad gra organy syntezą (oscylatory: %s, próbki: %s)' % (made['osc'], made['buf']))
    # gwiazdka wraca do propozycji
    await page.click('#voiceSeg button[data-voice="pop"]')
    check(await page.evaluate("!S.songVoice[song.id] && voiceOf(song) === 'pop'"), 'stuknięcie w propozycję wraca do automatu')
    # „Zawsze fortepian” w Ustawieniach
    await page.evaluate("S.voice = 'piano'; renderVoices()")
    check(await page.evaluate("voiceOf(song)") == 'piano' and not await page.query_selector('#voiceSeg .star'), 'zawsze fortepian: bez propozycji')
    await page.evaluate("S.voice = 'auto'; renderVoices()")
    # „nie zmieniaj brzmienia keyboardu”
    r = await page.evaluate("""() => { S.kbdMode = 'kbd'; __sent.length = 0; kbdVoice(true); const n = __sent.filter(m => m[0] === 0xC0).length;
        S.kbdMode = 'song'; return n; }""")
    check(r == 0, '„nie zmieniaj” – brak Program Change')
    await tap_outside(page)
    # powrót do biblioteki – keyboard wraca do fortepianu
    await page.evaluate('__sent.length = 0')
    await go_home(page)
    check([0xC0, 0] in await page.evaluate('__sent'), 'po powrocie do biblioteki keyboard wraca do fortepianu (C0 00)')
    # usunięcie utworu czyści jego wybór
    await page.evaluate("""() => { const u = userSongs[userSongs.length - 1]; S.songVoice[u.id] = 'box'; removeUserSong(u); }""")
    check(await page.evaluate("Object.keys(S.songVoice).length") == 0, 'usunięcie utworu czyści jego brzmienie')


async def library_tests(page, check):
    """Biblioteka (osobny ekran): karty, najnowsze na górze, wbudowane na końcu, Edytuj/Usuń, szukanie, filtr poziomu, katalog."""
    for k, t in enumerate(LIB_TITLES):
        src = ('lakh:x/%d' % k) if k < 9 else ('bitmidi:%d' % k) if k < 11 else None
        await add_song(page, TINY_MIDI, t, src, select=False)
    await page.evaluate("userSongs.forEach((u, i) => u.lvl = u.ml = [1, 2, 3][i % 3]); saveUser(); renderLib()")
    await go_home(page)
    rows = await page.eval_on_selector_all('#lib .song.user', 'els => els.map(e => e.querySelector(".tt").textContent)')
    check(len(rows) == 12 and rows[0] == 'Satie – Gymnopédie No. 1',
          'Twoje utwory: wszystkie, najnowsze na górze ' + str(rows[:2]))
    order = await page.eval_on_selector_all('#lib .song', 'els => els.map(e => e.classList.contains("builtin"))')
    check(order == [False] * 12 + [True] * 6, 'wbudowane na końcu listy')
    box = await page.evaluate("""() => { const sc = document.querySelector('#home').getBoundingClientRect();
        const r = [...document.querySelectorAll('#lib .song')].filter(e => { const b = e.getBoundingClientRect(); return b.top >= sc.top && b.bottom <= sc.bottom; });
        return {h: sc.height, visible: r.length}; }""")
    check(box['visible'] >= 8, 'w poziomie (1180×820) widać co najmniej 8 kart ' + str(box))
    abba = await page.evaluate("""() => { const r = [...document.querySelectorAll('#lib .song')].find(e => e.querySelector('.tt').textContent === 'Dancing Queen');
        return r ? r.querySelector('.art').textContent + '|' + r.querySelector('.sub').textContent : null; }""")
    check(abba is not None and abba.startswith('ABBA|') and 'Lakh' in abba and 'Łatwe' in abba, 'Lakh: wykonawca nad tytułem, poziom i źródło ' + str(abba))
    check(await page.evaluate("document.querySelectorAll('#lib .song .bars i.on').length") > 12, 'poziom pokazany kreskami')
    own = await page.evaluate("document.querySelector('#lib .song .sub').textContent")
    check('własny plik' in own, 'plik bez źródła opisany jako „własny plik” ' + own)
    check(await page.eval_on_selector_all('#lib .del', 'e => e.length') == 0, 'bez „Edytuj” nie ma przycisków usuwania')
    check(await page.evaluate("userSongs.every(u => Array.isArray(u.roll))"), 'pobrane utwory mają zapisaną miniaturę melodii')

    # wyszukiwanie (od razu, także we wbudowanych) i filtr poziomu
    await page.fill('#libQ', 'abba')
    check(await page.eval_on_selector_all('#lib .song', 'e => e.length') == 1, 'szukanie „abba” zostawia 1 utwór')
    await page.fill('#libQ', 'gymnopedie')
    check(await page.eval_on_selector_all('#lib .song', 'e => e.length') == 1, 'szukanie bez polskich/obcych znaków')
    await page.fill('#libQ', 'kotek')
    check(await page.eval_on_selector_all('#lib .song.builtin', 'e => e.length') == 1, 'szukanie obejmuje wbudowane')
    await page.fill('#libQ', 'xyzxyz')
    check('Żaden utwór nie pasuje' in await page.text_content('#lib'), 'komunikat, gdy nic nie pasuje')
    check('xyzxyz' in await page.text_content('#libFind'), 'przycisk „Szukaj … w katalogu”')
    await page.fill('#libQ', '')
    check(await page.text_content('#libFind') == '', 'bez zapytania nie ma przycisku katalogu')
    await page.click('#libLvlSeg >> text=Trudne')
    lv = await page.eval_on_selector_all('#lib .song .lvl', 'els => els.map(e => e.textContent)')
    check(len(lv) == 4 and set(lv) == {'Trudne'}, 'filtr poziomu „Trudne” ' + str(lv))
    await page.click('#libLvlSeg >> text=Wszystkie')
    await library_view_tests(page, check)

    # Edytuj → Usuń (tylko pobrane)
    await page.click('#libEdit')
    check(await page.eval_on_selector_all('#lib .del', 'e => e.length') == 12 and await page.text_content('#libEdit') == 'Gotowe',
          '„Edytuj” pokazuje „Usuń” przy każdym pobranym utworze')
    await page.click('#lib .song >> nth=1')
    check(await page.evaluate("document.body.classList.contains('home')") and await page.evaluate("!song || song.title !== 'Für Elise full version'"),
          'w trybie edycji stuknięcie nie otwiera utworu')
    for _ in range(3):
        await page.click('#lib .song >> nth=0 >> .del')
    check(await page.evaluate("userSongs.length") == 9, 'usuwanie działa')
    await page.click('#libEdit')
    check(await page.eval_on_selector_all('#lib .del', 'e => e.length') == 0, '„Gotowe” chowa przyciski usuwania')
    await page.evaluate("userSongs.length = 0; saveUser(); renderLib()")
    check(await page.eval_on_selector_all('#lib .song.builtin', 'e => e.length') == 6 and 'nowe utwory' in (await page.text_content('#lib')).lower()
          and not await page.is_visible('#libEdit'), 'pusta lista: wbudowane, podpowiedź o katalogu, bez „Edytuj”')


async def library_view_tests(page, check):
    """Lista / kafelki, układ według wykonawców i tytułów, pasek liter, ulubione."""
    # widok: domyślnie lista (wąskie wiersze), przełącznik na kafelki i z powrotem
    check(not await page.evaluate("document.querySelector('#lib').classList.contains('list')"), 'domyślnie okładki (kafelki)')
    await page.click('#libViewSeg button[data-view=list]')
    check(await page.evaluate("document.querySelector('#lib').classList.contains('list')"), 'po przełączeniu widok „Lista”')
    hl = await page.evaluate("document.querySelector('#lib .song').getBoundingClientRect().height")
    vis = await page.evaluate("""() => { const sc = document.querySelector('#home').getBoundingClientRect();
        return [...document.querySelectorAll('#lib .song')].filter(e => { const b = e.getBoundingClientRect(); return b.top >= sc.top && b.bottom <= sc.bottom; }).length; }""")
    check(hl <= 70 and vis >= 14, 'lista: wiersz %d px, widać %d utworów (kafelków było 8+)' % (hl, vis))
    await page.click('#libViewSeg button[data-view=grid]')
    check(not await page.evaluate("document.querySelector('#lib').classList.contains('list')") and
          await page.evaluate("document.querySelector('#lib .song').getBoundingClientRect().height") > 150 and
          await page.evaluate("JSON.parse(localStorage.getItem('sk_settings')).libView") == 'grid', 'przełącznik na kafelki (zapamiętany)')
    await page.click('#libViewSeg button[data-view=list]')
    check(not await page.is_visible('#libIdx'), 'układ „Najnowsze” bez paska liter')

    # według wykonawców: sekcje na literę, wykonawca z kilkoma utworami ma podtytuł
    await page.evaluate("""() => { const abba = userSongs.find(u => u.title === 'ABBA – Dancing Queen');
        addUserSong(cache[abba.id] ? songBuf[abba.id] : songBuf[abba.id], 'ABBA – Mamma Mia', 'lakh:x/mm');
        addUserSong(songBuf[abba.id], 'The Beatles – Let It Be', 'lakh:x/lib'); }""")
    await page.click('#libSortSeg >> text=Wykonawcy')
    heads = await page.eval_on_selector_all('#lib .lhead', 'els => els.map(e => e.textContent)')
    check(heads[0] == 'A' and heads[1] == 'B' and heads[-2].startswith('Bez wykonawcy') and heads[-1] == 'Wbudowane utwory',
          'wykonawcy: litery, potem „Bez wykonawcy” i wbudowane ' + str(heads))
    subs = await page.eval_on_selector_all('#lib .lsub', 'els => els.map(e => e.textContent)')
    check(subs == ['ABBA 2 utwory'], 'podtytuł tylko dla wykonawcy z kilkoma utworami ' + str(subs))
    a = await page.eval_on_selector_all('#lib .lsec >> nth=0 >> .song .tt', 'els => els.map(e => e.textContent)')
    check(a == ['Dancing Queen', 'Mamma Mia'], 'ABBA razem, tytuły A–Z ' + str(a))
    b = await page.eval_on_selector_all('#lib .lsec >> nth=1 >> .song .art', 'els => els.map(e => e.textContent)')
    check(b == ['The Beatles'], '„The Beatles” pod literą B ' + str(b))
    grp = await page.evaluate("""() => { const sec = [...document.querySelectorAll('#lib .lsec')].find(x => x.querySelector('.lhead').textContent === 'C');
        return [...sec.querySelectorAll('.song .tt')].map(e => e.textContent); }""")
    check('Chopin – Nocturne Op. 9 No. 2 in E-flat major' in grp and 'The Rhythm of the Night' in grp,
          'wykonawca zgadnięty z „Chopin – …” (BitMidi), pełny tytuł zostaje na karcie ' + str(grp))
    check(await page.evaluate("guessArtist('Für Elise full version')") == '' and await page.evaluate("guessArtist('Moja bardzo długa nazwa pliku - x')") == '',
          'bez myślnika albo z długą nazwą – nie zgadujemy wykonawcy')
    # pasek liter: widoczny, stuknięcie w literę przewija do sekcji
    letters = await page.eval_on_selector_all('#libIdx b', 'els => els.map(e => e.textContent)')
    check(await page.is_visible('#libIdx') and letters[:2] == ['A', 'B'] and '#' in letters and letters[-1] == '•', 'pasek liter ' + str(letters))
    await page.evaluate("document.querySelector('#home').scrollTop = 0")
    box = await page.evaluate("(() => { const r = [...document.querySelectorAll('#libIdx b')].find(x => x.textContent === 'D').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
    await page.mouse.move(*box); await page.mouse.down(); await page.mouse.up()
    top = await page.evaluate("""() => { const h = [...document.querySelectorAll('#lib .lhead')].find(x => x.dataset.letter === 'D');
        return Math.round(h.parentNode.getBoundingClientRect().top - document.querySelector('#home').getBoundingClientRect().top); }""")
    check(abs(top) <= 2 and await page.evaluate("document.querySelector('#home').scrollTop") > 0, 'stuknięcie w „D” przewija do sekcji D (%d px)' % top)
    check(await page.evaluate("document.querySelector('#idxPop').textContent") == 'D', 'duża litera na środku przy przewijaniu')
    # według tytułów
    await page.click('#libSortSeg >> text=Tytuły A–Z')
    t = await page.eval_on_selector_all('#lib .lsec >> nth=0 >> .song .tt', 'els => els.map(e => e.textContent)')
    heads = await page.eval_on_selector_all('#lib .lhead', 'els => els.map(e => e.textContent)')
    check(heads[0] == 'A' and t == ['Africa'] and heads[-1] == 'Wbudowane utwory', 'tytuły A–Z ' + str(heads))
    check(await page.evaluate("[libLetter(libKey('2 Become 1')), libCmp(libKey('2 Become 1'), libKey('Zombie')), libLetter(libKey('Łzy'))]") == ['#', 1, 'L'],
          'cyfry pod „#” na końcu, polskie litery jak łacińskie')
    check(await page.evaluate("JSON.parse(localStorage.getItem('sk_settings')).libSort") == 'title', 'układ zapamiętany')
    # szukanie działa razem z układem
    await page.fill('#libQ', 'abba')
    check(await page.eval_on_selector_all('#lib .song', 'e => e.length') == 2, 'szukanie w układzie A–Z')
    await page.fill('#libQ', '')
    await page.click('#libSortSeg >> text=Najnowsze')

    # ulubione: gwiazdka na karcie, rząd na górze, otwieranie, zapamiętane, czyszczone przy usunięciu
    check(not await page.is_visible('#favs'), 'bez ulubionych nie ma rzędu „Ulubione”')
    await page.click('#lib .song:has-text("Mamma Mia") .fav')
    await page.click('#lib .song:has-text("Panie Janie") .fav')
    check(await page.evaluate("document.body.classList.contains('home')"), 'gwiazdka nie otwiera utworu')
    favs = await page.eval_on_selector_all('#favs .favcard b', 'els => els.map(e => e.textContent)')
    check(favs == ['Panie Janie', 'Mamma Mia'], 'rząd „Ulubione”: ostatnio dodane pierwsze ' + str(favs))
    check(await page.eval_on_selector_all('#lib .fav.on', 'e => e.length') == 2, 'gwiazdki zapalone na kartach')
    await page.click('#favs .favcard >> text=Panie Janie')
    check(await page.evaluate("song && song.title === 'Panie Janie'"), 'stuknięcie w ulubiony otwiera utwór')
    await go_home(page)
    await page.click('#libLvlSeg >> text=Trudne')
    favs = await page.eval_on_selector_all('#favs .favcard b', 'els => els.map(e => e.textContent)')
    check(favs == [t for t in favs if t != 'Panie Janie'], 'rząd ulubionych słucha filtra poziomu ' + str(favs))
    await page.click('#libLvlSeg >> text=Wszystkie')
    await page.click('#lib .song:has-text("Panie Janie") .fav')
    check(await page.eval_on_selector_all('#favs .favcard', 'e => e.length') == 1, 'drugie stuknięcie usuwa z ulubionych')
    mm = await page.evaluate("userSongs.find(u => u.title === 'ABBA – Mamma Mia').id")
    check(await page.evaluate("!!JSON.parse(localStorage.getItem('sk_settings')).fav[%r]" % mm), 'ulubione zapamiętane')
    await page.evaluate("""() => { ['ABBA – Mamma Mia', 'The Beatles – Let It Be'].forEach(t => removeUserSong(userSongs.find(u => u.title === t))); }""")
    check(await page.evaluate("Object.keys(S.fav).length") == 0 and not await page.is_visible('#favs'), 'usunięcie utworu czyści ulubione')
    await page.click('#libEdit')
    check(await page.eval_on_selector_all('#lib .fav', 'e => e.length') == 6, 'w trybie „Edytuj” gwiazdki tylko przy wbudowanych')
    await page.click('#libEdit')


async def catalog_tests(page, check):
    """Zakładka „Nowe utwory”: prawdziwe spisy (lakh.json, lakh-info.json, bimmuda.json), wyniki z internetu i pliki podstawione."""
    names = lambda: page.eval_on_selector_all('.cat', 'els => els.map(e => e._e.a + " – " + e._e.t)')
    idle = lambda: page.wait_for_function("!cat.busy && catA.active === 0 && !catA.queue.length", timeout=8000)
    # wyniki z internetu, poziom liczony w tle
    await page.fill('#catQ', 'zzqx test')
    await page.wait_for_function("cat.on.length === 2", timeout=5000)
    await idle()
    await page.wait_for_timeout(200)
    r = await page.eval_on_selector_all('.cat', 'els => els.map(e => e.querySelector("b").textContent + "|" + e.querySelector(".lv").textContent).sort()')
    check(r == ['Chopin Waltz Test|trudne', 'Chopin nocturne test|łatwe'], 'internet: wyniki z obu bibliotek z poziomem ' + str(r))
    await page.click('#catLvlSeg [data-lvl="1"]')
    check(await page.eval_on_selector_all('.cat b', 'e => e.map(x => x.textContent)') == ['Chopin nocturne test'], 'filtr „Łatwe”')
    await page.click('#catLvlSeg [data-lvl="2"]')
    check('na poziomie „Średnie”' in await page.text_content('#catMsg'), 'pusty poziom pokazuje komunikat')
    await page.click('#catLvlSeg [data-lvl="0"]')
    check(await page.evaluate("JSON.parse(localStorage.getItem('sk_levels'))['bitmidi:222'].l") == 3, 'poziomy są zapamiętane')
    # dodanie do biblioteki
    await page.click('.cat:has-text("nocturne")')
    await page.click('#catAdd')
    await page.wait_for_function("userSongs.length === 1", timeout=3000)
    r = await page.evaluate("({u: userSongs[0].src, lvl: userSongs[0].lvl, ml: userSongs[0].ml, saved: JSON.parse(localStorage.getItem('sk_songs')).length})")
    check(r == {'u': 'commons:111', 'lvl': 1, 'ml': 1, 'saved': 1} and HITS['commons'] == 1, '„Dodaj”: utwór w bibliotece, plik pobrany raz ' + str(r) + str(HITS['commons']))
    check(await page.is_disabled('#catAdd') and 'masz w bibliotece' in await page.text_content('.cat:has-text("nocturne")'), 'oznaczenie, że już mam ten utwór')
    await page.click('#catMissing')
    check(await page.eval_on_selector_all('.cat', 'e => e.length') == 1, '„Ukryj te, które mam”')
    await page.click('#catMissing')

    # spis: od razu przy pisaniu, literówki, jeden wiersz na utwór
    await page.fill('#catQ', 'dancig queen')
    n = await names()
    check(n[0] == 'ABBA – Dancing Queen' and len([x for x in n if 'Dancing Queen' in x]) == 1 and 'Wyniki dla Dancing Queen' in await page.text_content('.nres'),
          'literówka: „dancig queen” znajduje jeden wiersz „Dancing Queen” ' + str(n[:3]))
    check(not await page.is_visible('#catDet'), 'szukanie samo nie otwiera panelu utworu')
    for how, act in (('„×”', lambda: page.click('#detClose')), ('drugie stuknięcie w utwór', lambda: page.click('.cat >> nth=0')),
                     ('stuknięcie obok', lambda: page.click('.nres > span')), ('Escape', lambda: page.keyboard.press('Escape'))):
        await page.click('.cat >> nth=0')
        opened = await page.is_visible('#catDet') and await page.is_visible('#detClose')
        await act()
        check(opened and not await page.is_visible('#catDet'), 'panel utworu (w poziomie) zamyka: ' + how)
    await page.wait_for_function("!cat.busy", timeout=8000)
    check(not await page.is_visible('#catDet'), 'zamknięty panel nie wraca, gdy dojdą wyniki z internetu')
    await page.click('.cat >> nth=0')
    r = await page.evaluate("({n: cat.sel.vers.length, url: cat.sel.vers.map(v => v.url).find(u => u.endsWith('/ABBA/Dancing_Queen.mid') || u.includes('/ABBA/Dancing_Queen.')), m: cat.sel.vers[0].m, f: cat.sel.vers[0].f})")
    check(r['n'] > 3 and r['url'].startswith('https://raw.githubusercontent.com/imsparsh/Lakh-MIDI-Dataset-Clean/') and r['m'] == 1 and r['f'] == 3, 'wersje w panelu; melodia łatwa, całość trudna ' + str(r))
    q = await page.evaluate("""() => { const f = q => { const t = catTranslate(q), r = nxFind(t || q); return r.list.slice(0, 3).map(e => e.a + ' – ' + e.t); };
        return {met: f('metalica')[0], mj: f('michael jakson')[0], boh: f('bohemian rapsody')[0], abba: f('abba')[0], queen: f('queen').every(x => x.startsWith('Queen –')), beet: f('bethoven')[0],
                eliza: f('dla elizy')[0], noc: f('cicha noc')[0], part: f('beatles yest')[0], none: f('zzqx').length}; }""")
    check(q['met'].startswith('Metallica') and q['mj'].startswith('Michael Jackson') and q['boh'] == 'Queen – Bohemian Rhapsody' and q['beet'].startswith('Ludwig van Beethoven') and q['none'] == 0, 'szukanie z literówkami ' + str(q))
    check(q['abba'] == 'ABBA – Dancing Queen' and q['queen'] and q['part'] == 'The Beatles – Yesterday', 'najpierw wykonawca i największe przeboje, początek słowa wystarczy')
    check(q['eliza'].endswith('Fur Elise') and q['noc'].endswith('Silent Night'), 'polskie nazwy: „dla elizy”, „cicha noc”')
    r = await page.evaluate("(() => { const t = performance.now(); ['metalica', 'love', 'a', 'michael jakson'].forEach(nxFind); return (performance.now() - t) / 4; })()")
    check(r < 120, 'szukanie jest szybkie (%.0f ms na zapytanie)' % r)

    # odsłuch przed pobraniem, potem „Zagraj teraz”
    await idle()
    HITS['lakh'] = 0
    await page.evaluate("catA.buf.clear()")
    before = await page.evaluate("userSongs.length")
    await page.click('.dv >> nth=0 >> .pv')
    await page.wait_for_function("pv.src !== ''", timeout=3000)
    await page.wait_for_timeout(150)
    check(await page.get_attribute('.dv >> nth=0 >> .pv', 'aria-label') == 'Zatrzymaj' and 'gra' in await page.text_content('.dv.play small'), 'odsłuch wersji gra')
    check(await page.evaluate("[...pv.mel].length") == 1, 'odsłuch wyróżnia melodię')
    check(await page.evaluate("!!unlockEl && !unlockEl.paused") and await page.evaluate("actx.state") == 'running', 'odsłuch odblokowuje dźwięk iPada')
    check(await page.evaluate("userSongs.length") == before, 'odsłuch niczego nie zapisuje')
    await page.click('.dv >> nth=0 >> .pv')
    check(await page.evaluate("pv.src") == '', 'drugie stuknięcie zatrzymuje odsłuch')
    await page.click('.dv >> nth=0 >> .pv')
    await page.wait_for_function("pv.src !== ''", timeout=3000)
    await page.click('#catPlay')
    await page.wait_for_function("playing", timeout=3000)
    r = await page.evaluate("({t: song.title, home: document.body.classList.contains('home'), pv: pv.src, mode: S.mode})")
    check(r == {'t': 'ABBA – Dancing Queen', 'home': False, 'pv': '', 'mode': 'wait'} and HITS['lakh'] == 1, '„Zagraj teraz”: otwiera i startuje, plik pobrany raz ' + str(r) + str(HITS['lakh']))
    await page.click('#backBtn')
    check(await page.is_visible('#catalog') and await page.input_value('#catQ') == 'dancig queen', 'powrót z grania do wyników')
    check(not await page.is_visible('#catDet'), 'po powrocie z grania panel jest zamknięty')

    # Billboard: hity z rokiem, sama melodia
    await page.fill('#catQ', 'ed sheeran')
    n = await names()
    check(set(n[:4]) == {'Ed Sheeran – Shivers', 'Ed Sheeran – Perfect', 'Ed Sheeran – Shape of You', 'Ed Sheeran – Thinking Out Loud'}, 'hity Eda Sheerana ' + str(n[:4]))
    await page.click('.cat:has-text("Shivers")')
    check('hit 2022' in await page.text_content('.dtop') and 'Sama melodia' in await page.text_content('.dvers') and
          (await page.evaluate("cat.sel.vers[0].url")).endswith('/bimmuda_dataset/2022/5/2022_05_full.mid'), 'Billboard: rok hitu, sama melodia, adres pliku')
    await page.click('#catAdd')
    await page.wait_for_function("userSongs.some(u => u.src === 'billboard:2022/5/2022_05_full.mid')", timeout=3000)
    check(await page.evaluate("songUrl({src: 'lakh:ABBA/Dancing_Queen'}).then(u => u.endsWith('/ABBA/Dancing_Queen.mid'))"), 'adres brakującego pliku odtworzony z src')

    # Sesh's MIDI Vault (gry, filmy) i polskie kolędy
    await page.fill('#catQ', 'wiedźmin')
    n = await names()
    check(len(n) >= 10 and all(x.startswith('The Witcher –') for x in n[:10]), '„wiedźmin” znajduje The Witcher ' + str(n[:3]))
    await page.click('.cat:has-text("Toss a Coin")')
    check((await page.evaluate("cat.sel.vers[0].url")).startswith('https://raw.githubusercontent.com/Seshngames/Sesh-s-MIDI-Vault/') and await page.evaluate("cat.sel.vers[0].m") > 0, 'Sesh: adres pliku i poziom')
    await page.click('#catAdd')
    await page.wait_for_function("userSongs.some(u => u.src.startsWith('vault:Witcher'))", timeout=3000)
    r = await page.evaluate("(() => { const u = userSongs.find(u => u.src.startsWith('vault:')), p = songParts(u); return songUrl({src: u.src}).then(x => [p.artist, p.srcName, x === u.url]); })()")
    check(r == ['The Witcher', 'Sesh', True], 'Sesh w bibliotece, adres odtworzony z src ' + str(r))
    await page.fill('#catQ', 'kolędy')
    n = await names()
    check(len([x for x in n[:11] if x.startswith('Kolęda – ')]) == 11 and 'christmas carol' not in await page.text_content('.nres'), '„kolędy” daje najpierw 11 polskich kolęd ' + str(n[:3]))
    await idle()
    await page.wait_for_timeout(200)
    check(await page.evaluate("nx.list.filter(e => e.g === 'k').every(e => entryInfo(e) && entryInfo(e).m > 0)"), 'poziom kolęd policzony po pobraniu')
    await page.fill('#catQ', 'lulajze')
    check((await names())[0] == 'Kolęda – Lulajże, Jezuniu', 'kolęda po tytule bez polskich znaków')
    await page.click('.cat >> nth=0')
    await page.click('#catPlay')
    await page.wait_for_function("playing", timeout=3000)
    check(await page.evaluate("song.title") == 'Kolęda – Lulajże, Jezuniu' and await page.evaluate("voiceOf(song)") is not None, 'kolęda: „Zagraj teraz”')
    await page.click('#backBtn')
    check(await page.evaluate("nxLoad().then(l => l.every(e => e.vers.every(v => v.url)))"), 'każda wersja ma adres')

    # przeglądanie: kategorie, rzędy, „Więcej: …”, wykonawcy
    await page.click('#catClear')
    heads = await page.eval_on_selector_all('#catList .nhead h2', 'e => e.map(x => x.textContent)')
    check('Łatwe melodie wielkich hitów' in heads and any(h.startswith('Więcej: ') for h in heads) and await page.eval_on_selector_all('.ncard2', 'e => e.length') > 30, '„Dla Ciebie”: rzędy okładek ' + str(heads))
    for k in ('hits', 'pop', 'dance', 'screen', 'classic', 'xmas', 'kids'):
        await page.click(f'#catCats [data-k={k}]')
        c = await page.eval_on_selector_all('.ncard2', 'e => e.length')
        check(c >= 5, 'kategoria %s ma utwory (%d)' % (k, c))
    await page.click('.ncard2 >> nth=0')
    check(await page.is_visible('#catDet') and await page.is_visible('#catPlay'), 'stuknięcie w okładkę otwiera panel')
    await page.click('#catCats [data-k=artists]')
    await page.click('.nart button:has-text("ABBA")')
    check(await page.input_value('#catQ') == 'ABBA' and (await names())[0].startswith('ABBA –'), 'wykonawca z listy A–Z')
    await page.set_viewport_size({'width': 820, 'height': 1180})
    await page.fill('#catQ', 'queen')
    check(not await page.is_visible('#catDet'), 'w pionie panel dopiero po wybraniu utworu')
    await page.click('.cat >> nth=1')
    await page.click('#detClose')
    check(not await page.is_visible('#catDet'), 'w pionie panel zamyka „×”')
    await page.set_viewport_size({'width': 1180, 'height': 820})
    await page.click('#catClear')
    await page.click('#homeTabs [data-tab=lib]')
    await page.evaluate("stop(); song = BUILTIN.find(b => suggestVoice(b).v === 'piano')")  # następne testy słuchają fortepianu
    row = await page.evaluate("[...document.querySelectorAll('#lib .song')].map(e => e.textContent).find(t => t.includes('Shivers'))")
    check(row is not None and row.startswith('Ed SheeranShivers') and 'Billboard' in row, 'biblioteka: wykonawca, tytuł i źródło ' + str(row))


async def storage_tests(page, check):
    """Zapis pobranych utworów: lista w localStorage, pliki w IndexedDB; przenosiny starego zapisu;
    dużo dużych plików (dawniej localStorage się zapełniał i utwory znikały po zamknięciu); odzyskiwanie brakującego pliku."""
    import base64
    hits = {'n': 0}

    async def lost(route):
        hits['n'] += 1
        await route.fulfill(status=200, headers={'Access-Control-Allow-Origin': '*'}, content_type='audio/midi', body=TINY_MIDI)
    await page.route('https://upload.wikimedia.org/odzysk-test.mid', lost)

    async def until(expr, ms=8000):
        """Czeka, aż wyrażenie (może zwracać Promise) da prawdę."""
        for _ in range(ms // 100):
            if await page.evaluate(expr):
                return True
            await page.wait_for_timeout(100)
        return False

    # stary zapis (plik w liście) → po starcie przeniesiony do IndexedDB
    await page.evaluate("""b => localStorage.setItem('sk_songs', JSON.stringify([{id: 'ustary', title: 'Stary zapis', b64: b, src: 'bitmidi:77'}]))""",
                        base64.b64encode(TINY_MIDI).decode())
    await page.reload()
    await page.wait_for_function("!JSON.parse(localStorage.getItem('sk_songs'))[0].b64", timeout=5000)
    await go_home(page)
    check(await page.evaluate("idbGet('song:ustary').then(t => !!t)"), 'stary zapis: plik przeniesiony z listy do IndexedDB')
    check('Stary zapis' in await page.text_content('#lib'), 'stary zapis: utwór dalej w bibliotece')

    # 12 plików po 450 KB (razem ponad 5 MB) – wszystkie muszą przetrwać ponowne otwarcie
    big = list(TINY_MIDI + bytes(450000))
    ids = await page.evaluate("""b => { const out = [];
        for (let i = 0; i < 12; i++) out.push(addUserSong(new Uint8Array(b).buffer, 'Duży ' + i, 'bitmidi:9' + i).id);
        return out; }""", big)
    await page.evaluate("""() => addUserSong(new Uint8Array(%s).buffer, 'Do odzyskania', 'commons:999', 'https://upload.wikimedia.org/odzysk-test.mid')"""
                        % json.dumps(list(TINY_MIDI)))
    check(await until("Promise.all(userSongs.map(u => idbGet(SONG_KEY(u.id)))).then(a => a.every(Boolean))"), 'pliki zapisane w IndexedDB')
    lst = await page.evaluate("localStorage.getItem('sk_songs')")
    check('"b64"' not in lst and len(lst) < 20000, 'lista w localStorage bez plików (%d znaków)' % len(lst))
    await page.reload()
    await page.wait_for_timeout(500)
    await go_home(page)
    cards = await page.eval_on_selector_all('#lib .song.user', 'els => els.length')
    check(cards == 14, 'po ponownym otwarciu są wszystkie pobrane utwory (%d z 14)' % cards)
    await page.click('#lib .song.user >> text=Duży 3')
    check(await until("$('#songTitle').textContent === 'Duży 3'"), 'duży utwór otwiera się po ponownym otwarciu')
    await go_home(page)

    # plik zniknął z IndexedDB (lista została) → pobrany znowu z zapisanego adresu
    await page.evaluate("idbDel(SONG_KEY(userSongs.find(u => u.title === 'Do odzyskania').id))")
    await page.reload()
    await go_home(page)
    await until("idbGet(SONG_KEY(userSongs.find(u => u.title === 'Do odzyskania').id)).then(Boolean)")
    check(hits['n'] == 1, 'brakujący plik pobrany znowu (zapytań: %d)' % hits['n'])
    await page.click('#lib .song.user >> text=Do odzyskania')
    check(await until("$('#songTitle').textContent === 'Do odzyskania'"), 'odzyskany utwór się otwiera')
    await go_home(page)
    check(await page.evaluate("LOG.some(l => String(l).includes('PAMIĘĆ: utworów 14'))"), 'wpis „PAMIĘĆ:” w dzienniku')

    # otwarcie utworu, którego pliku nie ma jeszcze w pamięci (wczytanie z IndexedDB w chwili stuknięcia)
    await page.evaluate("(() => { const u = userSongs.find(x => x.title === 'Duży 5'); delete songBuf[u.id]; delete cache[u.id]; })()")
    await page.click('#lib .song.user >> text=Duży 5')
    check(await until("$('#songTitle').textContent === 'Duży 5'"), 'utwór wczytany z IndexedDB w chwili otwarcia')
    await go_home(page)
    check(hits['n'] == 1, 'bez zbędnego pobierania (zapytań: %d)' % hits['n'])

    # usuwanie kasuje też plik
    gone = await page.evaluate("userSongs[userSongs.length - 1].id")   # pierwsza karta = najnowszy utwór
    await page.click('#libEdit')
    await page.click('#lib .song.user >> nth=0 >> .del')
    await page.click('#libEdit')
    check(await page.evaluate("userSongs.length") == 13 and await until("idbGet('song:%s').then(t => !t)" % gone),
          'usunięty utwór znika też z IndexedDB')


def chrome_path():
    for name in ('google-chrome', 'chromium', 'chromium-browser'):
        p = shutil.which(name)
        if p:
            return p
    return None


async def main():
    failures = []

    def check(cond, msg):
        print(('OK   ' if cond else 'BŁĄD ') + msg)
        if not cond:
            failures.append(msg)

    async with async_playwright() as p:
        exe = chrome_path()
        browser = await p.chromium.launch(executable_path=exe, args=['--no-sandbox']) if exe \
            else await p.chromium.launch()
        page = await browser.new_page(viewport={'width': 1180, 'height': 820})
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        await page.add_init_script(MOCK)
        await route_piano(page)
        await page.goto(serve())
        await page.wait_for_timeout(400)

        check('połączony' in await page.text_content('#status') and 'Bluetooth Session 1' in await page.get_attribute('#status', 'title'), 'wykrywa keyboard')
        check(await page.evaluate("document.body.classList.contains('home')") and not await page.is_visible('#kbd'),
              'start: ekran biblioteki (bez klawiatury)')
        lib = await page.eval_on_selector_all('#lib .song.builtin', 'els => els.map(e => e.querySelector(".tt").textContent + "|" + e.querySelector(".lvl").textContent)')
        check('Wlazł kotek na płotek|Łatwe' in lib and 'Dla Elizy – początek|Średnie' in lib, 'wbudowane utwory mają poziom ' + str(lib))
        await start_tests(page, check)
        await page.wait_for_timeout(200)
        check(await page.evaluate("""[...document.querySelectorAll('#lib .song.builtin .cov')].filter(c => c.width > 100 &&
              c.getContext('2d').getImageData(c.width >> 1, c.height >> 1, 1, 1).data.slice(0, 3).some(v => v > 30)).length""") == 6, 'karty mają namalowaną okładkę')

        # Tryb „Czekaj na mnie”: Oda do radości zaczyna się od E4 (MIDI 64 -> światło 43)
        await page.click('#lib >> text=Oda do radości – Beethoven')
        check(not await page.evaluate("document.body.classList.contains('home')") and await page.is_visible('#kbd')
              and await page.is_visible('#backBtn') and not await page.is_visible('#home'), 'stuknięcie w kartę otwiera ekran grania')
        await page.click('#playBtn')
        await page.wait_for_timeout(100)
        sent = await page.evaluate('__sent')
        check([0xA2, 43, 1] in sent, 'zapala pierwszy klawisz (A2 2b 01)')
        await page.evaluate('__in.fire([0x90,64,90]); __in.fire([0x80,64,0])')
        await page.wait_for_timeout(150)
        check('krok 2' in await page.text_content('#posTxt'), 'po trafieniu przechodzi do kroku 2')
        await page.evaluate('__in.fire([0x90,61,90])')
        check('Pomyłki 1' in await page.text_content('#stats'), 'liczy pomyłkę')

        await hands_tests(page, check)
        await parser_tests(page, check)
        await view_tests(page, check)
        await demo_tests(page, check)
        await options_menu_tests(page, check)

        # Powrót do biblioteki: zapamiętane miejsce i „Graj dalej”
        await page.evaluate('stepIdx = 5; refreshView()')
        step = await page.evaluate('stepIdx')
        await page.click('#backBtn')
        check(await page.evaluate("document.body.classList.contains('home')") and await page.evaluate('!playing'), '„Biblioteka” wraca do listy i zatrzymuje granie')
        await page.click('#homeTabs [data-tab=start]')
        check('Oda do radości' in await page.text_content('#hero h2') and 'krok %d z' % (step + 1) in await page.text_content('#hero') and
              await page.text_content('#heroPlay') == 'Graj dalej', 'start: na środku ostatni utwór, postęp i „Graj dalej”')
        await page.click('#heroPlay')
        await page.wait_for_timeout(100)
        check(await page.evaluate('song.title') == 'Oda do radości – Beethoven' and await page.evaluate('stepIdx') == step and await page.evaluate('playing'),
              '„Graj dalej” wraca do tego samego kroku i od razu startuje (%s)' % step)
        await go_home(page)

        # Cały utwór na dwie ręce (akordy)
        await page.click('#lib >> text=Gama C-dur (obie ręce)')
        await page.click('#playBtn')
        keys = await page.evaluate("""() => ({lh: [...document.querySelectorAll('.key.lit.lh')].map(e => +e.dataset.n),
            rh: [...document.querySelectorAll('.key.lit:not(.lh)')].map(e => +e.dataset.n), felt: document.querySelectorAll('#felt i.lh').length})""")
        check(keys['lh'] == [48] and keys['rh'] == [60] and keys['felt'] == 1, 'klawisze świecą w kolorach rąk (C3 lewa, C4 prawa) ' + str(keys))
        for _ in range(20):
            st = await page.evaluate('steps[stepIdx] ? steps[stepIdx].notes : null')
            if not st:
                break
            for n in st:
                await page.evaluate(f'__in.fire([0x90,{n},90])')
        await page.wait_for_timeout(100)
        check(await page.evaluate("document.querySelector('#result').classList.contains('open')"),
              'kończy utwór i pokazuje wynik')
        await page.click('#closeRes')
        await look_tests(page, check)
        await loop_tests(page, check)
        await accomp_tests(page, check)

        # Wybór ścieżek: piosenka → tylko melodia (⭐) z nazwą instrumentu; fortepian → obie ręce
        check(await page.query_selector('#file') is None and await page.query_selector('.addfile') is None,
              'nie ma już ręcznego dodawania plików MIDI')
        await add_song(page, POP_MIDI, 'Piosenka')
        await page.wait_for_function("song && song.title === 'Piosenka'")
        chips = await page.eval_on_selector_all('#tracks .chip', 'els => els.map(e => [e.textContent, e.classList.contains("on")])')
        on = [c[0] for c in chips if c[1]]
        star = await page.eval_on_selector_all('#tracks .chip', 'els => els.map(e => !!e.querySelector(".star"))')
        check(len(chips) == 3 and len(on) == 1 and on[0].startswith('Synth') and star.count(True) == 1 and star[chips.index([on[0], True])],
              'piosenka: zaznaczona tylko melodia (z gwiazdką) ' + str(chips))
        check('Lead 2 (sawtooth)' in on[0] and any('Electric Bass (finger)' in c[0] for c in chips), 'ścieżki pokazują instrument')
        check(await page.evaluate('ns.every(n => n.m >= 71)'), 'odtwarzacz dostaje tylko nuty melodii')
        r = await page.evaluate("""() => ({hand: document.querySelector('#handOpt').hidden, accOpt: document.querySelector('#accOpt').hidden,
            acc: acc.length > 0 && acc.every(n => n.h === 'A' && !sel.has(n.track)), why: document.querySelector('#accWhy').textContent})""")
        check(r['hand'] and not r['accOpt'] and r['acc'] and 'pozostałe ścieżki' in r['why'],
              'piosenka: melodia moja, pozostałe ścieżki grają jako akompaniament ' + str(r))
        check(await page.text_content('#trkAll') == 'Zaznacz wszystkie', 'przycisk „Zaznacz wszystkie” przy ścieżkach')
        await page.click('#optsBtn')
        check(await page.is_visible('#trkOpt') and await page.is_visible('#tracks .chip'), 'ścieżki w panelu „Opcje”')
        await page.click('#trkAll')
        r = await page.evaluate("""() => ({sel: sel.size, on: document.querySelectorAll('#tracks .chip.on').length,
            acc: acc.length, mine: new Set(ns.map(n => n.track)).size, btn: document.querySelector('#trkAll').textContent})""")
        check(r == {'sel': 3, 'on': 3, 'acc': 0, 'mine': 3, 'btn': 'Zaznacz wszystkie'},
              '„Zaznacz wszystkie” zaznacza wszystkie ścieżki i gra je jako moje ' + str(r))
        await page.click('#trkAll')
        check(await page.evaluate('sel.size') == 3 and await page.is_visible('#trkAll'), 'drugie stuknięcie nic nie odznacza, przycisk zostaje')
        await page.click('#tracks .chip >> text=Pad')
        await page.click('#tracks .chip >> text=Bass')
        check(await page.evaluate('sel.size') == 1 and await page.eval_on_selector_all('#tracks .chip', 'els => els.length') == 3 and
              not await page.evaluate("document.querySelector('#trkAll').classList.contains('on')"),
              'po „Zaznacz wszystkie” ścieżki dalej widoczne i można je odznaczać pojedynczo')
        await page.click('#tracks .chip >> text=Bass')
        check(await page.evaluate('sel.size') == 2, 'można dołączyć bas')
        await add_song(page, PIANO_MIDI, 'Fortepian')
        await page.wait_for_function("song && song.title === 'Fortepian'")
        check(await page.evaluate('sel.size') == 2 and await page.evaluate('song.melody') == -1, 'fortepian na dwie ręce: obie ścieżki')
        await voice_tests(page, check)
        await page.evaluate("userSongs.length = 0; saveUser(); renderLib()")

        await library_tests(page, check)

        # Katalog utworów (odpowiedzi bibliotek są podstawione, bez internetu)
        await mock_catalog(page)
        # jedna wyszukiwarka: Enter w bibliotece, gdy nic nie pasuje, szuka w katalogu
        await go_home(page)
        await page.fill('#libQ', 'chopin testowy')  # Lakh tego nie zna, więc wyniki są tylko z podstawionych bibliotek
        await page.press('#libQ', 'Enter')
        await page.wait_for_selector('.nsub, .cat', timeout=5000)
        check(await page.evaluate("homeTab === 'new' && document.querySelector('#catQ').value === 'chopin testowy'") and await page.is_visible('#catalog'),
              'Enter w wyszukiwarce biblioteki (nic nie pasuje) szuka w „Nowych utworach”')
        await page.evaluate("document.querySelector('#libQ').value = ''; renderLib()")
        await catalog_tests(page, check)

        await mock_catalog(page, bitmidi_ok=False)
        await page.evaluate("userSongs.length = 0; saveUser(); renderLib()")
        await open_catalog(page)
        await page.fill('#catQ', 'zzqx nokturn')
        await page.wait_for_selector('#catMsg:has-text("BitMidi")', timeout=5000)
        check(await page.eval_on_selector_all('.cat', 'e => e.length') == 1, 'gdy BitMidi nie działa, wyniki z Wikimedii dalej są')
        await page.click('#catClear')
        await page.click('#homeTabs [data-tab=lib]')

        # Dziennik
        await page.click('#openSettings')
        await page.wait_for_timeout(200)
        log = await page.input_value('#logBox')
        check('WYSŁANO: a2' in log, 'dziennik zapisuje wysłane wiadomości')

        # Brzmienie fortepianu: pobrane raz przy pierwszym dźwięku, zapisane w IndexedDB, po przeładowaniu z pamięci
        await page.wait_for_function("piano.state === 'ready' || piano.state === 'error'", timeout=10000)
        check(await page.evaluate("piano.state") == 'ready', 'fortepian wczytany ' + str(await page.evaluate("piano.msg")))
        check(await page.evaluate("Object.keys(piano.bufs).length") == 88, 'fortepian ma 88 nut')
        check(await page.evaluate("Object.values(piano.bufs).every(b => b.numberOfChannels === 1 && b.duration <= PIANO_SEC + 0.01)"),
              'próbki mono i przycięte')
        check(HITS['piano'] == 1, 'próbki pobrane raz (zapytań: %d)' % HITS['piano'])
        check(await page.evaluate("idbGet(PIANO_KEY).then(t => !!t && t.length > 1000)"), 'próbki zapisane w IndexedDB')
        made = await page.evaluate("""() => { let made = 0; const o = actx.createBufferSource;
            actx.createBufferSource = function () { made++; return o.call(this); };
            tone(60, 0.3); tone(110, 0.3); tone(10, 0.3); return made; }""")
        check(made == 3, 'tone() gra próbkami, też poza zakresem 21–108 (%d)' % made)
        if not await page.evaluate("document.querySelector('#settings').classList.contains('open')"):
            await page.click('#openSettings')
        check('gotowy' in await page.text_content('#pianoStatus'), 'Ustawienia pokazują stan fortepianu')
        await page.click('#voiceTestBtn')
        await page.select_option('#voiceSel', 'piano')
        check(await page.evaluate("S.voice") == 'piano', 'Ustawienia: można wybrać „zawsze fortepian”')
        await page.select_option('#voiceSel', 'auto')
        await page.select_option('#demoOutSel', 'ipad')
        check(await page.evaluate("S.demoOut") == 'ipad', 'Ustawienia: Pokaz na iPadzie')
        await page.select_option('#demoOutSel', 'kbd')
        # ustawienia sprzed tej zmiany (Pokaz „fortepian z iPada”, prosty dźwięk) przechodzą na nowe
        await page.evaluate("""localStorage.setItem('sk_settings', JSON.stringify(Object.assign(JSON.parse(localStorage.getItem('sk_settings')),
            {voice: 'synth', demoVoice: 'ipad', voiceVer: undefined, songVoice: undefined, kbdMode: undefined, demoOut: undefined})))""")
        await page.reload()
        await page.wait_for_timeout(300)
        await page.evaluate("ensureAudio()")
        await page.wait_for_function("piano.state === 'ready'", timeout=10000)
        check(await page.evaluate("piano.fromCache") and HITS['piano'] == 1,
              'po przeładowaniu fortepian z pamięci, bez pobierania (zapytań: %d)' % HITS['piano'])
        mig = await page.evaluate("({v: S.voice, d: S.demoOut, k: S.kbdMode, sv: S.songVoice, old: 'demoVoice' in S, ver: S.voiceVer})")
        check(mig == {'v': 'auto', 'd': 'ipad', 'k': 'song', 'sv': {}, 'old': False, 'ver': 2}, 'stare ustawienia brzmienia przeniesione ' + str(mig))

        await storage_tests(page, check)

        check(not errors, 'brak błędów JS ' + (str(errors) if errors else ''))
        await browser.close()

    print('\nWYNIK:', 'wszystko OK' if not failures else f'{len(failures)} błąd(y)')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    asyncio.run(main())
