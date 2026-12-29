package surface

import (
	"image"
	"image/color"
	"math"

	"golang.org/x/image/vector"
)

// A look is everything that does not move: the plate with its holes and labels, and the parts that lie
// on it, drawn for one size, one room and one time of day. It is built aside and then swapped in, so
// a change of theme never stops a finger.

type theme struct {
	body, lip, dip, slot, txt, dim, key, key2, hot rgb
	big, bigTxt                                    rgb // the orange key
	sky1, sky2, sun, hill                          rgb
	onSlot                                         rgb // words in a hole
	glow                                           float64
	sunAt, sunSize                                 float64
}

var themes = map[string]theme{
	"day": {hex(0xd8d4cc), hex(0xf1eee8), hex(0xaaa59b), hex(0x8e897f), hex(0x26231f), hex(0x5b564d), hex(0xeae7e1), hex(0xc3beb4), hex(0xd8472b),
		hex(0xd8472b), hex(0xffffff), hex(0x8fc7ee), hex(0xf7e3c0), hex(0xfff3cf), hex(0x5b7d5e), hex(0xffffff), 1, .34, 58},
	"evening": {hex(0x4a3a37), hex(0x6b5753), hex(0x2e2321), hex(0x241a18), hex(0xfbeee6), hex(0xd3bcb1), hex(0x67524d), hex(0x392b28), hex(0xff8a5c),
		hex(0xff8a5c), hex(0x2b100a), hex(0x3f3d6e), hex(0xd98a6e), hex(0xffd0a4), hex(0x33304c), hex(0xf3e6df), 1, .66, 58},
	"night": {hex(0x140b0a), hex(0x2a1815), hex(0x060303), hex(0x0a0504), hex(0xc98672), hex(0x96604f), hex(0x24140f), hex(0x0e0706), hex(0xb4502f),
		hex(0x5e2614), hex(0xf0b49c), hex(0x05060f), hex(0x15162b), hex(0x8d8ba0), hex(0x07070f), hex(0xc98672), .5, .18, 36},
}

func rgba(c rgb) color.RGBA { return color.RGBA{c.r, c.g, c.b, 255} }

type look struct {
	key   string
	w, h  int
	u     float64 // pixels of one unit; the design is 1280 by 800 units
	t     theme
	words *words
	base  *image.RGBA

	head, clock box
	faders      []faderLook
	knob        *knobLook
	blinds      []blindLook
	bolt        *boltLook
	tray        *trayLook
	keys        []keyLook
}

type faderLook struct {
	hit, value, slot box
	mask             *image.Alpha
	cap              [2]*image.RGBA // at rest and held, with the slot's foot at 0
	capH             float64
	marks            []image.Rectangle
}

type knobLook struct {
	at     box
	ring   [8]*image.RGBA
	face   [2]*image.RGBA
	lab    box
	ticks  []path
	cx, cy float64
}

type blindLook struct {
	at          box
	mask        *image.Alpha
	view, slats *image.RGBA
}

type boltLook struct {
	at    box
	mask  *image.Alpha
	grip  *image.RGBA
	gripW float64
}

type trayLook struct {
	at   box
	each []box
	on   []*image.RGBA
}

type keyLook struct {
	hit  box
	area image.Rectangle
	up   *image.RGBA // whole pieces of plate, so a press is one copy
	down *image.RGBA
	led  box
}

func buildLook(w, h int, themeName string, room Room) *look {
	l := &look{w: w, h: h, words: newWords(), base: image.NewRGBA(image.Rect(0, 0, w, h))}
	var ok bool
	if l.t, ok = themes[themeName]; !ok {
		l.t = themes["day"]
	}
	l.u = min(float64(w)/1280, float64(h)/800)
	u, t := l.u, l.t
	for i := 0; i < len(l.base.Pix); i += 4 {
		l.base.Pix[i], l.base.Pix[i+1], l.base.Pix[i+2], l.base.Pix[i+3] = t.body.r, t.body.g, t.body.b, 255
	}
	W, H := float64(w), float64(h)
	left, right := 58*u, W-58*u
	l.head = box{left, 18 * u, right - left, 92 * u}
	l.clock = box{right - 170*u, l.head.y, 170 * u, l.head.h}
	keysY := H - (34+148)*u
	top := l.head.y + l.head.h
	midH := keysY - top - 14*u

	sideX := right
	if room.Knob != nil || len(room.Blinds) > 0 || room.Lock != nil || len(room.Switches) > 0 {
		sideX = right - 430*u
		l.side(room, box{sideX, top, 430 * u, midH})
		sideX -= 44 * u
	}
	l.fades(room, box{left, top, sideX - left, midH})
	l.bottom(room, box{left, keysY, right - left, 136 * u})
	return l
}

