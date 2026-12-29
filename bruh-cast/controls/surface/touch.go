package surface

import "math"

// A finger holds the control it came down on until it leaves the glass. Nothing jumps to a finger:
// a control moves by as much as the finger has.
type finger struct {
	x, y  float64
	moved bool
	move  func(dx, dy, x, y float64)
	tap   func()
	up    func()
}

const start = 5 // units a finger goes before it is a drag and not a tap

// Down, Move and Up are a finger on the glass, in the canvas's pixels. Up with lost is a finger the
// device took away: it is no tap.
func (s *Surface) Down(id, px, py int) {
	if s.look == nil || s.fingers[id] != nil {
		return
	}
	s.now = s.seconds()
	x, y := float64(px), float64(py)
	f := s.grab(x, y)
	if f == nil {
		return
	}
	f.x, f.y = x, y
	s.fingers[id] = f
}

func (s *Surface) Move(id, px, py int) {
	f := s.fingers[id]
	if f == nil {
		return
	}
	s.now = s.seconds()
	x, y := float64(px), float64(py)
	dx, dy := x-f.x, y-f.y
	if !f.moved {
		if math.Hypot(dx, dy) < start*s.look.u {
			return
		}
		f.moved = true
	}
	if f.move != nil {
		f.move(dx, dy, x, y)
	}
}

func (s *Surface) Up(id int, lost bool) {
	f := s.fingers[id]
	if f == nil {
		return
	}
	s.now = s.seconds()
	delete(s.fingers, id)
	if f.tap != nil && !f.moved && !lost {
		f.tap()
	}
	if f.up != nil {
		f.up()
	}
}

// Touched says whether a finger is on a control.
func (s *Surface) Touched() bool { return len(s.fingers) > 0 }

func (s *Surface) grab(x, y float64) *finger {
	l := s.look
	for i := range l.faders {
		if l.faders[i].hit.has(x, y) {
			if s.single() {
				return s.grabLight(s.lights[i], l.faders[i])
			}
			if i == 0 {
				return s.grabAll(l.faders[0])
			}
			return s.grabLight(s.lights[i-1], l.faders[i])
		}
	}
	if l.knob != nil && l.knob.at.grow(10*l.u, 10*l.u, 10*l.u, 10*l.u).has(x, y) {
		return s.grabKnob(x, y)
	}
	for i := range l.blinds {
		if l.blinds[i].at.has(x, y) {
			return s.grabBlind(s.blinds[i], l.blinds[i])
		}
	}
	if l.bolt != nil && l.bolt.at.has(x, y) {
		return s.grabBolt()
	}
	if l.tray != nil {
		for i, b := range l.tray.each {
			if b.has(x, y) {
				c := s.switches[i]
				if c.gone {
					return nil
				}
				s.Click(.8)
				return &finger{tap: func() {
					s.set(c, 1-min(c.v, 1))
					s.lit = -1
				}}
			}
		}
	}
	for i, k := range l.keys {
		if k.hit.has(x, y) {
			return s.grabKey(i)
		}
	}
	return nil
}

func catch(v float64) float64 {
	for _, c := range []float64{0, 25, 50, 75, 100} {
		if math.Abs(v-c) < 2.2 {
			return c
		}
	}
	return v
}

// ticks clicks when something passes a notch every n, louder at the ends and at the halves.
func (s *Surface) ticks(a, b, n, top float64) {
	p, q := math.Round(a/n), math.Round(b/n)
	switch {
	case p == q:
	case q == 0 || q*n == top:
		s.Click(1)
	case n == 10 && math.Mod(q, 5) == 0:
		s.Click(.65)
	default:
		s.Click(.45)
	}
}

func (s *Surface) grabLight(c *control, f faderLook) *finger {
	if c.gone {
		return nil
	}
	s.Click(.35)
	c.held++
	v0, w0, decided, side := c.v, c.w, false, false
	return &finger{
		move: func(dx, dy, _, _ float64) {
			if !decided {
				decided, side = true, math.Abs(dx) > math.Abs(dy) && c.Warm && c.v > 0
			}
			if side {
				w := min(max(w0+dx/(f.hit.w*2.2), 0), 1)
				s.ticks(c.w*100, w*100, 12.5, 100)
				if w != c.w {
					c.w, c.unsent[1], c.calm = w, true, s.now+quiet
				}
				return
			}
			s.lit = -1
			raw := min(max(v0-dy/(f.slot.h-f.capH)*100, 0), 100)
			if !c.Dim {
				v := 100.0
				if raw < 50 {
					v = 0
				}
				if v != c.v {
					s.Click(1)
				}
				s.set(c, v)
				return
			}
			v := catch(raw)
			s.ticks(c.v, v, 10, 100)
			s.set(c, v)
		},
		tap: func() {
			s.Click(.9)
			s.lit = -1
			if c.v > 0 {
				s.set(c, 0)
			} else {
				s.set(c, max(c.last, 1))
			}
		},
		up: func() { c.held--; c.calm = s.now + quiet },
	}
}

