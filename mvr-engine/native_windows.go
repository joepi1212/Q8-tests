//go:build windows && !bridge

package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"unsafe"
)

var user = syscall.NewLazyDLL("user32.dll")
var gdi = syscall.NewLazyDLL("gdi32.dll")
var kernel = syscall.NewLazyDLL("kernel32.dll")

func u(name string, args ...uintptr) uintptr { v, _, _ := user.NewProc(name).Call(args...); return v }
func g(name string, args ...uintptr) uintptr { v, _, _ := gdi.NewProc(name).Call(args...); return v }
func ptr(p any) uintptr {
	switch v := p.(type) {
	case *uint16:
		return uintptr(unsafe.Pointer(v))
	case *wndClass:
		return uintptr(unsafe.Pointer(v))
	case *message:
		return uintptr(unsafe.Pointer(v))
	case *paint:
		return uintptr(unsafe.Pointer(v))
	case *rect:
		return uintptr(unsafe.Pointer(v))
	}
	return 0
}
func w(s string) *uint16 {
	p, _ := syscall.UTF16PtrFromString(strings.ReplaceAll(s, "\x00", ""))
	return p
}

type point struct{ X, Y int32 }
type rect struct{ L, T, R, B int32 }
type message struct {
	H       uintptr
	Msg     uint32
	W, L    uintptr
	Time    uint32
	P       point
	Private uint32
}
type paint struct {
	DC              uintptr
	Erase           int32
	R               rect
	Restore, Update int32
	Reserved        [32]byte
}
type wndClass struct {
	Size, Style                        uint32
	Proc                               uintptr
	ClsExtra, WndExtra                 int32
	Instance, Icon, Cursor, Background uintptr
	Menu, Class                        *uint16
	IconSmall                          uintptr
}

const (
	idMode     = 100
	idProject  = 101
	idPort     = 102
	idToken    = 103
	idDiscover = 104
	idM1       = 105
	idM2       = 106
	idRead     = 107
	idName     = 108
	idCapture  = 109
	idList     = 110
	idRecall   = 111
	idUndo     = 112
	idAdopt    = 113
	idDelete   = 114
	idDemo     = 115
	idReset    = 116
	idStatus   = 117
	idHeading  = 118
	idLink     = 119
)

const (
	idPrev  = 120
	idNext  = 121
	idPage  = 122
	idEmpty = 123
	rowBase = 200
)
const (
	bg    = 0x1c1511 // COLORREF is BGR
	panel = 0x29201a
	field = 0x3c2f25
	edge  = 0x5a483b
	ink   = 0xf4ede8
	muted = 0xc0ac9c
	blue  = 0x9e5d23
	green = 0x3a5d20
)

var bgBrush, panelBrush, fieldBrush, headerBrush uintptr
var titleFont, boldFont, smallFont uintptr
var page int
var controls = map[int]uintptr{}
var app *App
var hwnd, instance, font uintptr
var screen = 4096
var local = true
var busy = false
var verified = false
var currentPort int
var localLayers []Layer
var displayed []Preset
var pending = make(chan workResult, 1)

type workResult struct {
	action   string
	state    State
	layers   []Layer
	port     int
	verified bool
	message  string
	err      error
	selectID string
}

var uiState State

