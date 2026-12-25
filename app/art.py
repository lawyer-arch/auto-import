"""Рисунки-заглушки: тестовые «фото» машин и сцена первого экрана. Заменяются настоящими фотографиями."""
WHEELS = {"suv": (90, 306), "sedan": (86, 312), "wagon": (86, 310), "minivan": (84, 312), "hatchback": (92, 298)}
BODY = {
    "suv": "M14 118C13 98 20 88 40 84L104 74C126 46 144 33 172 31L296 31C324 33 340 48 352 72L376 80C387 86 387 104 385 122L378 131L20 131Z",
    "sedan": "M14 119C14 105 22 98 42 95L108 86C134 63 160 50 200 48L234 48C270 50 292 66 312 83L372 91C386 95 387 106 385 122L379 130L20 130Z",
    "wagon": "M14 119C14 104 22 97 42 93L108 84C132 60 156 48 194 46L306 46C332 48 346 62 356 82L376 90C387 96 387 106 385 122L379 130L20 130Z",
    "minivan": "M12 118C11 96 18 86 36 80L76 66C104 36 126 23 160 21L322 21C350 23 362 42 370 74L380 84C388 92 387 106 385 122L378 131L20 131Z",
    "hatchback": "M24 119C24 104 32 96 50 92L108 82C130 57 152 45 186 43L274 43C306 45 326 60 340 82L362 92C372 98 372 108 370 122L364 130L30 130Z"}
GLASS = {
    "suv": ["M122 74C139 51 153 41 174 40L206 40L206 74Z", "M214 40L268 40L270 74L214 74Z", "M277 40L294 40C314 42 326 54 334 73L279 74Z"],
    "sedan": ["M126 85C147 66 169 57 200 56L206 56L206 84Z", "M214 56L234 56C260 58 278 70 294 84L214 84Z"],
    "wagon": ["M126 83C145 63 165 55 194 54L206 54L206 82Z", "M214 54L268 54L272 82L214 82Z", "M277 54L304 54C322 56 332 66 340 82L281 82Z"],
    "minivan": ["M96 66C116 42 134 31 160 30L188 30L188 68Z", "M196 30L262 30L264 68L196 68Z", "M271 30L320 30C338 32 348 46 354 68L273 68Z"],
    "hatchback": ["M126 82C143 61 160 52 186 51L200 51L200 81Z", "M208 51L272 51C294 53 308 64 320 81L208 81Z"]}


def wheel(x, y=130, r=27):
    spokes = "".join(f'<rect x="{x - 2.4}" y="{y - r * .62}" width="4.8" height="{r * .62}" rx="2" transform="rotate({a} {x} {y})"/>' for a in range(0, 360, 60))
    return (f'<circle cx="{x}" cy="{y}" r="{r + 4}" fill="#0b0c0e"/><circle cx="{x}" cy="{y}" r="{r}" fill="#1a1c1f"/>'
            f'<circle cx="{x}" cy="{y}" r="{r * .68:.1f}" fill="#4a4e54"/><g fill="#d3d6da">{spokes}</g><circle cx="{x}" cy="{y}" r="{r * .68:.1f}" fill="none" stroke="#c9ccd1" stroke-width="2.4"/><circle cx="{x}" cy="{y}" r="4.5" fill="#2a2d31"/>')


def car(kind, color):
    """Машина в поле 400×160, носом влево. Градиенты лежат в defs()."""
    a, b = WHEELS[kind]
    glass = "".join(f'<path d="{g}" fill="url(#gl)"/>' for g in GLASS[kind])
    low = "M30 112H372" if kind != "hatchback" else "M38 112H360"
    end = 372 if kind != "hatchback" else 357
    return (f'<ellipse cx="200" cy="156" rx="190" ry="7" fill="#000" opacity=".28" filter="url(#bl)"/><path d="{BODY[kind]}" fill="{color}"/><path d="{BODY[kind]}" fill="url(#sh)"/>'
            f'{glass}<path d="{low}" stroke="#000" stroke-opacity=".22" stroke-width="2"/><path d="M60 95H350" stroke="#fff" stroke-opacity=".28" stroke-width="2"/>'
            f'<path d="M210 84V124M{(b + 206) // 2 + 14} 84V104" stroke="#000" stroke-opacity=".2" stroke-width="1.6"/><path d="M186 93h16M{(b + 206) // 2 - 8} 93h16" stroke="#fff" stroke-opacity=".5" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M20 100q16-8 34-7l-6 10q-14 4-29 3z" fill="#f4f7fa"/><path d="M{end} 96l10 4v8l-14-2z" fill="#c62b38"/><path d="M18 118h34v9H22z" fill="#111" opacity=".75"/>{wheel(a)}{wheel(b)}')


