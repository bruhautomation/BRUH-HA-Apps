// Package surface is a room's controls as one screen that behaves like a piece of hardware: faders for
// the lights, a knob, blinds, a bolt, keys. It holds what each control shows, takes fingers, and draws
// what changed onto a canvas. It knows nothing of the screen it is on or of Home Assistant: a caller
// feeds it touches, states and time, and gets rectangles to show, commands to send and clicks to play.
//
// Everything here belongs to one goroutine.
package surface

import (
	"encoding/json"
	"image"
	"math"
	"strconv"
	"strings"
	"time"
)

// Item is one thing on the surface; ID is what a command names.
type Item struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	// Dim and Warm say what a light can do besides on and off. Dim also: a blind that can stop midway.
	Dim  bool `json:"dim,omitempty"`
	Warm bool `json:"warm,omitempty"`
	// Kind and Steps are the knob's: a fan's speeds, or a speaker's volume in twenty.
	Kind  string `json:"kind,omitempty"`
	Steps int    `json:"steps,omitempty"`
}

// Now is the orange key: what the room wants at this time of day.
type Now struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Sub  string `json:"sub"`
}

// Room is what is on the surface.
type Room struct {
	Name     string `json:"name"`
	Lights   []Item `json:"lights"`
	Knob     *Item  `json:"knob"`
	Blinds   []Item `json:"blinds"`
	Lock     *Item  `json:"lock"`
	Switches []Item `json:"switches"`
	Scenes   []Item `json:"scenes"`
	Now      *Now   `json:"now"`
	Theme    string `json:"theme"`
}

// State is how one thing is. V is a light's level, a blind's cover (100 is closed), a fan's or a
// speaker's percent; for a lock 1 is locked, for a switch 1 is on. W is a light's warmth, 0 to 1.
type State struct {
	V    float64  `json:"v"`
	W    *float64 `json:"w,omitempty"`
	Gone bool     `json:"gone,omitempty"`
}

// Command is what a finger asked for: V, W, or a press of a key.
type Command struct {
	ID    string   `json:"id"`
	V     *float64 `json:"v,omitempty"`
	W     *float64 `json:"w,omitempty"`
	Press bool     `json:"press,omitempty"`
}

const (
	quiet   = 2.0  // a control just let go is not moved by what the house says for this long
	sendGap = 0.06 // between two commands to one thing while a finger moves
)

// spring is a place that glides to where it should be.
type spring struct{ x, vel float64 }

func (s *spring) go_(t, dt float64, held bool, k float64) bool {
	if held {
		moved := s.x != t
		s.x, s.vel = t, 0
		return moved
	}
	h := dt / 4
	for range 4 {
		s.vel += ((t-s.x)*k - s.vel*2*math.Sqrt(k)*.82) * h
		s.x += s.vel * h
	}
	if math.Abs(t-s.x) < .02*max(1, math.Abs(t)/100) && math.Abs(s.vel) < .2 {
		moved := s.x != t
		s.x, s.vel = t, 0
		return moved
	}
	return true
}

type control struct {
	Item
	v, w, last, was float64
	gone            bool
	spring
	wx     float64
	held   int     // fingers on it
	calm   float64 // until when the house does not move it
	later  *State  // what the house said meanwhile
	unsent [2]bool // v, w
	sentAt float64
}

// Surface is the controls and their canvas.
type Surface struct {
	Canvas *image.RGBA
	// Click is a notch passed under a finger, 0 to 1 strong. Send is a command for the house.
	Click func(k float64)
	Send  func(Command)

	room   Room
	look   *look
	ready  chan *look
	wanted string // the look being built

	lights, blinds, switches []*control
	knob, lock               *control
	byID                     map[string]*control
	all                      spring // the Room fader's place
	allHeld                  int
	pull                     float64 // how far the knob is turned towards the next notch
	slide                    float64 // the bolt under a finger, or -1
	lit                      int     // the scene key last pressed, or -1
	down                     int     // the key under a finger, or -1
	clock, note              string
	stepped                  float64
	trouble                  string // why the controls do nothing now
	noteTill, now            float64
	seconds                  func() float64 // the clock everything goes by

	fingers map[int]*finger
	drawn   map[string]string // what each part last looked like
	full    bool
}

