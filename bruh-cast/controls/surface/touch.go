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

// grab finds what is under a finger, the top one first. On a bare part of the plate a finger turns the
// page.
func (s *Surface) grab(x, y float64) *finger {
	for i := len(s.look.parts) - 1; i >= 0; i-- {
		if f := s.look.parts[i].grab(s, x, y); f != nil {
			return f
		}
	}
	if len(s.room.Pages) < 2 {
		return nil
	}
	turned := false
	return &finger{move: func(dx, dy, _, _ float64) {
		if turned || math.Abs(dx) < 90*s.look.u || math.Abs(dx) < 1.5*math.Abs(dy) {
			return
		}
		turned = true
		by := 1
		if dx > 0 {
			by = -1
		}
		n := s.page
		if n < len(s.room.Pages) && s.room.Pages[n].Under > 0 { // out of a page under another, back to that
			s.Page(s.room.Pages[n].Under - 1)
			return
		}
		for n += by; n >= 0 && n < len(s.room.Pages) && s.room.Pages[n].Under > 0; {
			n += by
		}
		s.Page(n)
	}}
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

// press sends a key's press, or turns the page.
func (s *Surface) press(e Elem) {
	if e.Wait > 0 && s.count == nil {
		s.count = &count{e: e, till: s.now + float64(e.Wait)}
		return
	}
	for id, v := range e.Set {
		if c := s.byID[id]; c != nil {
			if c.Kind == "light" && !c.Dim && v > 0 {
				v = 100
			}
			s.set(c, v)
		}
	}
	s.match(e.Match)
	if e.Page > 0 {
		s.Page(e.Page - 1)
	}
	if e.Press == "" {
		return
	}
	s.lit = e.Press
	for _, c := range s.things { // what follows is the house's doing: let it show at once
		c.calm = 0
	}
	s.Send(Command{ID: e.Press, Press: true})
}
