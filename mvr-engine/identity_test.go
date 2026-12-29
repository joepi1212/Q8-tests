package main

import (
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"strconv"
	"strings"
	"testing"
	"time"
)

func TestSerialAnnouncement(t *testing.T) {
	body := fmt.Sprintf(`{"modelId":29974,"SN":"%s","ip":"127.0.0.1","protocols":[{"linkType":"http","port":59371}]}`, researchSN)
	header := make([]byte, 40)
	copy(header, "NOVA")
	packet := append(header, []byte(body)...)
	a, e := parseAnnouncement(packet)
	if e != nil || !matchesResearch(a, 59371) || matchesResearch(a, 56718) {
		t.Fatal(a, e)
	}
	a.Serial = "virtualOther"
	if matchesResearch(a, 59371) {
		t.Fatal("accepted other serial")
	}
	a.Serial = researchSN
	a.IP = "192.168.50.15"
	if matchesResearch(a, 59371) {
		t.Fatal("accepted nonloopback")
	}
}
func TestLoopbackIdentityQuery(t *testing.T) {
	srv, e := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if e != nil {
		t.Fatal(e)
	}
	defer srv.Close()
	go func() {
		b := make([]byte, 2048)
		_, peer, e := srv.ReadFromUDP(b)
		if e != nil {
			return
		}
		header := make([]byte, 40)
		copy(header, "NOVA")
		srv.WriteToUDP(append(header, []byte(fmt.Sprintf(`{"modelId":29974,"SN":"%s","ip":"127.0.0.1","protocols":[{"linkType":"http","port":59371}]}`, researchSN))...), peer)
	}()
	if e := queryResearchAt(srv.LocalAddr().(*net.UDPAddr), 59371, 100*time.Millisecond); e != nil {
		t.Fatal(e)
	}
}
func TestSerialScopedPresetSurvivesPortChangeAndMVR2Isolation(t *testing.T) {
	a, _ := newApp(t.TempDir())
	all := clone(loadFixture())
	other := selectLayers(all, 4096)
	original := selectLayers(all, 4097)
	writes := 0
	makeServer := func() *httptest.Server {
		return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method == "GET" {
				json.NewEncoder(w).Encode(Obj{"code": 0, "data": Obj{"list": all}})
				return
			}
			writes++
			var rows []Obj
			json.NewDecoder(r.Body).Decode(&rows)
			for _, row := range rows {
				for i := range all {
					l := &all[i]
					if l.ID != num(row["layerId"]) {
						continue
					}
					if !safe(*l, 4097) {
						t.Error("non-MVR2 write")
					}
					switch r.URL.Path {
					case "/unico/v1/layers/window":
						l.Window = row["window"].(map[string]any)
					case "/unico/v1/layers/source":
						l.Source = row["source"].(map[string]any)
					case "/unico/v1/layers/border":
						l.Border = row["border"].(map[string]any)
					case "/unico/v1/layers/aspect-ratio":
						l.Aspect = Obj{"aspectRatio": row["aspectRatio"], "locked": row["locked"]}
					case "/unico/v1/layers/umd":
						b, _ := json.Marshal(row["UMD"])
						json.Unmarshal(b, &l.UMD)
					default:
						t.Error("unexpected", r.URL.Path)
					}
				}
			}
			json.NewEncoder(w).Encode(Obj{"code": 0})
		}))
	}
	portOf := func(s *httptest.Server) int {
		_, p, _ := net.SplitHostPort(strings.TrimPrefix(s.URL, "http://"))
		v, _ := strconv.Atoi(p)
		return v
	}
	s1 := makeServer()
	defer s1.Close()
	s2 := makeServer()
	defer s2.Close()
	port := portOf(s1)
	a.verifyIdentity = func(p int) error {
		if p != port {
			return os.ErrInvalid
		}
		return nil
	}
	q := Obj{"action": "capture", "frame": "local", "screen": 4097, "port": port, "name": "MVR2", "project": "P"}
	success(t, call(t, a, q))
	id := a.state.Presets[0].ID
	if a.state.Presets[0].Frame != serialScope {
		t.Fatal("not serial scoped")
	}
	for i := range all {
		if safe(all[i], 4097) {
			all[i].Window["x"] = float64(11)
		}
	}
	changed := selectLayers(all, 4097)
	port = portOf(s2)
	q["port"] = port
	q["action"] = "recall"
	q["id"] = id
	success(t, call(t, a, q))
	if writes == 0 || !equivalent(selectLayers(all, 4097), original) || !equivalent(selectLayers(all, 4096), other) {
		t.Fatal("MVR2 recall or isolation failed")
	}
	q["action"] = "undo"
	success(t, call(t, a, q))
	if !equivalent(selectLayers(all, 4097), changed) || !equivalent(selectLayers(all, 4096), other) {
		t.Fatal("MVR2 undo or isolation failed")
	}
}
