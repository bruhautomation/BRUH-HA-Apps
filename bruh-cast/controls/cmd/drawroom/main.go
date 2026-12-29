// Command drawroom is a picture of a room's controls, drawn by the same code that draws them on a
// screen: BRUH Cast runs it on its own machine to show a layout before, or without, a screen showing it.
// It reads one JSON object and writes a PNG.
package main

import (
	"encoding/json"
	"fmt"
	"image/png"
	"os"
	"time"

	"github.com/bruhautomation/bruh-ha-apps/bruh-cast/controls/surface"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	var in struct {
		Width  int                      `json:"w"`
		Height int                      `json:"h"`
		Page   int                      `json:"page"` // from 1
		Clock  string                   `json:"clock"`
		Half   string                   `json:"half"`
		Date   string                   `json:"date"`
		Charts map[string]surface.Chart `json:"charts"`
		Room   surface.Room             `json:"room"`
		States map[string]surface.State `json:"states"`
	}
	if err := json.NewDecoder(os.Stdin).Decode(&in); err != nil {
		return err
	}
	if in.Width < 100 || in.Height < 100 || in.Width > 4096 || in.Height > 4096 {
		return fmt.Errorf("no picture is %d by %d", in.Width, in.Height)
	}
	s := surface.New(in.Width, in.Height)
	s.SetRoom(in.Room)
	s.Page(in.Page - 1)
	s.SetClock(in.Clock)
	s.SetDay(in.Half, in.Date)
	for key, c := range in.Charts {
		s.SetChart(key, c)
	}
	for id, st := range in.States {
		s.SetState(id, st)
	}
	for until := time.Now().Add(15 * time.Second); ; time.Sleep(2 * time.Millisecond) {
		if s.Step(); !s.Building() {
			break
		}
		if time.Now().After(until) {
			return fmt.Errorf("the page took too long to draw")
		}
	}
	return (&png.Encoder{CompressionLevel: png.BestSpeed}).Encode(os.Stdout, s.Canvas)
}
