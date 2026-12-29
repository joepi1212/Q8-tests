package main

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"time"
)

const serialScope = "Local Q8 simulator " + researchSN

// Read-only NOVA discovery datagram captured from PixelFlow. No session token,
// credentials or device-write command is included. Destination is loopback only.
const discoveryQueryHex = "4e4f56410001000000000000000000005900dd3e2969630d000001000000000001000100000047007b22736561726368496e666f223a5b5d2c22616476536561726368496e666f223a7b226272616e64223a7b7d2c2273657269616c223a7b7d2c226d6f64656c4964223a7b7d7d7d"

type announcement struct {
	Model     int    `json:"modelId"`
	Serial    string `json:"SN"`
	IP        string `json:"ip"`
	Name      string `json:"deviceName"`
	Protocols []struct {
		Link string `json:"linkType"`
		Port int    `json:"port"`
	} `json:"protocols"`
}

func parseAnnouncement(b []byte) (announcement, error) {
	var a announcement
	if len(b) < 40 || !bytes.HasPrefix(b, []byte("NOVA")) {
		return a, errors.New("not NOVA discovery")
	}
	i := bytes.IndexByte(b, '{')
	if i != 40 {
		return a, errors.New("unexpected NOVA payload offset")
	}
	if e := json.Unmarshal(b[i:], &a); e != nil {
		return a, e
	}
	if a.Serial == "" || a.Model == 0 {
		return a, errors.New("no device identity")
	}
	return a, nil
}
func (a announcement) httpPort() int {
	for _, p := range a.Protocols {
		if p.Link == "http" {
			return p.Port
		}
	}
	return 0
}
func matchesResearch(a announcement, port int) bool {
	return a.Model == 29974 && a.Serial == researchSN && a.IP == "127.0.0.1" && a.httpPort() == port
}

// Query a local discovery responder; no LAN broadcast or remote addresses.
// Match both the advertised serial and HTTP port. A competing serial on that
// same port is considered ambiguous. Read-only API shape alone is not identity.
func queryResearchAt(addr *net.UDPAddr, port int, timeout time.Duration) error {
	if !addr.IP.Equal(net.IPv4(127, 0, 0, 1)) {
		return errors.New("Non-loopback discovery blocked")
	}
	c, e := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if e != nil {
		return e
	}
	defer c.Close()
	q, _ := hex.DecodeString(discoveryQueryHex)
	if _, e = c.WriteToUDP(q, addr); e != nil {
		return e
	}
	c.SetReadDeadline(time.Now().Add(timeout))
	b := make([]byte, 65535)
	found := false
	for {
		n, from, e := c.ReadFromUDP(b)
		if e != nil {
			if ne, ok := e.(net.Error); ok && ne.Timeout() {
				break
			}
			return e
		}
		if !from.IP.Equal(net.IPv4(127, 0, 0, 1)) {
			continue
		}
		a, e := parseAnnouncement(b[:n])
		if e != nil {
			continue
		}
		if a.httpPort() != port {
			continue
		}
		if !matchesResearch(a, port) {
			return errors.New("Unexpected device identity advertised for this port")
		}
		found = true
	}
	if !found {
		return errors.New("No verified serial advertisement from the original research simulator. Read-only mode; start MVR Research and retry discovery.")
	}
	return nil
}
func verifyLocalResearch(port int) error {
	ports, e := candidatePorts()
	if e != nil {
		return e
	}
	found := false
	for _, p := range ports {
		if p == port {
			found = true
		}
	}
	if !found {
		return fmt.Errorf("Port %d is not an active local nvserver listener", port)
	}
	return queryResearchAt(&net.UDPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 5600}, port, 900*time.Millisecond)
}