def defs():
    return ('<defs><linearGradient id="sh" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".34"/><stop offset=".42" stop-color="#fff" stop-opacity=".04"/><stop offset="1" stop-color="#000" stop-opacity=".42"/></linearGradient>'
            '<linearGradient id="gl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5a636d"/><stop offset=".5" stop-color="#1d2126"/><stop offset="1" stop-color="#0d0f12"/></linearGradient>'
            '<linearGradient id="fl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f7f7f7"/><stop offset=".62" stop-color="#e6e6e6"/><stop offset=".63" stop-color="#cfcfcf"/><stop offset="1" stop-color="#ececec"/></linearGradient>'
            '<filter id="bl"><feGaussianBlur stdDeviation="4"/></filter></defs>')


def photo(kind, color, v=0):
    x, y, k = [(30, 95, 1.35), (30, 95, 1.35), (-150, 40, 1.9), (-60, 60, 1.75)][v % 4]
    flip = ' transform="translate(600 0) scale(-1 1)"' if v % 2 else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 450">{defs()}<rect width="600" height="450" fill="url(#fl)"/><g{flip}><g transform="translate({x} {y}) scale({k})">{car(kind, color)}</g></g>'
            '<text x="584" y="434" text-anchor="end" font-family="sans-serif" font-size="17" fill="#000" opacity=".4">тестовое фото</text></svg>')


def moto():
    return (f'<ellipse cx="100" cy="128" rx="92" ry="5" fill="#000" opacity=".28" filter="url(#bl)"/>{wheel(38, 98, 25)}{wheel(162, 98, 25)}'
            '<g fill="none" stroke="#16181b" stroke-width="7" stroke-linecap="round"><path d="M38 98L66 36M162 98L112 84"/></g><path d="M52 52C66 34 84 32 104 42L150 44L172 34L164 54L128 66L118 90L78 92L66 66Z" fill="#c62b38"/><path d="M52 52L66 66 78 92 70 60Z" fill="#7d1a23"/>'
            '<path d="M104 40L150 42 142 50 108 50Z" fill="#16181b"/><path d="M58 34L78 28M60 20L70 42" stroke="#16181b" stroke-width="5" stroke-linecap="round"/><path d="M44 50l12-8 4 14z" fill="#f4f7fa"/><rect x="80" y="74" width="36" height="26" rx="6" fill="#33373c"/>')


def hero():
    def at(x, y, k, s, flip=False):
        return f'<g transform="translate({x + (400 * k if flip else 0)} {y}) scale({-k if flip else k} {k})">{s}</g>'
    truck = ('<rect x="96" y="150" width="330" height="10" fill="#8d9196"/><rect x="96" y="66" width="300" height="7" fill="#8d9196"/><path d="M104 66V156M250 66V156M392 66V156M104 156L250 70M250 156L392 70" stroke="#8d9196" stroke-width="5"/>'
             f'{at(104, 88, .36, car("sedan", "#e9ebed"))}{at(248, 88, .36, car("suv", "#b9bdc2"))}{at(100, 6, .36, car("sedan", "#d7dadd"))}{at(244, 4, .36, car("suv", "#f1f2f3"))}'
             '<path d="M400 168V62Q402 44 420 44H476Q492 46 496 64L504 112V168Z" fill="#f4f5f6"/><path d="M400 168V62Q402 44 420 44H476Q492 46 496 64L504 112V168Z" fill="url(#sh)" opacity=".5"/><path d="M430 62H472L482 104H430Z" fill="url(#gl)"/><rect x="488" y="126" width="16" height="12" fill="#fff6cf"/>'
             + "".join(wheel(x, 172, 19) for x in (150, 200, 330, 450)))
    parts = [at(640, 0, 1.12, truck), at(0, 128, .95, car("suv", "#2b2e33")), at(330, 122, .92, car("minivan", "#f0f1f2")), at(560, 152, .7, car("sedan", "#c9cdd1")), at(780, 190, 1.02, car("suv", "#5b5f65"), True),
             at(20, 268, 1.1, car("sedan", "#1f3566")), at(770, 292, 1.12, car("suv", "#a3202c"), True), at(395, 310, 1.2, car("suv", "#16181b")), at(1130, 372, 1.0, moto())]
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1360 540" role="img">{defs()}{"".join(parts)}</svg>'
