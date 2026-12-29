package surface

import (
	"encoding/json"
	"errors"
)

// What a screen is told to draw. BRUH Cast makes it from the room's layout file, having checked every
// name, number and right in it; here it is only drawn. A place is in units of a page 1280 wide and 800
// high, whatever the glass is.

// Item is one thing in the house. ID is what a command names.
type Item struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	// Kind is light, blind, fan, volume, climate, lock, switch, or text for what is only read.
	Kind string `json:"kind"`
	// Dim and Warm say what a light can do besides on and off. Dim also: a blind that can stop midway.
	Dim  bool `json:"dim,omitempty"`
	Warm bool `json:"warm,omitempty"`
	// Steps are a fan's speeds, a speaker's volume in twenty, a thermostat's degrees.
	Steps int `json:"steps,omitempty"`
	// Low and High are what 0 and 100 mean, when that is not percent; Unit is of what.
	Low  float64 `json:"low,omitempty"`
	High float64 `json:"high,omitempty"`
	Unit string  `json:"unit,omitempty"`
	// Late: a motor is not sent chasing a finger, so the house hears of it when the finger goes.
	Late bool `json:"late,omitempty"`
}

// Room is what is on the surface.
type Room struct {
	Name   string            `json:"name"`
	Theme  string            `json:"theme"`
	Colors map[string]string `json:"colors,omitempty"`
	Things []Item            `json:"things"`
	Pages  []Page            `json:"pages"`
}

// Page is one screenful.
type Page struct {
	Name  string `json:"name"`
	Parts []Elem `json:"parts"`
}

// Elem is one thing on a page: a piece of hardware (header, fader, dial, blind, slide, switches, key),
// a shape (box, circle, arc, line, path, text), or a control made of shapes.
type Elem struct {
	Kind string   `json:"kind"`
	At   [4]Num   `json:"at"` // x, y, w, h; a line's are its two ends
	Of   []string `json:"of,omitempty"`
	Name string   `json:"name,omitempty"`
	Sub  string   `json:"sub,omitempty"`
	Main bool     `json:"main,omitempty"`
	// Press is what a tap sends; Page is the page it turns to, from 1. Light is what lights the key's
	// lamp: a thing's ID, or "last" for the key last pressed.
	Press string `json:"press,omitempty"`
	Page  int    `json:"page,omitempty"`
	Light string `json:"light,omitempty"`

	// A control's: how a finger moves it, how far for all of it, in how many steps, and its own units.
	By    string     `json:"by,omitempty"`
	Span  float64    `json:"span,omitempty"`
	Steps int        `json:"steps,omitempty"`
	Warm  bool       `json:"warmth,omitempty"` // it sets a light's warmth, not its level
	Size  [2]float64 `json:"box,omitempty"`
	Parts []Elem     `json:"parts,omitempty"`

	// A shape's.
	Look  string  `json:"look,omitempty"` // flat, raised or sunk
	Show  string  `json:"show,omitempty"` // always, on, off, held or gone
	Color Tone    `json:"color"`
	Alpha *Num    `json:"alpha,omitempty"`
	Round Num     `json:"round"`
	Wide  Num     `json:"wide"`
	From  Num     `json:"from"`
	To    Num     `json:"to"`
	Turn  Num     `json:"turn"` // about the middle of its control
	Spin  Num     `json:"spin"` // about its own
	Path  string  `json:"path,omitempty"`
	View  float64 `json:"view,omitempty"`
	Text  string  `json:"text,omitempty"`
	Type  Num     `json:"size"` // how high its letters are
	Bold  bool    `json:"bold,omitempty"`
	Align string  `json:"align,omitempty"` // start, middle or end
}

// Num is a number, or two: what it is at the bottom of a control's travel, and at the top.
type Num struct {
	a, b float64
	live bool
}

func num(v float64) Num { return Num{a: v, b: v} }

func (n Num) at(v float64) float64 { return n.a + (n.b-n.a)*v }

func (n *Num) UnmarshalJSON(b []byte) error {
	if json.Unmarshal(b, &n.a) == nil {
		n.b, n.live = n.a, false
		return nil
	}
	var two []float64
	if err := json.Unmarshal(b, &two); err != nil {
		return err
	}
	if len(two) != 2 {
		return errors.New("a number that moves has two ends")
	}
	*n = Num{two[0], two[1], two[0] != two[1]}
	return nil
}

// MarshalJSON is for telling one room from another.
func (n Num) MarshalJSON() ([]byte, error) { return json.Marshal([2]float64{n.a, n.b}) }

// Tone is a color by its name in the theme or as #rrggbb, or two of them as a Num is.
type Tone struct{ a, b string }

func (t *Tone) UnmarshalJSON(b []byte) error {
	if json.Unmarshal(b, &t.a) == nil {
		t.b = t.a
		return nil
	}
	var two [2]string
	err := json.Unmarshal(b, &two)
	t.a, t.b = two[0], two[1]
	return err
}

func (t Tone) MarshalJSON() ([]byte, error) { return json.Marshal([2]string{t.a, t.b}) }

// State is how one thing is. V is a light's level, a blind's cover (100 is closed), a fan's or a
// speaker's percent; for a lock 1 is locked, for a switch 1 is on. W is a light's warmth, 0 to 1. T is
// what a thing that is only read says.
type State struct {
	V    float64  `json:"v"`
	W    *float64 `json:"w,omitempty"`
	T    string   `json:"t,omitempty"`
	Gone bool     `json:"gone,omitempty"`
}

// Command is what a finger asked for: V, W, or a press of a key.
type Command struct {
	ID    string   `json:"id"`
	V     *float64 `json:"v,omitempty"`
	W     *float64 `json:"w,omitempty"`
	Press bool     `json:"press,omitempty"`
}
