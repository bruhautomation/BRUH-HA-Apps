package screen

import (
	"bufio"
	"encoding/binary"
	"fmt"
	"image"
	"net"
	"sync"
	"time"
)

// An app that owns the glass and draws what it is sent: rectangles of RGBA ('F'), then 'P' to show
// them together. It answers 'V' when that frame was handed to the display and 'R' when it lost the
// picture. Two frames may be on their way, which is what keeps a display fed; a third waits.

type app struct {
	conn  net.Conn
	out   *bufio.Writer
	buzz  bool
	ready chan bool

	mu    sync.Mutex
	ahead int  // frames sent and not yet shown
	owed  bool // Ready has not been told since the last Show
	lost  bool
	shown bool // the first picture has been sent
}

func openApp(l Lease) (Screen, error) {
	conn, err := net.DialTimeout("unix", l.Device, 2*time.Second)
	if err != nil {
		return nil, fmt.Errorf("reaching the app's screen: %w", err)
	}
	a := &app{conn: conn, out: bufio.NewWriterSize(conn, 256<<10), buzz: l.Buzz, ready: make(chan bool, 1)}
	a.ready <- true
	go a.read()
	return a, nil
}

func (a *app) read() {
	defer close(a.ready)
	b := make([]byte, 16)
	for {
		n, err := a.conn.Read(b)
		if err != nil {
			return
		}
		a.mu.Lock()
		for _, c := range b[:n] {
			switch c {
			case 'V':
				a.ahead = max(a.ahead-1, 0)
			case 'R':
				a.ahead, a.lost, a.owed = 0, true, true
			}
		}
		a.tell()
		a.mu.Unlock()
	}
}

// tell says Ready once for each Show, when there is room for another. Held: mu.
func (a *app) tell() {
	if !a.owed || a.ahead >= 2 {
		return
	}
	select {
	case a.ready <- !a.lost:
		a.owed, a.lost = false, false
	default:
		if a.lost { // said ready and not yet heard: say instead that the picture was lost
			select {
			case <-a.ready:
			default:
			}
			a.ready <- false
			a.owed, a.lost = false, false
		}
	}
}

func (a *app) Show(c *image.RGBA, changed []image.Rectangle) error {
	limit := 2 * time.Second
	if !a.shown { // a whole screen, about 9 MB on a tablet, while the app may still be opening its window
		limit, a.shown = 10*time.Second, true
	}
	_ = a.conn.SetWriteDeadline(time.Now().Add(limit))
	for _, r := range changed {
		if r = r.Intersect(c.Rect); r.Empty() {
			continue
		}
		h := []byte{'F'}
		for _, v := range []int{r.Min.X, r.Min.Y, r.Dx(), r.Dy()} {
			h = binary.LittleEndian.AppendUint16(h, uint16(v))
		}
		a.out.Write(h)
		for y := r.Min.Y; y < r.Max.Y; y++ {
			i := c.PixOffset(r.Min.X, y)
			a.out.Write(c.Pix[i : i+r.Dx()*4])
		}
	}
	a.mu.Lock()
	a.ahead++
	a.mu.Unlock()
	a.out.WriteByte('P')
	if err := a.out.Flush(); err != nil {
		return fmt.Errorf("showing a frame: %w", err)
	}
	a.mu.Lock()
	a.owed = true
	a.tell()
	a.mu.Unlock()
	return nil
}

func (a *app) Ready() <-chan bool { return a.ready }

func (a *app) Buzz(ms int) {
	if a.buzz {
		_, _ = a.out.Write([]byte{'H', byte(min(max(ms, 1), 40))})
		_ = a.out.Flush()
	}
}

func (a *app) Close() { _ = a.conn.Close() }