// New is a surface w by h pixels.
func New(w, h int) *Surface {
	born := time.Now()
	return &Surface{
		seconds: func() float64 { return time.Since(born).Seconds() },
		Canvas:  image.NewRGBA(image.Rect(0, 0, w, h)), Click: func(float64) {}, Send: func(Command) {},
		ready: make(chan *look, 1), byID: map[string]*control{}, slide: -1, lit: -1, down: -1,
		fingers: map[int]*finger{}, drawn: map[string]string{},
	}
}

func (s *Surface) build() {
	want := s.room
	key := roomKey(want)
	if key == s.wanted {
		return
	}
	s.wanted = key
	w, h := s.Canvas.Rect.Dx(), s.Canvas.Rect.Dy()
	go func() {
		l := buildLook(w, h, want.Theme, want)
		l.key = key
		select { // only the newest matters
		case <-s.ready:
		default:
		}
		s.ready <- l
	}()
}

// SetRoom puts a room on the surface. What is already there keeps its place.
func (s *Surface) SetRoom(r Room) {
	old := s.byID
	s.byID = map[string]*control{}
	take := func(it Item) *control {
		c := old[it.ID]
		if c == nil {
			c = &control{last: 60, w: .75, wx: .75, was: -1}
		}
		c.Item = it
		s.byID[it.ID] = c
		return c
	}
	takeAll := func(items []Item) (out []*control) {
		for _, it := range items {
			out = append(out, take(it))
		}
		return out
	}
	s.lights, s.blinds, s.switches, s.knob, s.lock = takeAll(r.Lights), takeAll(r.Blinds), takeAll(r.Switches), nil, nil
	if r.Knob != nil {
		s.knob = take(*r.Knob)
	}
	if r.Lock != nil {
		s.lock = take(*r.Lock)
	}
	s.room = r
	s.build()
}

// SetTheme changes the time of day; now is the orange key's new face.
func (s *Surface) SetTheme(theme string, now *Now) {
	s.room.Theme, s.room.Now = theme, now
	s.build()
}

// SetClock sets the time in the corner. SetTrouble is why the controls do nothing now, or "".
func (s *Surface) SetClock(text string)   { s.clock = text }
func (s *Surface) SetTrouble(text string) { s.trouble = text }

// Say puts a sentence in the header for a few seconds.
func (s *Surface) Say(text string) { s.note, s.noteTill = text, s.seconds()+6 }

// Redraw has the next Step draw everything: the glass lost what it had.
func (s *Surface) Redraw() { s.full = true }

// Letgo takes every finger off, as when the glass is taken away under them. None of them was a tap.
func (s *Surface) Letgo() {
	for id := range s.fingers {
		s.Up(id, true)
	}
}

// empty is a surface with nothing on it but words.
func (s *Surface) empty() bool {
	return len(s.byID) == 0 && len(s.room.Scenes) == 0 && s.room.Now == nil
}

// SetState is what the house says of one thing. A finger on it, or just off it, goes first.
func (s *Surface) SetState(id string, st State) {
	c := s.byID[id]
	if c == nil {
		return
	}
	s.now = s.seconds()
	if c.held > 0 || s.now < c.calm {
		c.later = &st
		return
	}
	s.apply(c, st)
}

func (s *Surface) apply(c *control, st State) {
	if st.V > 0 {
		c.last = st.V
	}
	c.v, c.gone, c.later = st.V, st.Gone, nil
	if st.W != nil {
		c.w = *st.W
	}
}

// set is a finger's doing.
func (s *Surface) set(c *control, v float64) {
	if c.gone {
		return
	}
	if v > 0 {
		c.last = v
	}
	if v != c.v {
		c.v, c.unsent[0] = v, true
	}
	c.calm = s.now + quiet
}

