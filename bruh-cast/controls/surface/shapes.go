package surface

import (
	"image"
	"math"
	"strconv"
)

// Shapes, and the controls that are made of them. Any number of a shape may have two ends, and then it
// goes from one to the other with the thing it shows: a bar that grows, a hand that turns, a lamp that
// warms. A shape that never changes is drawn on the plate once.

type shape struct {
	e       Elem
	id      string
	frame   box     // what its numbers are in, on the glass
	kx, ky  float64 // pixels to one of its units
	k       float64 // the same for what has no direction
	cx, cy  float64 // what it turns about
	path    []stroke
	sprite  *image.RGBA // what is slow to draw, kept for as long as only its place changes
	made    string
	r       image.Rectangle
	of      string
	overall bool // it is a page's, not a control's
}

// alive says whether it can look different from one moment to the next.
func (sh *shape) alive() bool {
	e := &sh.e
	for _, n := range []Num{e.At[0], e.At[1], e.At[2], e.At[3], e.Round, e.Wide, e.From, e.To, e.Turn, e.Spin, e.Type} {
		if n.live {
			return true
		}
	}
	if e.Alpha != nil && e.Alpha.live || e.Color.a != e.Color.b || e.Show != "" && e.Show != "always" {
		return true
	}
	for _, c := range e.Text {
		if c == '{' {
			return true
		}
	}
	return false
}

func (sh *shape) box(v float64) box {
	e := &sh.e
	x, y := sh.frame.x+e.At[0].at(v)*sh.kx, sh.frame.y+e.At[1].at(v)*sh.ky
	if e.Kind == "line" {
		return box{x, y, sh.frame.x + e.At[2].at(v)*sh.kx, sh.frame.y + e.At[3].at(v)*sh.ky}
	}
	return box{x, y, max(e.At[2].at(v)*sh.kx, 0), max(e.At[3].at(v)*sh.ky, 0)}
}

// reach is all the glass it may ever draw on.
func (sh *shape) reach() image.Rectangle {
	var all image.Rectangle
	for i := 0.0; i <= 1; i++ {
		b := sh.box(i)
		pad := 4 * sh.k
		if sh.e.Look == "raised" {
			pad = 26 * sh.k
		}
		if sh.e.Kind == "line" {
			pad += max(sh.e.Wide.a, sh.e.Wide.b) * sh.k
			b = box{min(b.x, b.w), min(b.y, b.h), math.Abs(b.w - b.x), math.Abs(b.h - b.y)}
		}
		if sh.e.Spin.live || sh.e.Spin.a != 0 {
			far := math.Hypot(b.w, b.h) / 2
			x, y := b.mid()
			b = box{x - far, y - far, 2 * far, 2 * far}
		}
		if sh.e.Turn.live || sh.e.Turn.a != 0 {
			far := 0.0
			for _, p := range [4][2]float64{{b.x, b.y}, {b.x + b.w, b.y}, {b.x, b.y + b.h}, {b.x + b.w, b.y + b.h}} {
				far = max(far, math.Hypot(p[0]-sh.cx, p[1]-sh.cy))
			}
			b = box{sh.cx - far, sh.cy - far, 2 * far, 2 * far}
		}
		all = all.Union(b.grow(pad, pad, pad, pad).rect())
	}
	return all
}

func (l *look) shape(e Elem, frame box, kx, ky, cx, cy float64) *shape {
	sh := &shape{e: e, frame: frame, kx: kx, ky: ky, k: min(kx, ky), cx: cx, cy: cy}
	if e.Path != "" {
		sh.path = readPath(e.Path)
	}
	sh.r = sh.reach()
	return sh
}

func (l *look) addShape(e Elem, id string) {
	kx, ky := float64(l.w)/1280, float64(l.h)/800
	sh := l.shape(e, box{}, kx, ky, 0, 0)
	b := sh.box(.5)
	sh.cx, sh.cy = b.mid()
	if e.Kind == "line" {
		sh.cx, sh.cy = (b.x+b.w)/2, (b.y+b.h)/2
	}
	sh.r, sh.id, sh.overall = sh.reach(), id, true
	if len(e.Of) > 0 {
		sh.of = e.Of[0]
	}
	if !sh.alive() && !l.covered(sh.r) {
		sh.paint(l, l.base, 0, e.Text)
		return
	}
	l.add(sh)
}