func (l *look) hole(b box, r float64) {
	u := l.u
	fill(l.base, b.move(0, 2*u), round(b.move(0, 2*u), r), flat(l.t.lip, 1))
	fill(l.base, b, round(b, r), flat(l.t.slot, 1))
	inset(l.base, b, r, 5*u, 9*u, .4)
}

func (l *look) fades(room Room, at box) {
	u, t := l.u, l.t
	names := []string{"Room"}
	for _, x := range room.Lights {
		names = append(names, x.Name)
	}
	if len(room.Lights) < 2 { // one light is the room
		names = names[len(names)-len(room.Lights):]
	}
	if len(names) == 0 {
		return
	}
	gap, first := 20*u, 0.0
	if len(names) > 6 {
		gap = 12 * u
	}
	if len(names) > 1 {
		first = 14 * u
	}
	share := float64(len(names))
	if first > 0 {
		share += .25
	}
	one := (at.w - gap*float64(len(names)-1) - first) / share
	one = min(one, 150*u)
	x := at.x
	caps := map[int][2]*image.RGBA{}
	for i, name := range names {
		w := one
		if i == 0 && first > 0 {
			w *= 1.25
		}
		x = math.Round(x)
		w = math.Round(w)
		slot := box{x, math.Round(at.y + 48*u), w, math.Round(at.h - 88*u)}
		f := faderLook{hit: box{x - gap/2, at.y, w + gap, at.h}, value: box{x - gap/2, at.y - 4*u, w + gap, 50 * u}, slot: slot, capH: 58 * u}
		l.hole(slot, 20*u)
		f.mask = mask(slot.rect(), round(slot, 20*u))
		run := slot.h - f.capH
		for m := 0; m <= 10; m++ {
			y := int(math.Round(slot.y + f.capH/2 + run*float64(m)/10))
			f.marks = append(f.marks, image.Rect(int(slot.x), y-int(math.Ceil(u)), int(slot.x+slot.w), y+int(u)))
		}
		if _, have := caps[int(w)]; !have {
			caps[int(w)] = [2]*image.RGBA{l.cap(w-10*u, 1, 1), l.cap(w-10*u, 1.08, 1.16)}
		}
		f.cap = caps[int(w)]
		text, size := l.words.fit(name, 24*u, w+gap*.8, false)
		l.words.say(l.base, word{text, size, false, t.txt}, x+w/2, at.y+at.h-14*u, .5, l.base.Rect)
		l.faders = append(l.faders, f)
		x += w + gap
		if i == 0 {
			x += first
		}
	}
}

// cap is a fader's cap round 0, 0.
func (l *look) cap(w, sx, sy float64) *image.RGBA {
	u, t := l.u, l.t
	b := box{-w / 2 * sx, -29 * u * sy, w * sx, 58 * u * sy}
	s := sprite(b.grow(12*u, 8*u, 12*u, 20*u))
	shadow(s, b, 14*u, 7*u, 12*u, .45)
	fill(s, b, round(b, 14*u), grade(b.y, b.y+b.h, []float64{0, .3, 1}, []rgb{t.lip, t.key, t.key2}))
	for i := -2.0; i <= 2; i++ {
		g := box{-w * .31 * sx, math.Round(i*7*u) - u, w * .62 * sx, 2 * u}
		fill(s, g, round(g, 0), flat(rgb{}, .13))
	}
	g := box{-w * .38 * sx, -2 * u, w * .76 * sx, 4 * u}
	fill(s, g, round(g, 2*u), flat(t.hot, 1))
	return s
}

