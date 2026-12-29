package screen

import (
	"fmt"
	"image"
	"time"
	"unsafe"

	"golang.org/x/sys/unix"
)

// A panel over an older kernel's framebuffer: paint the page that is not on show, then pan to it.

type fbVar struct {
	xres, yres, xvirtual, yvirtual, xoffset, yoffset, bpp, gray uint32
	red, green, blue, alpha                                     [3]uint32
	rest                                                        [20]uint32
}

type fbFix struct {
	id                [16]byte
	smem              uintptr
	smemLen           uint32
	kind, aux, visual uint32
	xpan, ypan, ywrap uint16
	line              uint32
	mmio              uintptr
	mmioLen, accel    uint32
	caps              uint16
	reserved          [2]uint16
}

type fb struct {
	fd    int
	v     fbVar
	mem   []byte
	pages []page
	at    int
	turn  turn
	swap  bool
	ready chan bool
	done  chan struct{}
	gone  bool
}

func fbCall(fd int, req uintptr, arg unsafe.Pointer) error {
	if _, _, e := unix.Syscall(unix.SYS_IOCTL, uintptr(fd), req, uintptr(arg)); e != 0 {
		return e
	}
	return nil
}

func openFB(l Lease) (Screen, error) {
	fd, err := unix.Open(l.Device, unix.O_RDWR|unix.O_CLOEXEC, 0)
	if err != nil {
		return nil, fmt.Errorf("opening %s: %w", l.Device, err)
	}
	d := &fb{fd: fd, turn: turn(l.Rotation), ready: make(chan bool, 1)}
	fail := func(err error) (Screen, error) { unix.Close(fd); return nil, err }
	var f fbFix
	if err := fbCall(fd, 0x4600, unsafe.Pointer(&d.v)); err != nil {
		return fail(fmt.Errorf("asking the framebuffer: %w", err))
	}
	if err := fbCall(fd, 0x4602, unsafe.Pointer(&f)); err != nil {
		return fail(fmt.Errorf("asking the framebuffer: %w", err))
	}
	if d.v.bpp != 32 || int(d.v.xres) != l.Width || int(d.v.yres) != l.Height {
		return fail(fmt.Errorf("the framebuffer is %d by %d at %d bits", d.v.xres, d.v.yres, d.v.bpp))
	}
	stride := int(f.line)
	if stride == 0 {
		stride = int(d.v.xvirtual) * 4
	}
	one := stride * int(d.v.yres)
	n := min(max(int(d.v.yvirtual/d.v.yres), 1), 2)
	if d.mem, err = unix.Mmap(fd, 0, one*n, unix.PROT_READ|unix.PROT_WRITE, unix.MAP_SHARED); err != nil {
		return fail(fmt.Errorf("mapping the framebuffer: %w", err))
	}
	for i := range n {
		d.pages = append(d.pages, page{pix: words32(d.mem[i*one : (i+1)*one]), stride: stride / 4, whole: true})
	}
	d.at = int(d.v.yoffset / d.v.yres)
	d.swap = d.v.red[0] == 16
	d.ready <- true
	return d, nil
}

func (d *fb) Show(c *image.RGBA, changed []image.Rectangle) error {
	for i := range d.pages {
		d.pages[i].spoil(changed)
	}
	next := (d.at + 1) % len(d.pages)
	d.pages[next].paint(c, d.turn, int(d.v.xres), int(d.v.yres), d.swap)
	d.at = next
	d.v.yoffset = uint32(next) * d.v.yres
	d.v.rest[1] = 0 // activate: now
	if err := fbCall(d.fd, 0x4606, unsafe.Pointer(&d.v)); err != nil {
		return fmt.Errorf("showing a frame: %w", err)
	}
	d.done = make(chan struct{})
	go func(done chan struct{}) {
		defer close(done)
		began, zero := time.Now(), uint32(0)
		// Some drivers wait in the pan, some answer this, and some do neither.
		if err := fbCall(d.fd, 0x40044620, unsafe.Pointer(&zero)); err != nil {
			time.Sleep(16*time.Millisecond - time.Since(began))
		}
		d.ready <- true
	}(d.done)
	return nil
}

func (d *fb) Ready() <-chan bool { return d.ready }
func (d *fb) Buzz(int)           {}

func (d *fb) Close() {
	if d.gone {
		return
	}
	d.gone = true
	if d.done != nil {
		<-d.done
	}
	_ = unix.Munmap(d.mem)
	_ = unix.Close(d.fd)
}