// covered says whether something that moves is already there: then nothing under it may be drawn on
// the plate any more.
func (l *look) covered(r image.Rectangle) bool {
	for _, p := range l.parts {
		if p.area().Overlaps(r) {
			return true
		}
	}
	return false
}

// shown says whether it is to be seen, as the thing is.
func (sh *shape) shown(c *control) bool {
	switch sh.e.Show {
	case "on":
		return c != nil && c.v > 0 && !c.gone
	case "off":
		return c != nil && (c.v == 0 || c.gone)
	case "held":
		return c != nil && c.held > 0
	case "gone":
		return c != nil && c.gone
	}
	return true
}

// at is how far along a thing is, 0 to 1, where the glide has it.
func at(c *control, x float64) float64 {
	if c == nil {
		return 0
	}
	if c.Kind == "switch" || c.Kind == "lock" {
		x *= 100
	}
	return min(max(math.Round(x*10)/1000, 0), 1)
}

func (sh *shape) control(s *Surface) *control {
	if sh.of == "" {
		return nil
	}
	return s.thing(sh.of)
}

func (sh *shape) area() image.Rectangle { return sh.r }

func (sh *shape) step(s *Surface, dt float64) bool {
	if c := sh.control(s); c != nil {
		return s.place(sh.id).go_(c.v, dt, c.held > 0, 150)
	}
	return false
}

func (sh *shape) looks(s *Surface) string {
	c := sh.control(s)
	return looks(at(c, s.place(sh.id).x), sh.shown(c), s.filled(sh.e.Text, c, sh.e.Name))
}

func (sh *shape) draw(s *Surface, on *image.RGBA) {
	c := sh.control(s)
	if sh.shown(c) {
		sh.paint(s.look, on, at(c, s.place(sh.id).x), s.filled(sh.e.Text, c, sh.e.Name))
	}
}

func (sh *shape) grab(*Surface, float64, float64) *finger { return nil }

// paint draws it at v, 0 to 1.
func (sh *shape) paint(l *look, on *image.RGBA, v float64, text string) {
	e, t, k := &sh.e, l.t, sh.k
	b := sh.box(v)
	usual := t.txt
	if e.Look == "raised" {
		usual = t.key
	} else if e.Look == "sunk" {
		usual = t.slot
	}
	color := t.color(e.Color.a, usual)
	if e.Color.a != e.Color.b {
		color = mix(color, t.color(e.Color.b, usual), v)
	}
	alpha := 1.0
	if e.Alpha != nil {
		alpha = min(max(e.Alpha.at(v), 0), 1)
	}
	turns := e.Turn.live || e.Spin.live || e.Turn.a != 0 || e.Spin.a != 0
	turn := func(p path) path {
		if e.Spin.live || e.Spin.a != 0 {
			x, y := b.mid()
			if e.Kind == "line" {
				x, y = (b.x+b.w)/2, (b.y+b.h)/2
			}
			p = turned(p, e.Spin.at(v), x, y)
		}
		if e.Turn.live || e.Turn.a != 0 {
			p = turned(p, e.Turn.at(v), sh.cx, sh.cy)
		}
		return p
	}
	switch e.Kind {
	case "text":
		at := map[string]float64{"middle": .5, "end": 1}[e.Align]
		size := e.Type.at(v) * k
		if size < 4 || text == "" {
			return
		}
		room := b.w
		if room == 0 {
			room = float64(l.w)
		}
		if e.Lines > 0 {
			l.words.block(on, text, size, box{b.x, b.y, room, b.h}, e.Lines, at, color, e.Bold)
			return
		}
		text, size = l.words.fit(text, math.Round(size*2)/2, room, e.Bold)
		if alpha < 1 {
			color = mix(t.body, color, alpha)
		}
		l.words.say(on, word{text, size, e.Bold, color}, b.x+b.w*at, b.y+b.h/2, at, on.Rect)
	case "line":
		p := bar(b.x, b.y, b.w, b.h, e.Wide.at(v)*k)
		fill(on, box{float64(sh.r.Min.X), float64(sh.r.Min.Y), float64(sh.r.Dx()), float64(sh.r.Dy())}, turn(p), flat(color, alpha))
	case "arc":
		p := ring(b, e.From.at(v), e.To.at(v), e.Wide.at(v)*k)
		fill(on, b.grow(1, 1, 1, 1), p, flat(color, alpha))
	case "path":
		fill(on, box{float64(sh.r.Min.X), float64(sh.r.Min.Y), float64(sh.r.Dx()), float64(sh.r.Dy())}, turn(drawn(sh.path, b, max(e.View, 1))), flat(color, alpha))
	default: // box and circle
		r := e.Round.at(v) * k
		if e.Kind == "circle" {
			r = min(b.w, b.h) / 2
			b = box{b.x + b.w/2 - r, b.y + b.h/2 - r, 2 * r, 2 * r}
		}
		if b.w < .5 || b.h < .5 {
			return
		}
		switch e.Look {
		case "raised":
			sh.raised(on, b, r, color)
		case "sunk":
			fill(on, b.move(0, 2*k), round(b.move(0, 2*k), r), flat(t.lip, alpha))
			fill(on, b, round(b, r), flat(color, alpha))
			inset(on, b, r, 5*k, 9*k, .4*alpha)
		default:
			p := turn(round(b, r))
			if turns {
				b = box{float64(sh.r.Min.X), float64(sh.r.Min.Y), float64(sh.r.Dx()), float64(sh.r.Dy())}
			}
			fill(on, b, p, flat(color, alpha))
		}
	}
}