func (l *look) side(room Room, at box) {
	u, t := l.u, l.t
	low := at
	if room.Knob != nil {
		k := &knobLook{}
		l.knob = k
		half := (at.h - 16*u) / 2
		if len(room.Blinds) == 0 && room.Lock == nil && len(room.Switches) == 0 {
			half = at.h
		}
		d := min(218*u, half)
		k.at = box{math.Round(at.x), math.Round(at.y + (half-d)/2), d, d}
		k.cx, k.cy = k.at.mid()
		v := d / 218
		steps := max(room.Knob.Steps, 1)
		for i := 0; i <= steps; i++ {
			a := (-135 + 270*float64(i)/float64(steps) - 90) * math.Pi / 180
			c, s := math.Cos(a), math.Sin(a)
			p := bar(k.cx+95.5*v*c, k.cy+95.5*v*s, k.cx+104.5*v*c, k.cy+104.5*v*s, 6*v)
			k.ticks = append(k.ticks, p)
			fill(l.base, k.at, p, flat(t.dip, 1))
		}
		grip, face := k.at.in(27*v), k.at.in(39*v)
		shadow(l.base, grip, grip.w/2, 10*v, 18*v, .45)
		disc := mask(grip.rect(), round(grip, grip.w/2))
		for n := range k.ring {
			s := sprite(grip)
			paint(s, disc, func(x, y int) (rgb, float64) {
				in := 0.0
				for _, o := range [4][2]float64{{.25, .25}, {.75, .25}, {.25, .75}, {.75, .75}} {
					a := math.Atan2(float64(y)+o[1]-k.cy, float64(x)+o[0]-k.cx)*180/math.Pi - float64(n) + 360
					if math.Mod(a, 8) < 4 {
						in += .25
					}
				}
				return mix(t.lip, t.key2, in), 1
			})
			k.ring[n] = s
		}
		for n, grown := range []float64{0, -4 * v} {
			f := face.in(grown)
			k.face[n] = sprite(f)
			fill(k.face[n], f, round(f, f.w/2), grade(f.y, f.y+f.h, []float64{0, 1}, []rgb{t.lip, t.key2}))
		}
		lx := k.at.x + k.at.w + 24*u
		k.lab = box{lx, k.cy - 44*u, at.x + at.w - lx, 54 * u}
		text, size := l.words.fit(room.Knob.Name, 24*u, k.lab.w, false)
		l.words.say(l.base, word{text, size, false, t.dim}, lx, k.cy+30*u, 0, l.base.Rect)
		low = box{at.x, at.y + half + 16*u, at.w, at.h - half - 16*u}
	}
	if n := len(room.Blinds); n > 0 {
		h := min(low.h, 250*u)
		low.y, low.h = low.y+(low.h-h)/2, h
		w := (low.w - 14*u*float64(n-1)) / float64(n)
		for i := range room.Blinds {
			outer := box{low.x + float64(i)*(w+14*u), low.y, w, h}
			fill(l.base, outer, round(outer, 18*u), flat(t.lip, 1))
			b := outer.in(7 * u)
			b = box{math.Round(b.x), math.Round(b.y), math.Round(b.w), math.Round(b.h)}
			l.blinds = append(l.blinds, l.blind(b))
		}
		return
	}
	type row struct {
		h    float64
		make func(box)
	}
	var rows []row
	if room.Lock != nil {
		rows = append(rows, row{104 * u, func(b box) {
			l.hole(b, 24*u)
			g := box{0, 7 * u, 140 * u, 90 * u}
			s := sprite(g.grow(12*u, 7*u, 12*u, 16*u))
			shadow(s, g, 18*u, 5*u, 12*u, .5)
			fill(s, g, round(g, 18*u), grade(g.y, g.y+g.h, []float64{0, 1}, []rgb{t.lip, t.key2}))
			for i := -3.0; i <= 3; i++ {
				m := box{70*u + math.Round(i*9*u) - 1.5*u, 25 * u, 3 * u, 54 * u}
				fill(s, m, round(m, 0), flat(rgb{}, .13))
			}
			l.bolt = &boltLook{at: b, mask: mask(b.rect(), round(b, 24*u)), grip: s, gripW: 140 * u}
		}})
	}
	if n := len(room.Switches); n > 0 {
		rows = append(rows, row{86 * u, func(b box) {
			l.hole(b, 20*u)
			y := &trayLook{at: b}
			in := b.in(6 * u)
			for i := range n {
				e := box{math.Round(in.x + in.w*float64(i)/float64(n)), in.y, math.Round(in.w / float64(n)), in.h}
				s := sprite(e.grow(0, 0, 0, 6*u))
				copyRect(s, l.base, s.Rect)
				shadow(s, e, 15*u, 4*u, 8*u, .45)
				fill(s, e, round(e, 15*u), grade(e.y, e.y+e.h, []float64{0, 1}, []rgb{t.lip, t.key2}))
				y.each, y.on = append(y.each, e), append(y.on, s)
				text, size := l.words.fit(room.Switches[i].Name, 24*u, e.w-16*u, false)
				cx, cy := e.mid()
				l.words.say(s, word{text, size, false, t.txt}, cx, cy, .5, s.Rect)
				l.words.say(l.base, word{text, size, false, t.onSlot}, cx, cy, .5, l.base.Rect)
			}
			l.tray = y
		}})
	}
	total := -16 * u
	for _, r := range rows {
		total += r.h + 16*u
	}
	y := low.y + (low.h-total)/2
	for _, r := range rows {
		r.make(box{math.Round(low.x), math.Round(y), math.Round(low.w), math.Round(r.h)})
		y += r.h + 16*u
	}
}

