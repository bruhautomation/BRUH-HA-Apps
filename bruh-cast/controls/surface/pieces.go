package surface

import (
	"image"
	"math"
	"slices"
	"strconv"
	"strings"
)

// Pieces a room with several pages is made of: the row of tabs, a key's countdown, words over more than
// one line, light colors, and parts that are there only while something is so.

// --------------------------------------------------------------- sometimes

// sometimes makes the parts added since had come and go: under is the plate as it was without them.
func (l *look) sometimes(w *When, had int, under *image.RGBA) {
	r := under.Rect
	with := image.NewRGBA(r)
	copyRect(with, l.base, r)
	copyRect(l.base, under, r)
	of := &sometime{still: still{r}, when: w, with: with, parts: slices.Clone(l.parts[had:])}
	for _, p := range of.parts {
		of.r = of.r.Union(p.area())
	}
	of.bare = slices.Equal(with.Pix, under.Pix)
	l.parts = append(l.parts[:had], of)
}

type sometime struct {
	still
	when  *When
	with  *image.RGBA // the plate where they are
	bare  bool        // and that is as it was
	parts []part
}

func (p *sometime) is(s *Surface) bool {
	for _, id := range p.when.Of {
		if c := s.byID[id]; c != nil && c.v > 0 && !c.gone {
			return !p.when.Off
		}
	}
	return p.when.Off
}

func (p *sometime) step(s *Surface, dt float64) (more bool) {
	for _, q := range p.parts {
		more = q.step(s, dt) || more
	}
	return more
}

func (p *sometime) looks(s *Surface) string {
	if !p.is(s) {
		return ""
	}
	out := "is"
	for _, q := range p.parts {
		out += "\x00" + q.looks(s)
	}
	return out
}

func (p *sometime) draw(s *Surface, on *image.RGBA) {
	if !p.is(s) {
		return
	}
	if !p.bare {
		copyRect(on, p.with, on.Rect)
	}
	for _, q := range p.parts {
		if q.area().Overlaps(on.Rect) {
			q.draw(s, on)
		}
	}
}

func (p *sometime) grab(s *Surface, x, y float64) *finger {
	if p.is(s) {
		for i := len(p.parts) - 1; i >= 0; i-- {
			if f := p.parts[i].grab(s, x, y); f != nil {
				return f
			}
		}
	}
	return nil
}

// ------------------------------------------------------------------- words

type run struct {
	text  string
	heavy bool
	tight bool // no space before it, as a comma after a bold word
}

// wrap breaks words into at most so many lines, smaller first and shorter last. **Two stars** are bold.
func (w *words) wrap(text string, size, wide float64, most int, heavy bool) ([][]run, float64) {
	if text == "" {
		return nil, size
	}
	var all []run // word by word
	open := true  // a space may come next
	for i, piece := range strings.Split(text, "**") {
		if piece == "" {
			continue
		}
		open = open || strings.TrimLeft(piece, " ") != piece
		for _, one := range strings.Fields(piece) {
			all = append(all, run{one, heavy || i%2 == 1, !open})
			open = true
		}
		open = strings.TrimRight(piece, " ") != piece
	}
	try := func(size float64) (lines [][]run) {
		space, x := w.width(" ", size, false), 0.0
		for _, r := range all {
			d := w.width(r.text, size, r.heavy)
			if len(lines) == 0 || x+space+d > wide && x > 0 && !r.tight {
				lines, x = append(lines, nil), 0
			}
			last := &lines[len(lines)-1]
			if n := len(*last); n > 0 {
				if r.tight {
					*last = append(*last, r)
				} else if x += space; (*last)[n-1].heavy == r.heavy {
					(*last)[n-1].text += " " + r.text
				} else {
					*last = append(*last, r)
				}
			} else {
				*last = append(*last, r)
			}
			x += d
		}
		return lines
	}
	least := size * .72
	for {
		lines := try(size)
		if len(lines) <= most {
			return lines, size
		}
		if size*.95 < least {
			lines = lines[:most]
			end := &lines[most-1][len(lines[most-1])-1]
			cut, _ := w.fit(end.text+"……", size, w.width(end.text, size, end.heavy), end.heavy)
			end.text = cut
			return lines, size
		}
		size *= .95
	}
}

