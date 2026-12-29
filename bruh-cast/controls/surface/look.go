package surface

import (
	"image"
	"image/color"
	"strconv"
	"strings"
)

// A look is one page as it is drawn: the plate with what does not move, and the parts that lie on it,
// made for one size, one room and one time of day. It is built aside and then swapped in, so a change
// of theme never stops a finger.

type theme struct {
	body, lip, dip, slot, txt, dim, key, key2, hot rgb
	big, bigTxt                                    rgb // the main key
	sky1, sky2, sun, hill                          rgb
	onSlot                                         rgb // words in a hole
	glow                                           float64
	sunAt, sunSize                                 float64
	cap, heat, cool, good, bad                     rgb // a fader's line, and what a color says
}

var themes = map[string]theme{
	"day": {hex(0xd8d4cc), hex(0xf1eee8), hex(0xaaa59b), hex(0x8e897f), hex(0x26231f), hex(0x5b564d), hex(0xeae7e1), hex(0xc3beb4), hex(0xd8472b),
		hex(0xd8472b), hex(0xffffff), hex(0x8fc7ee), hex(0xf7e3c0), hex(0xfff3cf), hex(0x5b7d5e), hex(0xffffff), 1, .34, 58,
		hex(0xd8472b), hex(0xb4531a), hex(0x2b6cb0), hex(0x1f7a6c), hex(0xb3261e)},
	"evening": {hex(0x4a3a37), hex(0x6b5753), hex(0x2e2321), hex(0x241a18), hex(0xfbeee6), hex(0xd3bcb1), hex(0x67524d), hex(0x392b28), hex(0xff8a5c),
		hex(0xff8a5c), hex(0x2b100a), hex(0x3f3d6e), hex(0xd98a6e), hex(0xffd0a4), hex(0x33304c), hex(0xf3e6df), 1, .66, 58,
		hex(0xff8a5c), hex(0xffb067), hex(0x9cc2f5), hex(0x72cfc6), hex(0xf28b78)},
	"night": {hex(0x140b0a), hex(0x2a1815), hex(0x060303), hex(0x0a0504), hex(0xc98672), hex(0x96604f), hex(0x24140f), hex(0x0e0706), hex(0xb4502f),
		hex(0x5e2614), hex(0xf0b49c), hex(0x05060f), hex(0x15162b), hex(0x8d8ba0), hex(0x07070f), hex(0xc98672), .5, .18, 36,
		hex(0xb4502f), hex(0xc9824a), hex(0x7f8fb5), hex(0x5f9c94), hex(0xc4604c)},
	// Medium and dark are Morph's own.
	"medium": {hex(0x2a2d31), hex(0x4d535a), hex(0x1b1d20), hex(0x1e2124), hex(0xf1f2f3), hex(0xb8bfc8), hex(0x41464d), hex(0x34383d), hex(0xa9b4f2),
		hex(0xa9b4f2), hex(0x15120d), hex(0x2f3f5c), hex(0x7f8cb8), hex(0xdfe3f5), hex(0x1a1f30), hex(0xf1f2f3), 1, .2, 40,
		hex(0xf5c27f), hex(0xf5c27f), hex(0xa7c8f2), hex(0x72cfc6), hex(0xf29c8c)},
	"dark": {hex(0x0a0c0e), hex(0x2b3036), hex(0x000000), hex(0x040506), hex(0xedeff1), hex(0xa0a9b3), hex(0x20242a), hex(0x15181b), hex(0x9daaf5),
		hex(0x9daaf5), hex(0x15120d), hex(0x0b1220), hex(0x26304d), hex(0xdfe3f5), hex(0x05070d), hex(0xedeff1), .8, .2, 40,
		hex(0xf4b969), hex(0xf4b969), hex(0x9cc2f5), hex(0x63ccc2), hex(0xf2907f)},
}

// named is the theme's colors by the names a layout file calls them (layout.py has the same list).
func (t *theme) named(name string) *rgb {
	switch name {
	case "plate":
		return &t.body
	case "light_edge":
		return &t.lip
	case "dark_edge":
		return &t.dip
	case "hole":
		return &t.slot
	case "text":
		return &t.txt
	case "quiet":
		return &t.dim
	case "key":
		return &t.key
	case "key_low":
		return &t.key2
	case "accent":
		return &t.hot
	case "main":
		return &t.big
	case "main_text":
		return &t.bigTxt
	case "hole_text":
		return &t.onSlot
	case "cap":
		return &t.cap
	case "heat":
		return &t.heat
	case "cool":
		return &t.cool
	case "good":
		return &t.good
	case "bad":
		return &t.bad
	}
	return nil
}

