package main

import (
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strconv"
	"strings"
	"testing"
)

func TestWindowsDiscoveryParsing(t *testing.T) {
	pids := nvserverPIDs("\"nvserver.exe\",\"31916\",\"Console\",\"1\",\"30,000 K\"\r\n\"NVSERVER.EXE\",\"42\",\"Console\",\"1\",\"3 K\"\r\n\"other.exe\",\"8\",\"Console\",\"1\",\"3 K\"\r\n")
	if !reflect.DeepEqual(pids, map[int]bool{31916: true, 42: true}) {
		t.Fatal(pids)
	}
	out := `  TCP    [::]:59371    [::]:0    LISTENING    31916
 TCP 127.0.0.1:59371 0.0.0.0:0 LISTENING 31916
 TCP 127.0.0.1:56718 127.0.0.1:22 ESTABLISHED 31916
 TCP 0.0.0.0:32080 0.0.0.0:0 LISTENING 8
 TCP 192.168.0.2:12345 0.0.0.0:0 LISTENING 42
 TCP 0.0.0.0:60000 0.0.0.0:0 ABHÖREN 42
 UDP 0.0.0.0:5600 *:* 31916`
	if got := listeningPorts(out, pids); !reflect.DeepEqual(got, []int{59371, 60000}) {
		t.Fatal(got)
	}
}
func TestDiscoverOnlyUniqueRecognizableAPI(t *testing.T) {
	fixture := loadFixture()
	probe := func(p int) ([]Layer, error) {
		if p == 59371 {
			return fixture, nil
		}
		return nil, errors.New("refused")
	}
	d, e := discoverFrom([]int{56718, 59371}, 4097, probe)
	if e != nil || d.Port != 59371 || len(d.Layers) != 1 {
		t.Fatal(d, e)
	}
	if _, e = discoverFrom([]int{1, 2}, 4096, func(int) ([]Layer, error) { return fixture, nil }); e == nil || !strings.Contains(e.Error(), "Multiple") {
		t.Fatal(e)
	}
	if _, e = discoverFrom([]int{1}, 4096, func(int) ([]Layer, error) { return []Layer{}, nil }); e == nil {
		t.Fatal("empty response accepted")
	}
	if _, e = discoverFrom([]int{56718}, 4096, probe); e == nil {
		t.Fatal("stale port accepted")
	}
}
func TestAdoptLegacyPreservesOldPresetAndSendsNoWrites(t *testing.T) {
	a, _ := newApp(t.TempDir())
	a.state.Presets = []Preset{{ID: "old", Name: "Main", Project: "MVR Research", Frame: "Local simulator :56718", Screen: 4096, Layers: selectLayers(loadFixture(), 4096)}}
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" {
			t.Error("unexpected write")
		}
		json.NewEncoder(w).Encode(Obj{"code": 0, "data": Obj{"list": loadFixture()}})
	}))
	defer s.Close()
	_, p, _ := net.SplitHostPort(strings.TrimPrefix(s.URL, "http://"))
	port, _ := strconv.Atoi(p)
	q := Obj{"action": "adopt-legacy", "frame": "local", "screen": 4096, "id": "old", "project": "MVR Research", "port": port}
	if call(t, a, q).Code == 200 {
		t.Fatal("unverified adoption")
	}
	a.verifyIdentity = func(p int) error {
		if p != port {
			return errors.New("wrong port")
		}
		return nil
	}
	success(t, call(t, a, q))
	if len(a.state.Presets) != 2 || a.state.Presets[0].Frame != "Local simulator :56718" || a.state.Presets[1].Frame != serialScope || !same(a.state.Presets[0].Layers, a.state.Presets[1].Layers) {
		t.Fatal("copy mismatch")
	}
	b, e := newApp(a.dir)
	if e != nil || len(b.state.Presets) != 2 {
		t.Fatal("persistence", e)
	}
}