// lay puts one line down; y is the middle of its capitals.
func (w *words) lay(on *image.RGBA, line []run, x, y, at, size float64, c rgb, clip image.Rectangle) {
	space, all := w.width(" ", size, false), 0.0
	for i, r := range line {
		if i > 0 && !r.tight {
			all += space
		}
		all += w.width(r.text, size, r.heavy)
	}
	x -= all * at
	for i, r := range line {
		if i > 0 && !r.tight {
			x += space
		}
		w.say(on, word{r.text, size, r.heavy, c}, x, y, 0, clip)
		x += w.width(r.text, size, r.heavy)
	}
}

func (w *words) block(on *image.RGBA, text string, size float64, b box, most int, at float64, c rgb, heavy bool) {
	lines, size := w.wrap(text, size, b.w, most, heavy)
	high := size * 1.32
	y := b.y + b.h/2 - high*float64(len(lines)-1)/2
	for i, line := range lines {
		w.lay(on, line, b.x+b.w*at, y+high*float64(i), at, size, c, on.Rect)
	}
}

// ------------------------------------------------------------- small pieces

// face is a key: its foot, its shadow and its top.
func (l *look) face(s *image.RGBA, b box, r float64, down bool) box {
	u, t := l.u, l.t
	f, foot, dy, soft := b, 9*u, 14*u, 16*u
	if down {
		f, foot, dy, soft = b.move(0, 7*u), 2*u, 4*u, 6*u
	}
	shadow(s, f, r, dy, soft, .33)
	fill(s, f.move(0, foot), round(f.move(0, foot), r), flat(t.dip, 1))
	fill(s, f, round(f, r), grade(f.y, f.y+f.h, []float64{0, .12, 1}, []rgb{t.lip, t.key, t.key2}))
	return f
}

// tile is a flat piece to tap, with an edge when it is the one that is picked.
func (l *look) tile(on *image.RGBA, b box, r float64, picked bool) {
	u, t := l.u, l.t
	if picked {
		fill(on, b, round(b, r), flat(t.hot, 1))
		fill(on, b.in(3*u), round(b.in(3*u), r-3*u), flat(t.slot, 1))
		return
	}
	fill(on, b, round(b, r), flat(t.key2, 1))
}

// tapped is a finger on something that only takes a tap.
func (s *Surface) tapped(do func()) *finger {
	s.Click(1)
	return &finger{tap: do, up: func() { s.Click(.35) }}
}

func (s *Surface) alight(id string) bool {
	c := s.byID[id]
	return c != nil && c.v > 0 && !c.gone
}

// match brings lights to the level of those that are on.
func (s *Surface) match(ids []string) {
	sum, n := 0.0, 0.0
	for _, id := range ids {
		if s.alight(id) {
			sum, n = sum+s.byID[id].v, n+1
		}
	}
	for _, id := range ids {
		if c := s.byID[id]; c != nil && n > 0 {
			s.set(c, math.Round(sum/n))
		}
	}
}

// ---------------------------------------------------------- tabs and "more"

// tab is a key that turns to a page, with a sign over its name.
type tab struct {
	still
	e        Elem
	b        box
	up, down *image.RGBA
	sign     []stroke
}

func (l *look) addTab(e Elem, b box) {
	u, t := l.u, l.t
	p := &tab{e: e, b: b, sign: readPath(e.Path)}
	p.r = b.grow(16*u, 4*u, 16*u, 26*u).rect().Intersect(l.base.Rect)
	name := func(s *image.RGBA, f box, c rgb) {
		text, size := l.words.fit(e.Name, 25*u, f.w-12*u, true)
		l.words.say(s, word{text, size, true, c}, f.x+f.w/2, f.y+f.h-26*u, .5, s.Rect)
	}
	if e.Here {
		p.b = b.move(0, 7*u)
		l.hole(p.b, 18*u)
		name(l.base, p.b, t.txt)
	} else {
		p.up, p.down = image.NewRGBA(p.r), image.NewRGBA(p.r)
		name(p.up, l.face(p.up, b, 18*u, false), t.txt)
		name(p.down, l.face(p.down, b, 18*u, true), t.txt)
	}
	l.add(p)
}