// raised is a key or a cap: a shadow under it and light on its edge. It is kept, and moved in whole pixels.
func (sh *shape) raised(on *image.RGBA, b box, r float64, color rgb) {
	k := sh.k
	w, h := math.Round(b.w), math.Round(b.h)
	if is := looks(w, h, r, color); is != sh.made {
		sh.made = is
		at := box{0, 0, w, h}
		sh.sprite = sprite(at.grow(16*k, 8*k, 16*k, 24*k))
		shadow(sh.sprite, at, r, 7*k, 12*k, .45)
		light, dark := mix(color, rgb{255, 255, 255}, .22), mix(color, rgb{}, .2)
		fill(sh.sprite, at, round(at, r), grade(0, h, []float64{0, .15, 1}, []rgb{light, color, dark}))
	}
	blit(on, sh.sprite, int(math.Round(b.x)), int(math.Round(b.y)), on.Rect)
}

// ring is a piece of a circle's edge, from one angle to another: 0 is up, and it goes with the clock.
func ring(b box, from, to, wide float64) path {
	return func(z pen, ox, oy float64) {
		if to < from {
			from, to = to, from
		}
		if to-from < .1 || wide <= 0 {
			return
		}
		cx, cy := b.mid()
		out := min(b.w, b.h) / 2
		mid, half := out-wide/2, min(wide/2, out/2)
		n := max(int((to-from)/3), 2)
		first := true
		put := func(x, y float64) {
			if first {
				z.MoveTo(float32(x-ox), float32(y-oy))
				first = false
			} else {
				z.LineTo(float32(x-ox), float32(y-oy))
			}
		}
		arc := func(r, a, b float64) {
			for i := 0; i <= n; i++ {
				t := (a + (b-a)*float64(i)/float64(n) - 90) * math.Pi / 180
				put(cx+r*math.Cos(t), cy+r*math.Sin(t))
			}
		}
		end := func(a, start float64) {
			t := (a - 90) * math.Pi / 180
			ex, ey := cx+mid*math.Cos(t), cy+mid*math.Sin(t)
			for i := 1; i < 8; i++ {
				p := t + start + math.Pi*float64(i)/8
				put(ex+half*math.Cos(p), ey+half*math.Sin(p))
			}
		}
		whole := to-from >= 359.9
		arc(mid+half, from, to)
		if !whole {
			end(to, 0)
		}
		arc(mid-half, to, from)
		if !whole {
			end(from, math.Pi)
		}
		z.ClosePath()
	}
}

// turned is a path turned round cx, cy with the clock.
type turning struct {
	pen
	sin, cos, x, y float32
}

func (p turning) to(x, y float32) (float32, float32) {
	x, y = x-p.x, y-p.y
	return p.x + x*p.cos - y*p.sin, p.y + x*p.sin + y*p.cos
}
func (p turning) MoveTo(x, y float32) { p.pen.MoveTo(p.to(x, y)) }
func (p turning) LineTo(x, y float32) { p.pen.LineTo(p.to(x, y)) }
func (p turning) CubeTo(a, b, c, d, e, f float32) {
	a, b = p.to(a, b)
	c, d = p.to(c, d)
	e, f = p.to(e, f)
	p.pen.CubeTo(a, b, c, d, e, f)
}

func turned(p path, by, cx, cy float64) path {
	sin, cos := math.Sincos(by * math.Pi / 180)
	return func(z pen, ox, oy float64) {
		p(turning{z, float32(sin), float32(cos), float32(cx - ox), float32(cy - oy)}, ox, oy)
	}
}