// grabAll is the Room fader: every light keeps its share of the room's level.
func (s *Surface) grabAll(f faderLook) *finger {
	s.Click(.35)
	s.allHeld++
	from, sum, most := make([]float64, len(s.lights)), 0.0, 0.0
	for i, c := range s.lights {
		if !c.gone {
			from[i] = c.v
			sum, most = sum+c.v, max(most, c.v)
		}
	}
	level := s.average()
	prev := level
	return &finger{
		move: func(_, dy, _, _ float64) {
			s.lit = -1
			v := catch(min(max(level-dy/(f.slot.h-f.capH)*100, 0), 100))
			s.ticks(prev, v, 10, 100)
			prev = v
			for i, c := range s.lights {
				to := v
				if most > 0 {
					to = min(from[i]*v/max(level, 1), 100)
				}
				if v == 100 {
					to = 100
				}
				if !c.Dim && to > 0 {
					to = 100
				}
				s.set(c, to)
			}
		},
		tap: func() {
			s.Click(.9)
			s.lit = -1
			if sum > 0 {
				for _, c := range s.lights {
					c.was = c.v
					s.set(c, 0)
				}
				return
			}
			some := false
			for _, c := range s.lights {
				some = some || c.was > 0
			}
			for _, c := range s.lights {
				if some {
					s.set(c, max(c.was, 0))
				} else {
					s.set(c, max(c.last, 1))
				}
			}
		},
		up: func() { s.allHeld-- },
	}
}

func (s *Surface) grabKnob(x, y float64) *finger {
	c, l := s.knob, s.look.knob
	if c.gone {
		return nil
	}
	s.Click(.35)
	c.held++
	top := float64(max(c.Steps, 1))
	put := func(n float64) {
		n = min(max(math.Round(n), 0), top)
		if n == s.notch() {
			return
		}
		s.set(c, n/top*100)
		if n == 0 || n == top {
			s.Click(1)
		} else {
			s.Click(.75)
		}
	}
	angle := func(x, y float64) float64 { return math.Atan2(y-l.cy, x-l.cx) * 180 / math.Pi }
	a0, turn, n0 := angle(x, y), 0.0, s.notch()
	return &finger{
		move: func(_, _, x, y float64) {
			a := angle(x, y)
			d := a - a0
			d -= 360 * math.Round(d/360)
			a0 = a
			turn = min(max(turn+d, -n0/top*270-20), (1-n0/top)*270+20)
			at := n0 + turn/270*top
			put(at)
			s.pull = min(max(at-s.notch(), -.5), .5)
		},
		tap: func() {
			if s.notch() > 0 {
				put(0)
			} else {
				put(max(1, c.last/100*top))
			}
		},
		up: func() { c.held--; s.pull = 0 },
	}
}

// grabBlind: a motor is not sent chasing a finger, so the house hears of it when the finger goes.
func (s *Surface) grabBlind(c *control, b blindLook) *finger {
	if c.gone {
		return nil
	}
	s.Click(.35)
	c.held++
	v0, to := c.v, c.v
	return &finger{
		move: func(_, dy, _, _ float64) {
			v := catch(min(max(v0+dy/b.at.h*100, 0), 100))
			s.ticks(to, v, 8, 100)
			to, c.v = v, v
		},
		tap: func() {
			s.Click(.9)
			if to = 100; v0 > 50 {
				to = 0
			}
		},
		up: func() {
			c.held--
			c.v = v0
			if !c.Dim {
				to = math.Round(to/100) * 100
			}
			if to != v0 {
				s.lit = -1
				s.set(c, to)
				c.calm = s.now + 45 // it takes a while to get there
			}
		},
	}
}

// grabBolt: a door is not unlocked by a brush of the glass. It slides nearly all the way, or springs back.
func (s *Surface) grabBolt() *finger {
	c, l := s.lock, s.look.bolt
	if c.gone || s.slide >= 0 {
		return nil
	}
	s.Click(.35)
	from := 1 - c.v
	s.slide = from
	return &finger{
		move: func(dx, _, _, _ float64) {
			v := min(max(from+dx/(l.at.w-l.gripW-14*s.look.u), 0), 1)
			s.ticks(s.slide*100, v*100, 12.5, 100)
			s.slide = v
		},
		up: func() {
			open := s.slide > .92
			if from == 1 {
				open = s.slide > .3
			}
			s.slide = -1
			if open != (from == 1) {
				s.Click(1)
				s.set(c, map[bool]float64{true: 0, false: 1}[open])
				c.calm = s.now + 8
			}
		},
	}
}

func (s *Surface) grabKey(i int) *finger {
	s.Click(1)
	s.down = i
	return &finger{
		tap: func() {
			id := ""
			if i < len(s.room.Scenes) {
				id = s.room.Scenes[i].ID
				s.lit = i
			} else if s.room.Now != nil {
				id = s.room.Now.ID
				s.lit = -1
			}
			for _, c := range s.byID { // what follows is the house's doing: let it show at once
				c.calm = 0
			}
			s.Send(Command{ID: id, Press: true})
		},
		up: func() { s.Click(.4); s.down = -1 },
	}
}