func (p *tab) color(s *Surface) rgb {
	for _, t := range p.e.Tones {
		if s.alight(t[0]) {
			return s.look.t.color(t[1], s.look.t.hot)
		}
	}
	if p.e.Here {
		return s.look.t.hot
	}
	return s.look.t.dim
}

func (p *tab) looks(s *Surface) string {
	return looks(s.down == part(p), p.color(s), s.filled(p.e.Text, nil, p.e.Name))
}

func (p *tab) draw(s *Surface, on *image.RGBA) {
	l, u, f := s.look, s.look.u, p.b
	if !p.e.Here {
		of := p.up
		if s.down == part(p) {
			of, f = p.down, f.move(0, 7*u)
		}
		blit(on, of, 0, 0, p.r)
	}
	cx, cy := f.x+f.w/2, f.y+32*u
	if text := s.filled(p.e.Text, nil, p.e.Name); text != "" {
		text, size := l.words.fit(text, 35*u, f.w-10*u, true)
		l.words.say(on, word{text, size, true, p.color(s)}, cx, cy, .5, p.r)
		return
	}
	b := box{cx - 19*u, cy - 19*u, 38 * u, 38 * u}
	fill(on, b, drawn(p.sign, b, max(p.e.View, 1)), flat(p.color(s), 1))
}

func (p *tab) grab(s *Surface, x, y float64) *finger {
	if !p.b.grow(5*s.look.u, 6*s.look.u, 5*s.look.u, 20*s.look.u).has(x, y) {
		return nil
	}
	f := s.tapped(func() { s.press(p.e) })
	s.down = p
	up := f.up
	f.up = func() { up(); s.down = nil }
	return f
}

// more is a fader's name that opens a page.
type more struct {
	still
	e Elem
	b box
}

func (l *look) addMore(e Elem, b box) {
	u, t := l.u, l.t
	text, size := l.words.fit(e.Name, 24*u, b.w-34*u, false)
	w := l.words.width(text, size, false)
	fill(l.base, b, round(b, 14*u), flat(t.key, 1))
	x, y := b.x+(b.w-w-20*u)/2, b.y+b.h/2
	l.words.say(l.base, word{text, size, false, t.txt}, x, y, 0, l.base.Rect)
	x += w + 9*u
	a := box{x, y - 8*u, 11 * u, 16 * u}
	fill(l.base, a, func(z pen, ox, oy float64) {
		z.MoveTo(float32(a.x-ox), float32(a.y-oy))
		z.LineTo(float32(a.x+a.w-ox), float32(y-oy))
		z.LineTo(float32(a.x-ox), float32(a.y+a.h-oy))
		z.ClosePath()
	}, flat(t.dim, 1))
	l.add(&more{still{b.rect()}, Elem{Page: e.Page}, b})
}

func (p *more) looks(*Surface) string      { return "" }
func (p *more) draw(*Surface, *image.RGBA) {}
func (p *more) grab(s *Surface, x, y float64) *finger {
	if !p.b.grow(4*s.look.u, 10*s.look.u, 4*s.look.u, 14*s.look.u).has(x, y) {
		return nil
	}
	return s.tapped(func() { s.press(p.e) })
}

// ------------------------------------------------------------ light colors

// lamp is what a light looks like at w, by its own range where that is known.
func (c *control) lamp(w float64) rgb {
	if low, high := c.Kelvin[0], c.Kelvin[1]; high > low {
		return glow(high - w*(high-low))
	}
	return lamp(w)
}

// glow is a color temperature as somebody sees it on a wall.
func glow(k float64) rgb {
	at := []struct {
		k float64
		c rgb
	}{{1800, rgb{255, 138, 48}}, {2200, rgb{255, 160, 72}}, {2700, rgb{255, 198, 130}}, {4000, rgb{255, 230, 188}}, {6000, rgb{214, 232, 255}}}
	if k <= at[0].k {
		return at[0].c
	}
	for i := 1; i < len(at); i++ {
		if k <= at[i].k {
			return mix(at[i-1].c, at[i].c, (k-at[i-1].k)/(at[i].k-at[i-1].k))
		}
	}
	return at[len(at)-1].c
}