func text(id int) string {
	h := controls[id]
	n := u("GetWindowTextLengthW", h)
	b := make([]uint16, n+1)
	u("GetWindowTextW", h, uintptr(unsafe.Pointer(&b[0])), n+1)
	return syscall.UTF16ToString(b)
}
func set(id int, s string)                         { u("SetWindowTextW", controls[id], ptr(w(s))) }
func send(id int, m uintptr, a, b uintptr) uintptr { return u("SendMessageW", controls[id], m, a, b) }
func enable(id int, on bool) {
	v := uintptr(0)
	if on {
		v = 1
	}
	u("EnableWindow", controls[id], v)
}
func child(id int, cls, s string, x, y, ww, hh int, style uintptr) {
	h := u("CreateWindowExW", 0, ptr(w(cls)), ptr(w(s)), 0x50000000|style, uintptr(x), uintptr(y), uintptr(ww), uintptr(hh), hwnd, uintptr(id), instance, 0)
	if id != 0 {
		controls[id] = h
	}
	u("SendMessageW", h, 0x30, font, 1)
}
func label(s string, x, y, ww int)          { child(0, "STATIC", s, x, y, ww, 23, 0) }
func button(id int, s string, x, y, ww int) { child(id, "BUTTON", s, x, y, ww, 34, 0x1000b) }
func edit(id int, s string, x, y, ww int, flags uintptr) {
	child(id, "EDIT", s, x, y, ww, 30, 0x00810080|flags)
}
func fontAt(size, weight int) uintptr {
	return g("CreateFontW", uintptr(-size), 0, 0, 0, uintptr(weight), 0, 0, 0, 1, 0, 0, 5, 0, ptr(w("Segoe UI")))
}
func customLabel(id int, s string, x, y, ww, hh int, f uintptr) {
	child(id, "STATIC", s, x, y, ww, hh, 0)
	if id != 0 {
		send(id, 0x30, f, 1)
	}
}
func buildUI() {
	font = fontAt(15, 400)
	titleFont = fontAt(22, 600)
	boldFont = fontAt(15, 600)
	smallFont = fontAt(13, 400)
	customLabel(130, "Q8 Multiviewer Manager", 28, 15, 460, 32, titleFont)
	customLabel(131, "v0.5  /  NATIVE WINDOWS", 790, 23, 250, 24, smallFont)
	customLabel(132, "Frame & multiviewer", 36, 76, 350, 24, boldFont)
	label("Connection mode", 36, 106, 300)
	label("Project name", 370, 106, 230)
	child(idMode, "COMBOBOX", "", 36, 129, 320, 170, 0x00210003)
	send(idMode, 0x143, 0, ptr(w("Local Q8 simulator (experimental)")))
	send(idMode, 0x143, 0, ptr(w("Offline demo")))
	send(idMode, 0x14e, 0, 0)
	edit(idProject, "MVR Research", 370, 129, 230, 0)
	label("Loopback API port", 36, 171, 145)
	label("Authorization (optional)", 200, 171, 250)
	edit(idPort, "", 36, 194, 150, 0)
	edit(idToken, "", 200, 194, 400, 0x20)
	button(idDiscover, "Discover simulator", 36, 236, 180)
	button(idRead, "Refresh / read", 226, 236, 145)
	customLabel(idLink, "Not connected", 382, 241, 220, 34, smallFont)
	button(idM1, "MVR 1", 36, 283, 105)
	button(idM2, "MVR 2", 151, 283, 105)
	customLabel(idHeading, "MVR 1 - layout preview", 270, 291, 330, 22, smallFont)
	edit(idName, "", 36, 652, 325, 0)
	send(idName, 0x1501, 1, ptr(w("Preset name")))
	button(idCapture, "Capture current look", 373, 650, 227)
	button(idDemo, "Demo four windows", 36, 690, 180)
	button(idReset, "Reset demo", 226, 690, 140)
	customLabel(133, "Saved looks", 650, 76, 360, 26, boldFont)
	customLabel(134, "Press Recall beside a saved look. MVR lists are independent.", 650, 106, 385, 38, smallFont)
	customLabel(idEmpty, "No saved looks for this project and MVR.", 650, 160, 385, 44, smallFont)
	for i := 0; i < rowsPerPage; i++ {
		b := rowBase + i*5
		y := 151 + i*84
		customLabel(b, "", 650, y, 220, 24, boldFont)
		customLabel(b+1, "", 650, y+26, 220, 34, smallFont)
		button(b+2, "Recall", 878, y+7, 95)
		button(b+3, "Delete", 980, y+7, 67)
	}
	button(idPrev, "Previous", 650, 584, 95)
	customLabel(idPage, "", 754, 594, 180, 22, smallFont)
	button(idNext, "Next", 952, 584, 95)
	button(idUndo, "Undo last recall", 650, 630, 180)
	customLabel(135, "Match the PixelFlow template before recall. Preview is schematic, not live video.", 650, 678, 396, 48, smallFont)
	customLabel(idStatus, "Starting...", 28, 754, 1020, 45, font)
}
func show(id int, on bool) {
	v := uintptr(0)
	if on {
		v = 5
	}
	u("ShowWindow", controls[id], v)
}
func renderList(id string) {
	displayed = presetList(uiState.Presets, screen, text(idProject), local)
	if id != "" {
		for i, p := range displayed {
			if p.ID == id {
				page = i / rowsPerPage
				break
			}
		}
	}
	if page >= pageCount(len(displayed)) {
		page = pageCount(len(displayed)) - 1
	}
	updateControls()
}
func updateControls() {
	for _, i := range []int{idMode, idProject, idPort, idToken, idDiscover, idM1, idM2, idRead, idName, idCapture, idUndo, idDemo, idReset, idPrev, idNext} {
		enable(i, !busy)
	}
	for _, i := range []int{idPort, idToken, idDiscover} {
		enable(i, !busy && local)
	}
	show(idDemo, !local)
	show(idReset, !local)
	enable(idCapture, !busy && (!local || verified))
	show(idEmpty, len(displayed) == 0)
	for i := 0; i < rowsPerPage; i++ {
		b := rowBase + i*5
		p, ok := rowPreset(displayed, page, i)
		for j := 0; j < 4; j++ {
			show(b+j, ok)
		}
		if !ok {
			continue
		}
		set(b, p.Name)
		desc := fmt.Sprintf("%d windows", len(p.Layers))
		recall, adopt := rowActions(p, local, verified, busy)
		legacy := local && strings.HasPrefix(p.Frame, localScope)
		if legacy {
			desc += " | Legacy"
			set(b+2, "Adopt")
		} else {
			set(b+2, "Recall")
			if local && verified && p.Frame == serialScope && equivalent(localLayers, p.Layers) || !local && uiState.Active[screen] == p.ID {
				desc += " | Matches view"
			}
		}
		set(b+1, desc)
		enable(b+2, recall || adopt)
		enable(b+3, !busy)
	}
	set(idPage, fmt.Sprintf("Page %d / %d  (%d looks)", page+1, pageCount(len(displayed)), len(displayed)))
	enable(idPrev, !busy && page > 0)
	enable(idNext, !busy && page+1 < pageCount(len(displayed)))
	r, has := uiState.LocalRecovery[screen]
	_, off := uiState.Recovery[screen]
	enable(idUndo, !busy && ((!local && off) || (local && verified && has && r.Frame == serialScope && r.Project == text(idProject))))
	if !local {
		set(idLink, "Offline demo")
	} else if verified {
		set(idLink, fmt.Sprintf("API connected | %d", currentPort))
	} else {
		set(idLink, "Not verified - read only")
	}
	set(idHeading, fmt.Sprintf("MVR %d - layout preview", screen-4095))
	u("InvalidateRect", hwnd, 0, 1)
	for _, i := range []int{idM1, idM2, idLink} {
		u("InvalidateRect", controls[i], 0, 1)
	}
}
func invoke(q Obj) (json.RawMessage, State, error) {
	b, _ := json.Marshal(q)
	r := httptest.NewRequest("POST", "http://127.0.0.1:1234/api", bytes.NewReader(b))
	r.Header.Set("X-MVR-Key", app.key)
	resp := httptest.NewRecorder()
	app.handler(resp, r)
	var out struct {
		State  State
		Result json.RawMessage
		Error  string
	}
	e := json.Unmarshal(resp.Body.Bytes(), &out)
	if e != nil {
		return nil, State{}, e
	}
	if resp.Code != 200 {
		return nil, State{}, fmt.Errorf("%s", out.Error)
	}
	return out.Result, out.State, nil
}
func start(action string) { startPreset(action, Preset{}) }
func startPreset(action string, p Preset) {
	if busy {
		return
	}
	project := text(idProject)
	name := text(idName)
	token := text(idToken)
	port, _ := strconv.Atoi(text(idPort))
	sc := screen
	isLocal := local
	known := verified
	busy = true
	set(idStatus, "Working: "+action+" ...")
	updateControls()
	go func() {
		r := workResult{action: action, port: port, verified: known, selectID: p.ID}
		q := Obj{"action": action, "screen": sc, "project": project, "name": name, "port": port, "token": token, "id": p.ID, "frame": "demo"}
		if isLocal {
			q["frame"] = "local"
		}
		if action == "discover" || action == "read" {
			if !isLocal {
				q["action"] = "state"
				_, r.state, r.err = invoke(q)
				r.message = "Offline demo ready."
			} else {
				var d Discovery
				var e error
				if action == "read" && port > 0 {
					all, er := captureLocal(port, token)
					if er == nil {
						d = Discovery{Port: port, Layers: selectLayers(all, sc)}
					} else if token == "" {
						d, e = discoverLocal(sc)
					} else {
						e = er
					}
				} else {
					d, e = discoverLocal(sc)
				}
				r.verified = false
				if e == nil {
					r.port = d.Port
					r.layers = d.Layers
					if e = app.verifyIdentity(d.Port); e == nil {
						r.verified = true
						r.message = fmt.Sprintf("Connected to verified research simulator. MVR %d: %d windows.", sc-4095, len(d.Layers))
					} else {
						r.message = "Read-only: " + e.Error()
					}
				} else {
					r.err = e
				}
				q["action"] = "state"
				_, r.state, _ = invoke(q)
			}
		} else {
			data, st, e := invoke(q)
			r.state = st
			r.err = e
			if e == nil {
				switch action {
				case "capture", "adopt-legacy":
					var saved Preset
					json.Unmarshal(data, &saved)
					r.selectID = saved.ID
					if action == "capture" {
						r.layers = saved.Layers
						r.message = "Saved " + saved.Name
					} else {
						r.message = "Legacy preset copied to simulator serial. Original preserved."
					}
				case "recall", "undo":
					if isLocal {
						json.Unmarshal(data, &r.layers)
					}
					r.message = "Read-back verified for supported properties."
				case "delete":
					r.message = "Preset deleted."
				default:
					r.message = "Offline look updated."
				}
			} else {
				q["action"] = "state"
				_, r.state, _ = invoke(q)
			}
		}
		pending <- r
		u("PostMessageW", hwnd, 0x8001, 0, 0)
	}()
}
func complete() {
	r := <-pending
	busy = false
	uiState = r.state
	if r.action == "discover" || r.action == "read" {
		verified = r.verified
		currentPort = r.port
		if r.port > 0 {
			set(idPort, strconv.Itoa(r.port))
		}
		localLayers = r.layers
	} else if r.err == nil && local && (r.action == "capture" || r.action == "recall" || r.action == "undo") {
		localLayers = r.layers
	}
	if r.err != nil {
		set(idStatus, "Stopped: "+r.err.Error())
		if local && r.action != "delete" {
			verified = false
		}
	} else {
		set(idStatus, r.message)
		if r.action == "capture" {
			set(idName, "")
		}
	}
	renderList(r.selectID)
}
func paintUI(h uintptr) {
	var ps paint
	dc := u("BeginPaint", h, ptr(&ps))
	defer u("EndPaint", h, ptr(&ps))
	fill := func(r rect, c uintptr) {
		b := g("CreateSolidBrush", c)
		u("FillRect", dc, ptr(&r), b)
		g("DeleteObject", b)
	}
	fill(rect{0, 0, 1080, 57}, 0x2b221c)
	fill(rect{20, 64, 616, 735}, panel)
	fill(rect{634, 64, 1063, 735}, panel)
	fill(rect{36, 329, 600, 646}, 0x120c08)
	for i := 0; i < rowsPerPage; i++ {
		if _, ok := rowPreset(displayed, page, i); ok {
			y := int32(227 + i*84)
			fill(rect{650, y, 1047, y + 1}, 0x4b3d32)
		}
	}
	ls := localLayers
	if !local {
		ls = selectLayers(uiState.Sim, screen)
	}
	g("SetBkMode", dc, 1)
	g("SetTextColor", dc, 0x00ffffff)
	g("SelectObject", dc, font)
	for _, l := range ls {
		x := num(l.Window["x"])
		y := num(l.Window["y"])
		ww := num(l.Window["width"])
		hh := num(l.Window["height"])
		a := rect{int32(36 + x*564/1920), int32(329 + y*317/1080), int32(36 + (x+ww)*564/1920), int32(329 + (y+hh)*317/1080)}
		if a.L < 36 {
			a.L = 36
		}
		if a.T < 329 {
			a.T = 329
		}
		if a.R > 600 {
			a.R = 600
		}
		if a.B > 646 {
			a.B = 646
		}
		if a.L >= a.R || a.T >= a.B {
			continue
		}
		bc := uintptr(0xb49378)
		if c, ok := l.Border["color"].(map[string]any); ok && num(l.Border["enable"]) != 0 {
			bc = uintptr(num(c["R"])&255 | (num(c["G"])&255)<<8 | (num(c["B"])&255)<<16)
		}
		fill(a, bc)
		a.L++
		a.T++
		a.R--
		a.B--
		fill(a, 0x4d3926)
		name := fmt.Sprintf("Source %v", sourcePair(l)["sourceId"])
		for _, v := range l.UMD {
			if num(v["area"]) == 2 {
				if s, ok := v["name"].(string); ok && s != "" {
					name = s
				}
				break
			}
		}
		u("DrawTextW", dc, ptr(w(name)), ^uintptr(0), ptr(&a), 0x00008025)
	}
}

