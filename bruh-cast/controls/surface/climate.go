package surface

import (
	"image"
	"math"
	"slices"
	"strconv"
)

// Thermostats, and a chart of the last day and the next: what of it is drawn is for whoever taps it.

// thermo is a thermostat as a finger has it: what the house says waits while somebody sets it.
type thermo struct {
	Climate
	calm, sendAt float64
	mode         bool   // the mode is what changed
	asked        string // the mode the house was asked for
	later        *Climate
}

func (s *Surface) setClimate(id string, c Climate) {
	t := s.thermo[id]
	if t == nil {
		t = &thermo{}
		s.thermo[id] = t
	}
	if s.now < t.calm && (t.asked == "" || c.Mode != t.asked || t.sendAt > 0) {
		t.later = &c
		return
	}
	t.Climate, t.later, t.asked = c, nil, ""
}

// flushThermo sends a thermostat what was tapped, once the tapping has stopped.
func (s *Surface) flushThermo() (more bool) {
	for id, t := range s.thermo {
		if t.later != nil && t.sendAt == 0 {
			if s.now >= t.calm {
				t.Climate, t.later, t.asked = *t.later, nil, ""
			}
			more = true
		}
		if t.sendAt == 0 {
			continue
		}
		if more = true; s.now < t.sendAt {
			continue
		}
		cmd := Command{ID: id}
		switch lo, hi, to := t.Lo, t.Hi, t.To; {
		case t.mode:
			cmd.Mode, t.asked = t.Mode, t.Mode
		case t.both():
			cmd.Lo, cmd.Hi = &lo, &hi
		default:
			cmd.To = &to
		}
		t.sendAt, t.mode, t.calm = 0, false, s.now+10
		s.Send(cmd)
	}
	return more
}

func (t *thermo) both() bool { return t.Mode == "heat_cool" || t.Mode == "auto" }

// turn moves a temperature by one step; the two never come closer than two degrees.
func (t *thermo) turn(which string, by float64, now float64) {
	if t.mode && t.sendAt > 0 { // the mode goes first
		return
	}
	one := max(t.Step, .5)
	set := func(v *float64, low, high float64) { *v = min(max(*v+by*one, low), high) }
	switch which {
	case "lo":
		set(&t.Lo, t.Min, t.Max-2)
		t.Hi = max(t.Hi, t.Lo+2)
	case "hi":
		set(&t.Hi, t.Min+2, t.Max)
		t.Lo = min(t.Lo, t.Hi-2)
	default:
		set(&t.To, t.Min, t.Max)
	}
	t.sendAt, t.calm = now+.9, now+10
}

func degrees(v float64) string {
	return strconv.FormatFloat(math.Round(v*2)/2, 'f', -1, 64) + "°"
}

type thermostats struct {
	still
	e          Elem
	floors     []box
	rows       [2]box
	mode       box
	up, down   *image.RGBA // a − or + key at 0, 0
	keyW, keyH float64
}

func (l *look) addThermostats(e Elem, b box) {
	u := l.u
	p := &thermostats{still: still{b.grow(12*u, 0, 12*u, 14*u).rect().Intersect(l.base.Rect)}, e: e}
	n := float64(len(e.List))
	for i := range e.List {
		w := (b.w - 14*u*(n-1)) / n
		p.floors = append(p.floors, box{b.x + float64(i)*(w+14*u), b.y, w, 138 * u})
	}
	p.mode = box{b.x, b.y + b.h - 84*u, b.w, 84 * u}
	top, high := b.y+154*u, b.h-154*u-84*u-24*u
	h := (high - 16*u) / 2
	p.rows = [2]box{{b.x, top, b.w, h}, {b.x, top + h + 16*u, b.w, h}}
	p.keyW, p.keyH = 108*u, h-10*u
	k := box{0, 0, p.keyW, p.keyH}
	p.up, p.down = sprite(k.grow(18*u, 4*u, 18*u, 34*u)), sprite(k.grow(18*u, 4*u, 18*u, 34*u))
	l.face(p.up, k, 20*u, false)
	l.face(p.down, k, 20*u, true)
	l.add(p)
}

func (p *thermostats) of(s *Surface) *thermo {
	return s.thermo[p.e.List[min(s.floor, len(p.e.List)-1)].K]
}

type setting struct{ which, name string }

// sets is what there is to turn, by the mode.
func (t *thermo) sets() []setting {
	switch {
	case t.both():
		return []setting{{"lo", "Heat to"}, {"hi", "Cool to"}}
	case t.Mode == "heat":
		return []setting{{"to", "Heat to"}}
	case t.Mode == "cool":
		return []setting{{"to", "Cool to"}}
	}
	return nil
}

func (t *thermo) at(which string) float64 {
	return map[string]float64{"lo": t.Lo, "hi": t.Hi, "to": t.To}[which]
}

var modeNames = map[string]string{"heat_cool": "Auto", "auto": "Auto", "heat": "Heat", "cool": "Cool", "off": "Off"}

func (t *thermo) modes() (out []string) {
	for _, m := range []string{"heat_cool", "auto", "heat", "cool", "off"} {
		if slices.Contains(t.Modes, m) && !(m == "auto" && slices.Contains(out, "heat_cool")) {
			out = append(out, m)
		}
	}
	return out
}