// ---------------------------------------------------------- a made control

type made struct {
	still
	e       Elem
	id      string
	at      box
	parts   []*shape
	cx, cy  float64
	kx, ky  float64
	touches bool
}

func (l *look) addControl(e Elem, id string, at box) {
	m := &made{e: e, id: id, at: at}
	w, h := e.Size[0], e.Size[1]
	if w <= 0 || h <= 0 {
		return
	}
	// It keeps its shape, in the middle of its place.
	k := min(at.w/w, at.h/h)
	frame := box{at.x + (at.w-w*k)/2, at.y + (at.h-h*k)/2, w * k, h * k}
	m.at, m.cx, m.cy = frame, frame.x+frame.w/2, frame.y+frame.h/2
	m.kx, m.ky = k, k
	m.r = frame.grow(24*k, 24*k, 24*k, 24*k).rect().Intersect(l.base.Rect)
	bare := !l.covered(m.r)
	for _, p := range e.Parts {
		p.Name = e.Name
		sh := l.shape(p, frame, k, k, m.cx, m.cy)
		if bare && len(m.parts) == 0 && !sh.alive() {
			sh.paint(l, l.base.SubImage(m.r).(*image.RGBA), 0, p.Text)
			continue
		}
		m.parts = append(m.parts, sh)
	}
	l.add(m)
}

func (m *made) control(s *Surface) *control {
	if len(m.e.Of) == 0 {
		return nil
	}
	return s.thing(m.e.Of[0])
}

func (m *made) step(s *Surface, dt float64) bool {
	c := m.control(s)
	if c == nil {
		return false
	}
	to, k := c.v, 150.0
	if m.e.Warm {
		to = c.w * 100
	}
	if c.Steps > 0 {
		k = 520
		to += c.pull * 35 / float64(c.Steps)
	}
	return s.place(m.id).go_(to, dt, c.held > 0 && c.Steps == 0, k)
}

func (m *made) state(s *Surface) (float64, bool, bool, bool, []string) {
	c := m.control(s)
	var say []string
	for _, sh := range m.parts {
		if sh.e.Text != "" {
			say = append(say, s.filled(sh.e.Text, c, m.e.Name))
		}
	}
	held := s.down == part(m)
	return at(c, s.place(m.id).x), c != nil && c.v > 0, held || c != nil && c.held > 0, c != nil && c.gone, say
}

func (m *made) looks(s *Surface) string { return looks(m.state(s)) }

func (m *made) draw(s *Surface, on *image.RGBA) {
	c := m.control(s)
	v, _, held, _, _ := m.state(s)
	r := m.r.Intersect(on.Rect)
	if r.Empty() {
		return
	}
	on = on.SubImage(r).(*image.RGBA)
	for _, sh := range m.parts {
		if sh.e.Show == "held" && !held || sh.e.Show != "held" && !sh.shown(c) {
			continue
		}
		sh.paint(s.look, on, v, s.filled(sh.e.Text, c, m.e.Name))
	}
}

func (m *made) grab(s *Surface, x, y float64) *finger {
	c := m.control(s)
	if !m.at.has(x, y) || m.e.By == "" || m.e.By == "none" {
		return nil
	}
	press := m.e.Press != "" || m.e.Page > 0
	if m.e.By == "tap" || c == nil {
		if c != nil && c.gone && !press {
			return nil
		}
		s.Click(1)
		s.down = m
		return &finger{
			tap: func() {
				if press {
					s.press(m.e)
				} else if c != nil {
					s.lit = ""
					s.set(c, c.other())
				}
			},
			up: func() { s.Click(.4); s.down = nil },
		}
	}
	if m.e.Warm {
		return m.warmth(s, c, x, y)
	}
	var f *finger
	switch run := m.e.Span * m.kx; m.e.By {
	case "turn":
		f = s.turner(c, m.cx, m.cy, x, y)
	case "up":
		f = s.slider(c, run, math.Inf(1))
	case "down":
		f = s.slider(c, -run, math.Inf(1))
	default: // sideways is up and down for a finger that has turned its head
		if m.e.By == "left" {
			run = -run
		}
		if f = s.slider(c, run, math.Inf(1)); f != nil {
			move := f.move
			f.move = func(dx, _, x, y float64) { move(0, -dx, x, y) }
		}
	}
	if f != nil && press {
		f.tap = func() { s.Click(.9); s.press(m.e) }
	}
	return f
}