type tones struct {
	still
	e    Elem
	each []box
}

func (l *look) addTones(e Elem, b box) {
	u, n := l.u, len(e.List)
	cols := max(e.Cols, 1)
	rows, gap := (n+cols-1)/cols, 12*u
	p := &tones{still: still{b.rect()}, e: e}
	w, h := (b.w-gap*float64(cols-1))/float64(cols), (b.h-gap*float64(rows-1))/float64(rows)
	for i := range n {
		p.each = append(p.each, box{b.x + float64(i%cols)*(w+gap), b.y + float64(i/cols)*(h+gap), w, h})
	}
	l.add(p)
}

// picked is the color every light that is on has, or -1. With none on it is the one they come on in.
func (p *tones) picked(s *Surface) int {
	for i, row := range p.e.List {
		all, some := true, false
		for _, on := range []bool{true, false} {
			for _, id := range p.e.Of {
				if c := s.byID[id]; c != nil && c.Warm && !c.gone && (c.v > 0) == on && c.Kelvin[1] > c.Kelvin[0] {
					some = true
					have := c.Kelvin[1] - c.w*(c.Kelvin[1]-c.Kelvin[0])
					all = all && math.Abs(have-row.Kelvin) < row.Kelvin*.07
				}
			}
			if some {
				break
			}
		}
		if all && some {
			return i
		}
	}
	return -1
}

func (p *tones) looks(s *Surface) string { return looks(p.picked(s)) }

func (p *tones) draw(s *Surface, on *image.RGBA) {
	l, u, t, is := s.look, s.look.u, s.look.t, p.picked(s)
	for i, b := range p.each {
		row := p.e.List[i]
		l.tile(on, b, 18*u, i == is)
		if b.w > b.h*1.35 { // the dot beside its name, or over it
			text, size := l.words.fit(row.Name, 25*u, b.w-76*u, true)
			w := max(l.words.width(text, size, true), 58*u)
			x := b.x + (b.w-w-52*u)/2
			d := box{x, b.y + b.h/2 - 20*u, 40 * u, 40 * u}
			fill(on, d, round(d, 20*u), flat(glow(row.Kelvin), 1))
			l.words.say(on, word{text, size, true, t.txt}, x+52*u, b.y+b.h/2-11*u, 0, p.r)
			l.words.say(on, word{strconv.Itoa(int(row.Kelvin)) + " K", 19 * u, false, t.dim}, x+52*u, b.y+b.h/2+15*u, 0, p.r)
			continue
		}
		d := box{b.x + b.w/2 - 17*u, b.y + b.h/2 - 31*u, 34 * u, 34 * u}
		fill(on, d, round(d, 17*u), flat(glow(row.Kelvin), 1))
		text, size := l.words.fit(row.Name, 24*u, b.w-10*u, true)
		l.words.say(on, word{text, size, true, t.txt}, b.x+b.w/2, b.y+b.h/2+24*u, .5, p.r)
	}
}

func (p *tones) grab(s *Surface, x, y float64) *finger {
	for i, b := range p.each {
		if !b.grow(5*s.look.u, 5*s.look.u, 5*s.look.u, 5*s.look.u).has(x, y) {
			continue
		}
		return s.tapped(func() {
			some := false
			for _, id := range p.e.Of {
				if c := s.byID[id]; c != nil && c.Warm && c.v > 0 && !c.gone && c.Kelvin[1] > c.Kelvin[0] {
					some = true
					s.setWarmth(c, min(max((c.Kelvin[1]-p.e.List[i].Kelvin)/(c.Kelvin[1]-c.Kelvin[0]), 0), 1))
				}
			}
			if !some {
				s.Say("Turn a light on first")
			}
		})
	}
	return nil
}

// --------------------------------------------------------------- countdown

// count is a key that was pressed and has not done anything yet.
type count struct {
	e    Elem
	till float64
	done bool
}