// Step moves everything on to now and draws. It answers what to show and whether to come back
// for another frame.
func (s *Surface) Step() (dirty []image.Rectangle, more bool) {
	s.now = s.seconds()
	dt := min(max(s.now-s.stepped, .004), .034)
	s.stepped = s.now
	select {
	case l := <-s.ready:
		if l.key == s.wanted {
			s.look, s.full = l, true
		}
	default:
	}
	for _, c := range s.byID {
		if c.later != nil && c.held == 0 && s.now >= c.calm {
			s.apply(c, *c.later)
		}
		more = s.flush(c) || c.later != nil || more
	}
	for _, c := range s.lights {
		more = c.go_(c.v, dt, c.held > 0 || s.allHeld > 0, 150) || more
		if c.wx != c.w {
			if c.wx += (c.w - c.wx) * .35; math.Abs(c.w-c.wx) < .004 {
				c.wx = c.w
			}
			more = true
		}
	}
	more = s.all.go_(s.average(), dt, s.allHeld > 0, 150) || more
	for _, c := range s.blinds {
		more = c.go_(c.v, dt, c.held > 0, 70) || more
	}
	if c := s.knob; c != nil {
		more = c.go_(s.notch()+s.pull*.35, dt, false, 520) || more
	}
	if c := s.lock; c != nil {
		at := 1 - c.v
		if s.slide >= 0 {
			at = s.slide
		}
		more = c.go_(at, dt, s.slide >= 0, 260) || more
	}
	if s.look == nil {
		return nil, more
	}
	return s.draw(), more || s.now < s.noteTill
}

// Building says whether a new look is still being made: come back with a Step until it is not.
func (s *Surface) Building() bool { return s.look == nil || s.look.key != s.wanted }

func (s *Surface) flush(c *control) bool {
	if !c.unsent[0] && !c.unsent[1] {
		return false
	}
	if s.now-c.sentAt < sendGap {
		return true
	}
	cmd := Command{ID: c.ID}
	if c.unsent[0] {
		v := math.Round(c.v*10) / 10
		cmd.V = &v
	}
	if c.unsent[1] && c.v > 0 {
		w := math.Round(c.w*100) / 100
		cmd.W = &w
	}
	c.unsent, c.sentAt = [2]bool{}, s.now
	if cmd.V != nil || cmd.W != nil {
		s.Send(cmd)
	}
	return false
}

func (s *Surface) average() float64 {
	sum, n := 0.0, 0
	for _, c := range s.lights {
		if !c.gone {
			sum, n = sum+c.v, n+1
		}
	}
	return math.Round(sum / float64(max(n, 1)))
}

// notch is the knob's step.
func (s *Surface) notch() float64 {
	return math.Round(s.knob.v / 100 * float64(max(s.knob.Steps, 1)))
}

func (s *Surface) single() bool { return len(s.lights) < 2 }

// status is the room in one line.
func (s *Surface) status() string {
	if s.now < s.noteTill {
		return s.note
	}
	if s.trouble != "" && !s.empty() {
		return s.trouble
	}
	var out []string
	on := 0
	for _, c := range s.lights {
		if c.v > 0 && !c.gone {
			on++
		}
	}
	switch {
	case len(s.lights) == 0:
	case on == 0:
		out = append(out, "Lights off")
	case on == 1:
		out = append(out, "1 light on")
	default:
		out = append(out, strconv.Itoa(on)+" lights on")
	}
	if n := len(s.blinds); n > 0 {
		shut := 0
		for _, c := range s.blinds {
			if c.v >= 99 {
				shut++
			}
		}
		switch {
		case n == 1 && shut == 1:
			out = append(out, "blind closed")
		case n == 1:
			out = append(out, "blind open")
		case shut == n:
			out = append(out, "blinds closed")
		case n-shut == 1:
			out = append(out, "one blind open")
		default:
			out = append(out, "blinds open")
		}
	}
	if c := s.knob; c != nil && c.Kind == "fan" {
		if v := int(s.notch()); v == 0 {
			out = append(out, "fan off")
		} else {
			out = append(out, "fan on "+strconv.Itoa(v))
		}
	}
	if c := s.lock; c != nil {
		out = append(out, strings.ToLower(c.Name)+map[bool]string{true: " locked", false: " unlocked"}[c.v > 0])
	}
	if len(out) == 0 {
		return ""
	}
	out[0] = strings.ToUpper(out[0][:1]) + out[0][1:]
	return strings.Join(out, ", ")
}

func roomKey(r Room) string {
	b, _ := json.Marshal(r)
	return string(b)
}