// warmth is a finger that takes a light from cool to warm.
func (m *made) warmth(s *Surface, c *control, x, y float64) *finger {
	if c.gone || !c.Warm {
		return nil
	}
	s.Click(.35)
	c.held++
	w0, prev, turn := c.w, math.Atan2(y-m.cy, x-m.cx), 0.0
	run := m.e.Span * m.kx
	return &finger{
		move: func(dx, dy, x, y float64) {
			by := 0.0
			switch m.e.By {
			case "turn":
				a := math.Atan2(y-m.cy, x-m.cx)
				d := a - prev
				turn += d - 2*math.Pi*math.Round(d/2/math.Pi)
				prev = a
				by = turn / (1.5 * math.Pi)
			case "up":
				by = -dy / run
			case "down":
				by = dy / run
			case "left":
				by = -dx / run
			default:
				by = dx / run
			}
			w := min(max(w0+by, 0), 1)
			s.ticks(c.w*100, w*100, 12.5, 100)
			s.setWarmth(c, w)
		},
		up: func() { c.held--; c.calm = s.now + quiet },
	}
}

// --------------------------------------------------------------- SVG paths

type stroke struct {
	kind byte // M, L, C or Z
	p    [6]float64
}

// readPath takes the words of an SVG path as Material Design Icons write them, every command of them.
// Bad words end it where they are.
func readPath(d string) (out []stroke) {
	i := 0
	number := func() (float64, bool) {
		for i < len(d) && (d[i] == ' ' || d[i] == ',' || d[i] == '\n' || d[i] == '\t') {
			i++
		}
		from, dot, exp := i, false, false
		for ; i < len(d); i++ {
			c := d[i]
			switch {
			case c >= '0' && c <= '9':
			case (c == '-' || c == '+') && (i == from || d[i-1] == 'e'):
			case c == '.' && !dot && !exp:
				dot = true
			case c == 'e' && !exp && i > from:
				exp = true
			default:
				goto done
			}
		}
	done:
		v, err := strconv.ParseFloat(d[from:i], 64)
		return v, err == nil
	}
	flag := func() (float64, bool) { // an arc's flags may stand together: "01"
		for i < len(d) && (d[i] == ' ' || d[i] == ',') {
			i++
		}
		if i < len(d) && (d[i] == '0' || d[i] == '1') {
			i++
			return float64(d[i-1] - '0'), true
		}
		return 0, false
	}
	var x, y, sx, sy, hx, hy float64 // here, where it began, and the last curve's handle
	var cmd, last byte
	cube := func(a, b, c, e, f, g float64) {
		out = append(out, stroke{'C', [6]float64{a, b, c, e, f, g}})
		hx, hy, x, y = c, e, f, g
	}
	for {
		for i < len(d) && (d[i] == ' ' || d[i] == ',' || d[i] == '\n' || d[i] == '\t') {
			i++
		}
		if i >= len(d) || len(out) > 4000 {
			return out
		}
		if c := d[i]; c >= 'A' && c <= 'z' {
			cmd = c
			i++
		} else if cmd == 0 || cmd == 'z' || cmd == 'Z' {
			return out
		}
		up := cmd &^ 32
		n := map[byte]int{'M': 2, 'L': 2, 'T': 2, 'H': 1, 'V': 1, 'C': 6, 'S': 4, 'Q': 4, 'A': 7, 'Z': 0}
		want, known := n[up]
		if !known {
			return out
		}
		var a [7]float64
		for j := range want {
			ok := false
			if up == 'A' && (j == 3 || j == 4) {
				a[j], ok = flag()
			} else {
				a[j], ok = number()
			}
			if !ok {
				return out
			}
		}
		if cmd >= 'a' {
			switch up {
			case 'H':
				a[0] += x
			case 'V':
				a[0] += y
			case 'A':
				a[5], a[6] = a[5]+x, a[6]+y
			default:
				for j := range want {
					a[j] += [2]float64{x, y}[j%2]
				}
			}
		}
		// The handle a smooth curve goes on from.
		mx, my := x, y
		if (up == 'S' && (last == 'C' || last == 'S')) || (up == 'T' && (last == 'Q' || last == 'T')) {
			mx, my = 2*x-hx, 2*y-hy
		}
		quad := func(qx, qy, ex, ey float64) {
			cube(x+(qx-x)*2/3, y+(qy-y)*2/3, ex+(qx-ex)*2/3, ey+(qy-ey)*2/3, ex, ey)
			hx, hy = qx, qy
		}
		switch up {
		case 'M':
			out = append(out, stroke{'M', [6]float64{a[0], a[1]}})
			x, y, sx, sy = a[0], a[1], a[0], a[1]
			cmd = 'L' | cmd&32 // more numbers after a move are lines
		case 'L':
			x, y = a[0], a[1]
		case 'H':
			x = a[0]
		case 'V':
			y = a[0]
		case 'C':
			cube(a[0], a[1], a[2], a[3], a[4], a[5])
		case 'S':
			cube(mx, my, a[0], a[1], a[2], a[3])
		case 'Q':
			quad(a[0], a[1], a[2], a[3])
		case 'T':
			quad(mx, my, a[0], a[1])
		case 'A':
			sweep(x, y, a, cube)
			x, y = a[5], a[6]
		case 'Z':
			out = append(out, stroke{kind: 'Z'})
			x, y = sx, sy
		}
		if up == 'L' || up == 'H' || up == 'V' {
			out = append(out, stroke{'L', [6]float64{x, y}})
		}
		last = up
	}
}

