package screen

import (
	"encoding/binary"
	"errors"
	"fmt"
	"image"
	"log/slog"
	"net"
	"os"
	"runtime"
	"time"
	"unsafe"

	"golang.org/x/sys/unix"
)

// A panel over the kernel's DRM: two buffers of ours, and a page flip that the panel makes between two
// of its own refreshes, so no frame is ever seen half drawn. The numbers are the kernel's
// (include/uapi/drm/drm_mode.h); every structure is laid out the same on 32 and 64 bits.

type drmRes struct {
	fbs, crtcs, conns, encs     uint64
	nFbs, nCrtcs, nConns, nEncs uint32
	minW, maxW, minH, maxH      uint32
}

type drmMode struct {
	clock                                         uint32
	hdisplay, hsyncStart, hsyncEnd, htotal, hskew uint16
	vdisplay, vsyncStart, vsyncEnd, vtotal, vscan uint16
	vrefresh, flags, kind                         uint32
	name                                          [32]byte
}

type drmCrtc struct {
	conns                                  uint64
	nConns, id, fb, x, y, gamma, modeValid uint32
	mode                                   drmMode
}

type drmConn struct {
	encs, modes, props, values                          uint64
	nModes, nProps, nEncs, enc, id, kind, kindID, state uint32
	mmW, mmH, subpixel, pad                             uint32
}

type drmEnc struct{ id, kind, crtc, possible, clones uint32 }

type drmDumb struct {
	h, w, bpp, flags, handle, pitch uint32
	size                            uint64
}

type drmMap struct {
	handle, pad uint32
	offset      uint64
}

type drmFB struct{ id, w, h, pitch, bpp, depth, handle uint32 }

type drmFlip struct {
	crtc, fb, flags, reserved uint32
	user                      uint64
}

func drmCall[T any](fd int, nr uintptr, arg *T) error {
	req := uintptr(3)<<30 | unsafe.Sizeof(*arg)<<16 | 'd'<<8 | nr
	for {
		_, _, e := unix.Syscall(unix.SYS_IOCTL, uintptr(fd), req, uintptr(unsafe.Pointer(arg)))
		if e == 0 {
			return nil
		}
		if e != unix.EINTR && e != unix.EAGAIN {
			return e
		}
	}
}

type drm struct {
	fd         int
	seat       net.Conn // closed after the card: it is what kept us its master
	crtc, conn uint32
	mode       drmMode
	turn       turn
	w, h       int
	pages      [2]page
	fbs        [2]drmFB
	maps       [2][]byte
	back       int
	lit        bool // the mode has been set
	ready      chan bool
	flipping   chan struct{} // closed when no flip is awaited
	gone       bool
}

func openDRM(l Lease) (Screen, error) {
	d, err := openCard(l.Device, nil)
	if err == nil {
		if err = d.start(l); err == nil {
			return d, nil
		}
		d.Close()
	}
	if l.Seat == "" {
		return nil, err
	}
	slog.Info("The card is not ours to set, so it is asked for through the seat", "why", err)
	fd, seat, serr := seatCard(l.Seat, l.Device)
	if serr != nil {
		return nil, fmt.Errorf("%w, and the seat: %w", err, serr)
	}
	d = &drm{fd: fd, seat: seat}
	if err = d.start(l); err != nil {
		d.Close()
		return nil, err
	}
	return d, nil
}

func openCard(path string, seat net.Conn) (*drm, error) {
	fd, err := unix.Open(path, unix.O_RDWR|unix.O_CLOEXEC|unix.O_NONBLOCK, 0)
	if err != nil {
		return nil, fmt.Errorf("opening %s: %w", path, err)
	}
	return &drm{fd: fd, seat: seat}, nil
}