func (t *theme) color(name string, other rgb) rgb {
	if c := t.named(name); c != nil {
		return *c
	}
	if n, err := strconv.ParseUint(strings.TrimPrefix(name, "#"), 16, 32); err == nil && len(name) == 7 {
		return hex(uint32(n))
	}
	return other
}

func rgba(c rgb) color.RGBA { return color.RGBA{c.r, c.g, c.b, 255} }

// part is something on a page that can look different from one moment to the next.
type part interface {
	area() image.Rectangle                 // all it may draw on
	step(s *Surface, dt float64) bool      // whether it is still moving
	looks(s *Surface) string               // the same words for the same pixels
	draw(s *Surface, on *image.RGBA)       // onto a piece of the canvas that the plate was just laid on
	grab(s *Surface, x, y float64) *finger // nil when it is not there, or takes no finger
}

type look struct {
	key    string
	page   int
	w, h   int
	u      float64 // pixels of one unit; the design is 1280 by 800 units
	t      theme
	words  *words
	base   *image.RGBA
	parts  []part
	header bool // notes have somewhere to go
}

func (l *look) box(e Elem) box {
	kx, ky := float64(l.w)/1280, float64(l.h)/800
	return box{e.At[0].a * kx, e.At[1].a * ky, e.At[2].a * kx, e.At[3].a * ky}
}

func (l *look) add(p part) { l.parts = append(l.parts, p) }

func buildLook(w, h int, room Room, page int) *look {
	l := &look{w: w, h: h, page: page, words: newWords(), base: image.NewRGBA(image.Rect(0, 0, w, h))}
	var ok bool
	if l.t, ok = themes[room.Theme]; !ok {
		l.t = themes["day"]
	}
	for name, c := range room.Colors {
		if to := l.t.named(name); to != nil {
			*to = l.t.color(c, *to)
		}
	}
	l.u = min(float64(w)/1280, float64(h)/800)
	for i := 0; i < len(l.base.Pix); i += 4 {
		l.base.Pix[i], l.base.Pix[i+1], l.base.Pix[i+2], l.base.Pix[i+3] = l.t.body.r, l.t.body.g, l.t.body.b, 255
	}
	if page >= len(room.Pages) {
		l.addHeader(Elem{}, l.box(Elem{At: [4]Num{num(58), num(18), num(1164), num(92)}}))
		l.add(&trouble{at: box{58 * l.u, 110 * l.u, float64(w) - 116*l.u, 500 * l.u}})
		return l
	}
	things := map[string]Item{}
	for _, it := range room.Things {
		things[it.ID] = it
	}
	for i, e := range room.Pages[page].Parts {
		at := l.box(e)
		// Two parts of one kind on one thing glide each for themselves.
		id := strconv.Itoa(page) + "/" + strconv.Itoa(i) + "/" + e.Kind + "/" + strings.Join(e.Of, ",")
		had, under := len(l.parts), (*image.RGBA)(nil)
		if e.When != nil {
			under = image.NewRGBA(at.grow(30*l.u, 30*l.u, 30*l.u, 30*l.u).rect().Intersect(l.base.Rect))
			copyRect(under, l.base, under.Rect)
		}
		switch e.Kind {
		case "header":
			l.addHeader(e, at)
		case "fader":
			l.addFader(e, id, at)
		case "dial":
			l.addDial(e, id, at, things)
		case "blind":
			l.addBlind(e, id, at)
		case "slide":
			l.addSlide(e, id, at)
		case "switches":
			l.addSwitches(e, at, things)
		case "key":
			l.addKey(e, at)
		case "control":
			l.addControl(e, id, at)
		case "tab":
			l.addTab(e, at)
		case "whites":
			l.addTones(e, at)
		case "thermostats":
			l.addThermostats(e, at)
		case "chart":
			l.addChart(e, at)
		case "cameras":
			l.addCameras(e, at)
		default:
			l.addShape(e, id)
		}
		if e.When != nil {
			l.sometimes(e.When, had, under)
		}
	}
	for _, e := range room.Pages[page].Parts { // what may cover the rest lies on top of it
		switch {
		case e.Wait > 0:
			l.addSheet(e)
		case e.Kind == "cameras":
			l.addWide(e)
		}
	}
	if !l.header {
		l.add(&note{at: box{float64(w)/2 - 380*l.u, 12 * l.u, 760 * l.u, 56 * l.u}})
	}
	return l
}