// sweep is an SVG arc as curves (the specification's appendix B.2.4).
func sweep(x0, y0 float64, a [7]float64, cube func(a, b, c, d, e, f float64)) {
	rx, ry, x1, y1 := math.Abs(a[0]), math.Abs(a[1]), a[5], a[6]
	if rx == 0 || ry == 0 || x0 == x1 && y0 == y1 {
		cube(x0, y0, x1, y1, x1, y1)
		return
	}
	sin, cos := math.Sincos(a[2] * math.Pi / 180)
	dx, dy := (x0-x1)/2, (y0-y1)/2
	px, py := cos*dx+sin*dy, -sin*dx+cos*dy
	if big := px*px/(rx*rx) + py*py/(ry*ry); big > 1 {
		rx, ry = rx*math.Sqrt(big), ry*math.Sqrt(big)
	}
	q := rx*rx*py*py + ry*ry*px*px
	f := math.Sqrt(max(rx*rx*ry*ry-q, 0) / q)
	if a[3] == a[4] {
		f = -f
	}
	cpx, cpy := f*rx*py/ry, -f*ry*px/rx
	cx, cy := cos*cpx-sin*cpy+(x0+x1)/2, sin*cpx+cos*cpy+(y0+y1)/2
	t := math.Atan2((py-cpy)/ry, (px-cpx)/rx)
	d := math.Atan2((-py-cpy)/ry, (-px-cpx)/rx) - t
	if a[4] == 1 && d < 0 {
		d += 2 * math.Pi
	} else if a[4] == 0 && d > 0 {
		d -= 2 * math.Pi
	}
	n := math.Ceil(math.Abs(d)/(math.Pi/2) - 1e-6)
	d /= n
	h := 4 / 3.0 * math.Tan(d/4)
	put := func(ux, uy float64) (float64, float64) {
		return cx + cos*rx*ux - sin*ry*uy, cy + sin*rx*ux + cos*ry*uy
	}
	for range int(n) {
		s0, c0 := math.Sincos(t)
		s1, c1 := math.Sincos(t + d)
		ax, ay := put(c0-h*s0, s0+h*c0)
		bx, by := put(c1+h*s1, s1-h*c1)
		ex, ey := put(c1, s1)
		cube(ax, ay, bx, by, ex, ey)
		t += d
	}
}

// drawn is a path in the middle of a box, as large as goes in.
func drawn(p []stroke, b box, view float64) path {
	k := min(b.w, b.h) / view
	x0, y0 := b.x+(b.w-view*k)/2, b.y+(b.h-view*k)/2
	return func(z pen, ox, oy float64) {
		open := false
		at := func(s stroke, i int) (float32, float32) {
			return float32(x0 + s.p[i]*k - ox), float32(y0 + s.p[i+1]*k - oy)
		}
		for _, s := range p {
			switch s.kind {
			case 'M':
				if open {
					z.ClosePath()
				}
				z.MoveTo(at(s, 0))
				open = true
			case 'L':
				z.LineTo(at(s, 0))
			case 'C':
				ax, ay := at(s, 0)
				bx, by := at(s, 2)
				cx, cy := at(s, 4)
				z.CubeTo(ax, ay, bx, by, cx, cy)
			case 'Z':
				z.ClosePath()
				open = false
			}
		}
		if open {
			z.ClosePath()
		}
	}
}