func (d *drm) start(l Lease) error {
	d.ready = make(chan bool, 1)
	switch l.Rotation { // the lease's is a Wayland output's, which counts the other way
	case 270:
		d.turn = 90
	case 90:
		d.turn = 270
	default:
		d.turn = turn(l.Rotation)
	}
	if err := d.find(); err != nil {
		return err
	}
	d.w, d.h = int(d.mode.hdisplay), int(d.mode.vdisplay)
	if d.w != l.Width || d.h != l.Height {
		return fmt.Errorf("the panel is %d by %d and %d by %d was said", d.w, d.h, l.Width, l.Height)
	}
	for i := range d.pages {
		dumb := drmDumb{w: uint32(d.w), h: uint32(d.h), bpp: 32}
		if err := drmCall(d.fd, 0xB2, &dumb); err != nil {
			return fmt.Errorf("making a buffer: %w", err)
		}
		d.fbs[i] = drmFB{w: dumb.w, h: dumb.h, pitch: dumb.pitch, bpp: 32, depth: 24, handle: dumb.handle}
		if err := drmCall(d.fd, 0xAE, &d.fbs[i]); err != nil {
			return fmt.Errorf("adding a buffer: %w", err)
		}
		at := drmMap{handle: dumb.handle}
		if err := drmCall(d.fd, 0xB3, &at); err != nil {
			return fmt.Errorf("finding a buffer: %w", err)
		}
		b, err := unix.Mmap(d.fd, int64(at.offset), int(dumb.size), unix.PROT_READ|unix.PROT_WRITE, unix.MAP_SHARED)
		if err != nil {
			return fmt.Errorf("mapping a buffer: %w", err)
		}
		d.maps[i] = b
		d.pages[i] = page{pix: words32(b), stride: int(dumb.pitch) / 4, whole: true}
	}
	// The mode is set here, on a dark page, so that a card we may not drive says so now.
	if err := d.set(0); err != nil {
		return fmt.Errorf("lighting the panel: %w", err)
	}
	d.back = 1
	d.ready <- true
	return nil
}

func (d *drm) find() error {
	var res drmRes
	if err := drmCall(d.fd, 0xA0, &res); err != nil {
		return fmt.Errorf("asking the card: %w", err)
	}
	if res.nConns == 0 || res.nCrtcs == 0 {
		return errors.New("the card has no panel")
	}
	crtcs, conns := make([]uint32, res.nCrtcs), make([]uint32, res.nConns)
	ask := drmRes{nCrtcs: res.nCrtcs, nConns: res.nConns,
		crtcs: uint64(uintptr(unsafe.Pointer(&crtcs[0]))), conns: uint64(uintptr(unsafe.Pointer(&conns[0])))}
	err := drmCall(d.fd, 0xA0, &ask)
	runtime.KeepAlive(crtcs)
	runtime.KeepAlive(conns)
	if err != nil {
		return fmt.Errorf("asking the card: %w", err)
	}
	for _, id := range conns {
		c := drmConn{id: id}
		if drmCall(d.fd, 0xA7, &c) != nil || c.state != 1 || c.nModes == 0 {
			continue
		}
		modes, encs := make([]drmMode, c.nModes), make([]uint32, max(c.nEncs, 1))
		again := drmConn{id: id, nModes: c.nModes, nEncs: c.nEncs,
			modes: uint64(uintptr(unsafe.Pointer(&modes[0]))), encs: uint64(uintptr(unsafe.Pointer(&encs[0])))}
		err := drmCall(d.fd, 0xA7, &again)
		runtime.KeepAlive(modes)
		runtime.KeepAlive(encs)
		if err != nil {
			continue
		}
		d.conn, d.mode = id, modes[0]
		for _, m := range modes {
			if m.kind&8 != 0 { // preferred
				d.mode = m
				break
			}
		}
		enc := drmEnc{id: again.enc}
		if enc.id != 0 && drmCall(d.fd, 0xA6, &enc) == nil && enc.crtc != 0 {
			d.crtc = enc.crtc
			return nil
		}
		for _, e := range encs {
			enc = drmEnc{id: e}
			if e == 0 || drmCall(d.fd, 0xA6, &enc) != nil {
				continue
			}
			for i, crtc := range crtcs {
				if enc.possible&(1<<i) != 0 {
					d.crtc = crtc
					return nil
				}
			}
		}
	}
	return errors.New("the card has no lit panel")
}

func (d *drm) set(n int) error {
	conn := []uint32{d.conn}
	c := drmCrtc{conns: uint64(uintptr(unsafe.Pointer(&conn[0]))), nConns: 1, id: d.crtc, fb: d.fbs[n].id, modeValid: 1, mode: d.mode}
	err := drmCall(d.fd, 0xA2, &c)
	runtime.KeepAlive(conn)
	return err
}

func (d *drm) Show(c *image.RGBA, changed []image.Rectangle) error {
	for i := range d.pages {
		d.pages[i].spoil(changed)
	}
	p := &d.pages[d.back]
	p.paint(c, d.turn, d.w, d.h, true)
	flip := drmFlip{crtc: d.crtc, fb: d.fbs[d.back].id, flags: 1}
	if err := drmCall(d.fd, 0xB0, &flip); err != nil {
		return fmt.Errorf("showing a frame: %w", err)
	}
	d.back ^= 1
	d.flipping = make(chan struct{})
	go d.wait(d.flipping)
	return nil
}