type drawItem struct {
	Type, ID, Item, Action, State uint32
	H, DC                         uintptr
	R                             rect
	Data                          uintptr
}

func drawButton(d *drawItem) {
	id := int(d.ID)
	c := uintptr(field)
	fg := uintptr(ink)
	border := uintptr(edge)
	if id == idDiscover || id == idCapture || (id >= rowBase && (id-rowBase)%5 == 2) {
		c = blue
		border = 0xc67f39
	}
	if id == idM1 && screen == 4096 || id == idM2 && screen == 4097 {
		c = green
		border = 0x62983b
	}
	if id >= rowBase && (id-rowBase)%5 == 3 {
		fg = 0xb0b0ff
	}
	if d.State&4 != 0 {
		c = 0x332a23
		fg = 0x756c63
		border = 0x42382f
	} else if d.State&1 != 0 {
		c = 0x5b4635
	}
	u("FillRect", d.DC, ptr(&d.R), panelBrush)
	brush := g("CreateSolidBrush", c)
	pen := g("CreatePen", 0, 1, border)
	oldb := g("SelectObject", d.DC, brush)
	oldp := g("SelectObject", d.DC, pen)
	r := d.R
	g("RoundRect", d.DC, uintptr(r.L), uintptr(r.T), uintptr(r.R), uintptr(r.B), 8, 8)
	g("SelectObject", d.DC, oldb)
	g("SelectObject", d.DC, oldp)
	g("DeleteObject", brush)
	g("DeleteObject", pen)
	g("SetBkMode", d.DC, 1)
	g("SetTextColor", d.DC, fg)
	oldf := g("SelectObject", d.DC, font)
	u("DrawTextW", d.DC, ptr(w(text(id))), ^uintptr(0), ptr(&r), 0x00008025)
	g("SelectObject", d.DC, oldf)
	if d.State&0x10 != 0 {
		r.L += 4
		r.R -= 4
		r.T += 4
		r.B -= 4
		u("DrawFocusRect", d.DC, ptr(&r))
	}
}
func wndProc(h uintptr, m uint32, wp, lp uintptr) uintptr {
	switch m {
	case 0x002b: // WM_DRAWITEM, native owner-drawn buttons
		d := (*drawItem)(unsafe.Pointer(lp))
		if d != nil && d.Type == 4 {
			drawButton(d)
			return 1
		}
	case 0x0133, 0x0134: // edit, list/combo colors
		g("SetTextColor", wp, ink)
		g("SetBkColor", wp, field)
		return fieldBrush
	case 0x0138: // labels and disabled edits
		fg := uintptr(muted)
		brush := panelBrush
		back := uintptr(panel)
		if lp == controls[130] || lp == controls[131] {
			brush = headerBrush
			back = 0x2b221c
			fg = ink
		}
		if lp == controls[idStatus] {
			brush = bgBrush
			back = bg
			fg = ink
		}
		if lp == controls[idPort] || lp == controls[idToken] || lp == controls[idProject] || lp == controls[idName] {
			brush = fieldBrush
			back = field
		}
		if lp == controls[132] || lp == controls[133] {
			fg = ink
		}
		if lp == controls[idLink] {
			if verified {
				fg = 0xacef86
			} else if local {
				fg = 0xb0b0ff
			}
		}
		for i := 0; i < rowsPerPage; i++ {
			if lp == controls[rowBase+i*5] {
				fg = ink
			}
		}
		g("SetTextColor", wp, fg)
		g("SetBkColor", wp, back)
		g("SetBkMode", wp, 1)
		return brush
	case 0x000f:
		paintUI(h)
		return 0
	case 0x8001:
		complete()
		return 0
	case 0x0111:
		id := int(wp & 0xffff)
		code := int(wp >> 16 & 0xffff)
		if busy {
			return 0
		}
		if id >= rowBase && id < rowBase+rowsPerPage*5 && code == 0 {
			row, action := (id-rowBase)/5, (id-rowBase)%5
			p, ok := rowPreset(displayed, page, row)
			if !ok {
				return 0
			}
			recall, adopt := rowActions(p, local, verified, busy)
			if action == 2 {
				if recall {
					startPreset("recall", p)
				} else if adopt {
					startPreset("adopt-legacy", p)
				}
			}
			if action == 3 && u("MessageBoxW", h, ptr(w("Delete saved preset: "+p.Name+"?")), ptr(w("Delete preset")), 0x24) == 6 {
				startPreset("delete", p)
			}
			return 0
		}
		switch id {
		case idPrev:
			if page > 0 {
				page--
				updateControls()
			}
		case idNext:
			if page+1 < pageCount(len(displayed)) {
				page++
				updateControls()
			}
		case idMode:
			if code == 1 {
				page = 0
				local = send(idMode, 0x147, 0, 0) == 0
				verified = false
				localLayers = nil
				renderList("")
				if local {
					start("discover")
				} else {
					start("read")
				}
			}
		case idProject:
			if code == 0x300 {
				page = 0
				renderList("")
			}
		case idPort:
			if code == 0x300 {
				if p, _ := strconv.Atoi(text(idPort)); p != currentPort {
					verified = false
					localLayers = nil
					updateControls()
				}
			}
		case idM1, idM2:
			if code != 0 {
				return 0
			}
			page = 0
			screen = 4096
			if id == idM2 {
				screen = 4097
			}
			localLayers = nil
			renderList("")
			start("read")
		case idDiscover:
			start("discover")
		case idRead:
			start("read")
		case idCapture:
			start("capture")
		case idUndo:
			start("undo")
		case idDemo:
			start("demo")
		case idReset:
			start("reset")
		}
		return 0
	case 0x10:
		if busy {
			return 0
		}
		u("DestroyWindow", h)
		return 0
	case 2:
		u("PostQuitMessage", 0)
		return 0
	}
	return u("DefWindowProcW", h, uintptr(m), wp, lp)
}
func main() {
	runtime.LockOSThread()
	dir, e := os.UserConfigDir()
	if e == nil {
		app, e = newApp(filepath.Join(dir, "Q8MultiviewerManager"))
	}
	if e != nil {
		u("MessageBoxW", 0, ptr(w(e.Error())), ptr(w("Q8 Multiviewer Manager")), 0x10)
		return
	}
	uiState = clone(app.state)
	instance, _, _ = kernel.NewProc("GetModuleHandleW").Call(0)
	bgBrush = g("CreateSolidBrush", bg)
	panelBrush = g("CreateSolidBrush", panel)
	fieldBrush = g("CreateSolidBrush", field)
	headerBrush = g("CreateSolidBrush", 0x2b221c)
	class := w("Q8MVRNativeV05")
	wc := wndClass{Size: uint32(unsafe.Sizeof(wndClass{})), Proc: syscall.NewCallback(wndProc), Instance: instance, Cursor: u("LoadCursorW", 0, 32512), Background: bgBrush, Class: class}
	if u("RegisterClassExW", ptr(&wc)) == 0 {
		return
	}
	hwnd = u("CreateWindowExW", 0, ptr(class), ptr(w("Q8 Multiviewer Manager v0.5")), 0x02ca0000, 50, 30, 1100, 844, 0, 0, instance, 0)
	if hwnd == 0 {
		return
	}
	// Request dark title bar on supported Windows versions; fallback is normal native chrome.
	dwm := syscall.NewLazyDLL("dwmapi.dll").NewProc("DwmSetWindowAttribute")
	if dwm.Find() == nil {
		v := uint32(1)
		dwm.Call(hwnd, 20, uintptr(unsafe.Pointer(&v)), 4)
	}
	buildUI()
	renderList("")
	u("ShowWindow", hwnd, 5)
	u("UpdateWindow", hwnd)
	start("discover")
	var msg message
	for {
		r := int32(u("GetMessageW", ptr(&msg), 0, 0, 0))
		if r <= 0 {
			break
		}
		if u("IsDialogMessageW", hwnd, ptr(&msg)) == 0 {
			u("TranslateMessage", ptr(&msg))
			u("DispatchMessageW", ptr(&msg))
		}
	}
}