func (l *look) blind(b box) blindLook {
	u, t := l.u, l.t
	out := blindLook{at: b, mask: mask(b.rect(), round(b, 12*u)), view: sprite(b), slats: sprite(b)}
	fill(out.view, b, round(b, 0), grade(b.y, b.y+b.h, []float64{0, 1}, []rgb{t.sky1, t.sky2}))
	d := t.sunSize * u
	sun := box{b.x + b.w*.58, b.y + b.h*t.sunAt, d, d}
	fill(out.view, sun, round(sun, d/2), flat(t.sun, 1))
	hill := box{b.x - b.w*.1, b.y + b.h*.74, b.w * 1.2, b.h * .48}
	paint(out.view, mask(b.rect(), ellipse(hill)), flat(t.hill, 1))
	s := out.slats
	fill(s, b, round(b, 0), flat(t.key, 1))
	for y := b.y; y < b.y+b.h; y += 21 * u {
		a, c := box{b.x, y + 15*u, b.w, 3 * u}, box{b.x, y + 18*u, b.w, 3 * u}
		fill(s, a, round(a, 0), flat(t.lip, 1))
		fill(s, c, round(c, 0), flat(t.dip, 1))
	}
	foot := box{b.x, b.y + b.h - 28*u, b.w, 24 * u}
	fill(s, foot, round(foot, 0), grade(foot.y, foot.y+foot.h, []float64{0, 1}, []rgb{t.lip, t.key2}))
	line := box{b.x, b.y + b.h - 4*u, b.w, 4 * u}
	fill(s, line, round(line, 0), flat(t.hot, 1))
	return out
}

func ellipse(b box) path {
	const n = 72
	return func(z *vector.Rasterizer, ox, oy float64) {
		cx, cy := b.mid()
		for i := range n {
			a := 2 * math.Pi * float64(i) / n
			x, y := float32(cx+b.w/2*math.Cos(a)-ox), float32(cy+b.h/2*math.Sin(a)-oy)
			if i == 0 {
				z.MoveTo(x, y)
			} else {
				z.LineTo(x, y)
			}
		}
		z.ClosePath()
	}
}

func (l *look) bottom(room Room, at box) {
	u, t := l.u, l.t
	share := float64(len(room.Scenes))
	n := len(room.Scenes)
	if room.Now != nil {
		share, n = share+1.9, n+1
	}
	if n == 0 {
		return
	}
	one := (at.w - 18*u*float64(n-1)) / share
	x := at.x
	// A key's shadow may spread at the ends of the row; between two keys it stops halfway.
	edge := func(end bool) float64 {
		if end {
			return 28 * u
		}
		return 9 * u
	}
	for i := range n {
		w, big := one, i == len(room.Scenes)
		if big {
			w *= 1.9
		}
		b := box{math.Round(x), at.y, math.Round(w), at.h}
		k := keyLook{hit: b.grow(9*u, 6*u, 9*u, 30*u), area: b.grow(edge(i == 0), 2*u, edge(i == n-1), 32*u).rect().Intersect(l.base.Rect)}
		k.led = box{b.x + b.w/2 - 22*u, b.y + 14*u, 44 * u, 6 * u}
		for down := range 2 {
			s := image.NewRGBA(k.area)
			copyRect(s, l.base, k.area)
			f, foot, dy, soft, much := b, 11*u, 18*u, 20*u, .33
			if down == 1 {
				f, foot, dy, soft = b.move(0, 9*u), 2*u, 4*u, 6*u
			}
			shadow(s, f, 20*u, dy, soft, much)
			under := f.move(0, foot)
			fill(s, under, round(under, 20*u), flat(t.dip, 1))
			c := grade(f.y, f.y+f.h, []float64{0, .12, 1}, []rgb{t.lip, t.key, t.key2})
			if big {
				c = flat(t.big, 1)
			}
			fill(s, f, round(f, 20*u), c)
			cx, cy := f.mid()
			if big {
				text, size := l.words.fit(room.Now.Name, 31*u, b.w-24*u, true)
				if room.Now.Sub == "" {
					l.words.say(s, word{text, size, true, t.bigTxt}, cx, cy, .5, s.Rect)
				} else {
					l.words.say(s, word{text, size, true, t.bigTxt}, cx, cy-15*u, .5, s.Rect)
					text, size = l.words.fit(room.Now.Sub, 22*u, b.w-24*u, false)
					l.words.say(s, word{text, size, false, t.bigTxt}, cx, cy+18*u, .5, s.Rect)
				}
			} else {
				led := k.led.move(0, f.y-b.y)
				fill(s, led, round(led, 3*u), flat(t.dip, 1))
				text, size := l.words.fit(room.Scenes[i].Name, 31*u, b.w-20*u, true)
				l.words.say(s, word{text, size, true, t.txt}, cx, cy+3*u, .5, s.Rect)
			}
			if down == 1 {
				k.down = s
			} else {
				k.up = s
			}
		}
		l.keys = append(l.keys, k)
		x += w + 18*u
	}
}