const doneFor = 8 // seconds the sheet stays after

// sheet is what a key that counts down lays over its page meanwhile.
type sheet struct {
	still
	e         Elem
	b         box
	stop, go_ box
}

func (l *look) addSheet(e Elem) {
	b := l.box(Elem{At: [4]Num{num(e.Over[0]), num(e.Over[1]), num(e.Over[2]), num(e.Over[3])}})
	in := b.in(22 * l.u)
	w := in.w * .42
	r := box{in.x + in.w - w, in.y, w, in.h}
	l.add(&sheet{still{b.grow(0, 0, 0, 14*l.u).rect().Intersect(l.base.Rect)}, e, b,
		box{r.x, r.y, r.w, r.h*.58 - 10*l.u}, box{r.x, r.y + r.h*.58 + 10*l.u, r.w, r.h * .42 * .86}})
}

func (p *sheet) is(s *Surface) bool { return s.count != nil && s.count.e.Press == p.e.Press }

func (p *sheet) step(s *Surface, _ float64) bool {
	if !p.is(s) {
		return false
	}
	c := s.count
	switch {
	case !c.done && s.now >= c.till:
		s.start()
	case c.done && s.now >= c.till:
		s.count = nil
	}
	return true
}

// start does what a key counted down to.
func (s *Surface) start() {
	c := s.count
	c.done, c.till = true, s.now+doneFor
	s.Click(1)
	s.press(c.e)
}

func (p *sheet) state(s *Surface) (int, bool, bool) {
	if !p.is(s) {
		return -1, false, false
	}
	return int(math.Ceil(s.count.till - s.now)), s.count.done, s.down == part(p)
}

func (p *sheet) looks(s *Surface) string {
	left, done, down := p.state(s)
	if done {
		left = 0
	}
	return looks(left, done, down)
}

func (p *sheet) draw(s *Surface, on *image.RGBA) {
	left, done, _ := p.state(s)
	if left < 0 {
		return
	}
	l, u, t := s.look, s.look.u, s.look.t
	fill(on, box{p.b.x, p.b.y, p.b.w, p.b.h + 14*u}, round(box{p.b.x, p.b.y, p.b.w, p.b.h + 14*u}, 0), flat(t.body, 1))
	fill(on, p.b, round(p.b, 24*u), flat(t.slot, 1))
	title := p.e.Name + " in " + strconv.Itoa(max(left, 1))
	if done {
		title = p.e.Name + " started"
	}
	x, y := p.b.x+36*u, p.b.y+58*u
	l.words.say(on, word{title, 50 * u, true, t.txt}, x, y, 0, p.r)
	high := min(40*u, (p.b.h-120*u)/float64(max(len(p.e.Does), 1)))
	for i, does := range p.e.Does {
		text, size := l.words.fit(does, 27*u, p.stop.x-x-50*u, false)
		at := y + 58*u + float64(i)*high
		d := box{x, at - 6*u, 12 * u, 12 * u}
		c := t.key
		if done {
			c = t.hot
		}
		fill(on, d, round(d, 6*u), flat(c, 1))
		l.words.say(on, word{text, size, false, t.txt}, x+30*u, at, 0, p.r)
	}
	button := func(b box, name string) {
		f := l.face(on, b, 20*u, false)
		l.words.say(on, word{name, 38 * u, true, t.txt}, f.x+f.w/2, f.y+f.h/2, .5, p.r)
	}
	if done {
		button(p.stop, "Close")
		return
	}
	button(p.stop, "Cancel")
	button(p.go_, "Start now")
}

func (p *sheet) grab(s *Surface, x, y float64) *finger {
	if !p.is(s) {
		return nil
	}
	c := s.count
	switch {
	case p.stop.has(x, y):
		return s.tapped(func() {
			if s.count == c {
				s.count = nil
			}
		})
	case p.go_.has(x, y) && !c.done:
		return s.tapped(func() {
			if s.count == c && !c.done {
				s.start()
			}
		})
	case p.b.has(x, y):
		return &finger{} // nothing under it hears of this finger
	}
	return nil
}