func (p *thermostats) looks(s *Surface) string {
	out := looks(s.floor, "")
	for _, row := range p.e.List {
		if t := s.thermo[row.K]; t != nil {
			now := math.NaN()
			if t.Now != nil {
				now = *t.Now
			}
			out += looks(now, t.Lo, t.Hi, t.To, t.Mode, t.Doing)
		}
	}
	if s.down == part(p) {
		out += "down " + strconv.Itoa(s.downAt)
	}
	return out
}

func (p *thermostats) row(i, n int) box {
	b := p.rows[i]
	if n == 1 { // alone it stands in the middle
		b.y = (p.rows[0].y + p.rows[1].y) / 2
	}
	return b
}

func (p *thermostats) draw(s *Surface, on *image.RGBA) {
	l, u, t := s.look, s.look.u, s.look.t
	for i, row := range p.e.List {
		b, th := p.floors[i], s.thermo[row.K]
		l.tile(on, b, 20*u, i == s.floor)
		ink := t.dim
		if i == s.floor {
			ink = t.txt
		}
		now, doing := "–", "Not there"
		if th != nil {
			doing = th.Doing
			if th.Now != nil {
				now = degrees(*th.Now)
			}
		}
		cx := b.x + b.w/2
		text, size := l.words.fit(row.Name, 24*u, b.w-16*u, false)
		l.words.say(on, word{text, size, false, ink}, cx, b.y+25*u, .5, p.r)
		l.words.say(on, word{now, 58 * u, true, t.txt}, cx, b.y+70*u, .5, p.r)
		c := map[string]rgb{"Heating": t.heat, "Cooling": t.cool}[doing]
		if c == (rgb{}) {
			c = ink
		}
		l.words.say(on, word{doing, 24 * u, false, c}, cx, b.y+113*u, .5, p.r)
	}
	th := p.of(s)
	if th == nil {
		return
	}
	sets := th.sets()
	for i, set := range sets {
		b := p.row(i, len(sets))
		for k, sign := range []string{"−", "+"} {
			x := b.x + float64(k)*(b.w-p.keyW)
			key, dy := p.up, 0.0
			if s.down == part(p) && s.downAt == i*2+k {
				key, dy = p.down, 7*u
			}
			blit(on, key, int(x), int(b.y), p.r)
			l.words.say(on, word{sign, 54 * u, true, t.txt}, x+p.keyW/2, b.y+p.keyH/2+dy, .5, p.r)
		}
		c := t.heat
		if set.name == "Cool to" {
			c = t.cool
		}
		l.words.say(on, word{set.name, 25 * u, false, t.dim}, b.x+b.w/2, b.y+p.keyH/2-26*u, .5, p.r)
		l.words.say(on, word{degrees(th.at(set.which)), 54 * u, true, c}, b.x+b.w/2, b.y+p.keyH/2+16*u, .5, p.r)
	}
	if len(sets) == 0 {
		l.words.say(on, word{"Heating and cooling are off", 27 * u, false, t.dim}, p.rows[0].x+p.rows[0].w/2, p.rows[1].y-8*u, .5, p.r)
	}
	names := make([]string, 0, 4)
	is := -1
	for i, m := range th.modes() {
		names = append(names, modeNames[m])
		if m == th.Mode {
			is = i
		}
	}
	l.picker(on, p.mode, names, is)
}

// picker is a row of names in a hole, one of them raised.
func (l *look) picker(on *image.RGBA, b box, names []string, is int) {
	u, t := l.u, l.t
	fill(on, b, round(b, 20*u), flat(t.slot, 1))
	for i, name := range names {
		at := pick(b.in(6*u), i, len(names))
		ink := t.dim
		if i == is {
			fill(on, at, round(at, 15*u), grade(at.y, at.y+at.h, []float64{0, 1}, []rgb{t.lip, t.key2}))
			ink = t.txt
		}
		text, size := l.words.fit(name, 25*u, at.w-8*u, true)
		l.words.say(on, word{text, size, true, ink}, at.x+at.w/2, at.y+at.h/2, .5, on.Rect)
	}
}

func pick(b box, i, n int) box {
	return box{b.x + b.w*float64(i)/float64(n), b.y, b.w / float64(n), b.h}
}

func (p *thermostats) grab(s *Surface, x, y float64) *finger {
	for i, b := range p.floors {
		if b.has(x, y) {
			return s.tapped(func() { s.floor = i })
		}
	}
	th := p.of(s)
	if th == nil {
		return nil
	}
	sets := th.sets()
	for i, set := range sets {
		b := p.row(i, len(sets))
		for k := range 2 {
			at := box{b.x + float64(k)*(b.w-p.keyW), b.y, p.keyW, p.keyH}
			if !at.grow(8*s.look.u, 6*s.look.u, 8*s.look.u, 10*s.look.u).has(x, y) {
				continue
			}
			s.down, s.downAt = p, i*2+k
			f := s.tapped(func() { th.turn(set.which, float64(k*2-1), s.now) })
			up := f.up
			f.up = func() { up(); s.down = nil }
			return f
		}
	}
	modes := th.modes()
	for i, m := range modes {
		if pick(p.mode, i, len(modes)).has(x, y) {
			return s.tapped(func() {
				if m != th.Mode {
					if th.both() { // until the house says what it is set to
						th.To = map[string]float64{"cool": th.Hi}[m]
						if m != "cool" {
							th.To = th.Lo
						}
					}
					th.Mode, th.mode, th.sendAt, th.calm = m, true, s.now+.9, s.now+10
				}
			})
		}
	}
	return nil
}