// still is a part that never moves by itself and takes no finger; others build on it.
type still struct{ r image.Rectangle }

func (p still) area() image.Rectangle                 { return p.r }
func (still) step(*Surface, float64) bool             { return false }
func (still) grab(*Surface, float64, float64) *finger { return nil }

// ------------------------------------------------------------------- words

type header struct {
	still
	e         Elem
	at, clock box
}

func (l *look) addHeader(e Elem, at box) {
	l.header = true
	wide := 170 * l.u
	if e.Date {
		wide = 235 * l.u
	}
	l.add(&header{still{at.rect()}, e, at, box{at.x + at.w - wide, at.y, wide, at.h}})
}

func (p *header) looks(s *Surface) string {
	return looks(s.room.Name, s.status(), s.clock, s.half, s.date, s.trouble != "", s.now < s.noteTill)
}

func (p *header) draw(s *Surface, on *image.RGBA) {
	l, u, t := s.look, s.look.u, s.look.t
	x, y := p.at.x, p.at.y+p.at.h/2
	title := p.e.Name
	if title == "" {
		title = s.room.Name
	}
	name, size := l.words.fit(title, 46*u, p.at.w*.55, true)
	l.words.say(on, word{name, size, true, t.txt}, x, y, 0, p.r)
	x += l.words.width(name, size, true) + 26*u
	color := t.dim
	if s.trouble != "" || s.now < s.noteTill {
		color = t.hot
	}
	if p.e.Date {
		clock := word{strings.TrimSpace(s.clock + " " + s.half), 46 * u, true, t.txt}
		l.words.say(on, clock, p.clock.x+p.clock.w, y, 1, p.r)
		end := p.clock.x + p.clock.w - l.words.width(clock.text, clock.size, true) - 20*u
		text := s.date
		if color == t.hot {
			text = s.status()
		}
		text, size := l.words.fit(text, 27*u, end-x, false)
		l.words.say(on, word{text, size, false, color}, end, y+3*u, 1, p.r)
		return
	}
	text, size := l.words.fit(s.status(), 26*u, p.clock.x-x-10*u, false)
	l.words.say(on, word{text, size, false, color}, x, y+3*u, 0, p.r)
	l.words.say(on, word{s.clock, 46 * u, false, t.txt}, p.clock.x+p.clock.w, y, 1, p.r)
}

// trouble is why there is nothing to touch, in the middle of the glass.
type trouble struct {
	still
	at box
}

func (p *trouble) area() image.Rectangle   { return p.at.rect() }
func (p *trouble) looks(s *Surface) string { return s.trouble }
func (p *trouble) draw(s *Surface, on *image.RGBA) {
	l := s.look
	text, size := l.words.fit(s.trouble, 40*l.u, p.at.w, true)
	l.words.say(on, word{text, size, true, l.t.txt}, p.at.x+p.at.w/2, p.at.y+p.at.h/2-40*l.u, .5, p.at.rect())
}

// note is what went wrong, over a page whose layout has no header to say it in.
type note struct {
	still
	at box
}

func (p *note) area() image.Rectangle { return p.at.rect() }

func (p *note) looks(s *Surface) string {
	if s.now < s.noteTill {
		return s.note
	}
	return s.trouble
}

func (p *note) draw(s *Surface, on *image.RGBA) {
	l, text := s.look, p.looks(s)
	if text == "" {
		return
	}
	text, size := l.words.fit(text, 26*l.u, p.at.w-60*l.u, false)
	w := l.words.width(text, size, false) + 44*l.u
	b := box{p.at.x + (p.at.w-w)/2, p.at.y, w, p.at.h}
	fill(on, b, round(b, 14*l.u), flat(l.t.hot, 1))
	l.words.say(on, word{text, size, false, l.t.body}, p.at.x+p.at.w/2, p.at.y+p.at.h/2, .5, p.at.rect())
}