// wait is told by the card when the frame is on the glass.
func (d *drm) wait(done chan struct{}) {
	defer close(done)
	fds := []unix.PollFd{{Fd: int32(d.fd), Events: unix.POLLIN}}
	buf := make([]byte, 1024)
	for end := time.Now().Add(150 * time.Millisecond); time.Now().Before(end); {
		if n, err := unix.Poll(fds, 50); n == 0 || err == unix.EINTR {
			continue
		} else if err != nil {
			break
		}
		if n, _ := unix.Read(d.fd, buf); n >= 8 && binary.LittleEndian.Uint32(buf) == 2 {
			break
		}
	}
	d.ready <- true
}

func (d *drm) Ready() <-chan bool { return d.ready }
func (d *drm) Buzz(int)           {}

func (d *drm) Close() {
	if d.gone {
		return
	}
	d.gone = true
	if d.flipping != nil {
		<-d.flipping
	}
	for _, b := range d.maps {
		if b != nil {
			_ = unix.Munmap(b)
		}
	}
	_ = unix.Close(d.fd)
	if d.seat != nil {
		_ = d.seat.Close()
	}
}

// seatCard asks a seatd for the card: whoever runs the seat opens it, makes it master and hands over
// the descriptor.
func seatCard(path, card string) (int, net.Conn, error) {
	conn, err := net.DialTimeout("unix", path, time.Second)
	if err != nil {
		return -1, nil, err
	}
	c := conn.(*net.UnixConn)
	fail := func(err error) (int, net.Conn, error) { c.Close(); return -1, nil, err }
	_ = c.SetDeadline(time.Now().Add(2 * time.Second))
	send := func(op uint16, body []byte) error {
		b := binary.LittleEndian.AppendUint16(nil, op)
		b = binary.LittleEndian.AppendUint16(b, uint16(len(body)))
		_, err := c.Write(append(b, body...))
		return err
	}
	if err := send(1, nil); err != nil {
		return fail(err)
	}
	name := append([]byte(card), 0)
	if err := send(3, append(binary.LittleEndian.AppendUint16(nil, uint16(len(name))), name...)); err != nil {
		return fail(err)
	}
	var in []byte
	fd := -1
	for {
		for len(in) >= 4 {
			op, n := binary.LittleEndian.Uint16(in), int(binary.LittleEndian.Uint16(in[2:]))
			if len(in) < 4+n {
				break
			}
			in = in[4+n:]
			if op == 0xFFFF {
				return fail(errors.New("the seat refused"))
			}
			if op == 0x8003 && fd >= 0 {
				_ = c.SetDeadline(time.Time{})
				_ = unix.SetNonblock(fd, true)
				go seatDrain(c)
				return fd, c, nil
			}
		}
		buf, oob := make([]byte, 256), make([]byte, 64)
		n, on, _, _, err := c.ReadMsgUnix(buf, oob)
		if err != nil || n == 0 {
			return fail(errors.Join(errors.New("the seat went away"), err))
		}
		in = append(in, buf[:n]...)
		if ms, err := unix.ParseSocketControlMessage(oob[:on]); err == nil {
			for i := range ms {
				if fds, err := unix.ParseUnixRights(&ms[i]); err == nil && len(fds) > 0 {
					fd = fds[0]
				}
			}
		}
	}
}

// seatDrain answers a seat that is being taken away. panel.state says the same, and closes the card.
func seatDrain(c net.Conn) {
	head := make([]byte, 4)
	for {
		if _, err := readFull(c, head); err != nil {
			return
		}
		if n := binary.LittleEndian.Uint16(head[2:]); n > 0 {
			if _, err := readFull(c, make([]byte, n)); err != nil {
				return
			}
		}
		if binary.LittleEndian.Uint16(head) == 0x8005 {
			_, _ = c.Write([]byte{5, 0, 0, 0})
		}
	}
}

func readFull(c net.Conn, b []byte) (int, error) {
	for n := 0; n < len(b); {
		m, err := c.Read(b[n:])
		if err != nil {
			if errors.Is(err, os.ErrDeadlineExceeded) {
				continue
			}
			return n, err
		}
		n += m
	}
	return len(b), nil
}
