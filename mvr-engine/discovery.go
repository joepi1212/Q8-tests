package main

import (
	"context"
	"encoding/csv"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"time"
)

// Discovery is deliberately limited to local nvserver.exe TCP listeners.
// No network scanning, credentials or state-changing requests are used.
func nvserverPIDs(output string) map[int]bool {
	out := map[int]bool{}
	r := csv.NewReader(strings.NewReader(output))
	r.FieldsPerRecord = -1
	records, _ := r.ReadAll()
	for _, fields := range records {
		if len(fields) >= 2 && strings.EqualFold(strings.TrimSpace(fields[0]), "nvserver.exe") {
			if pid, e := strconv.Atoi(strings.TrimSpace(fields[1])); e == nil && pid > 0 {
				out[pid] = true
			}
		}
	}
	return out
}
func listeningPorts(output string, pids map[int]bool) []int {
	found := map[int]bool{}
	for _, line := range strings.Split(output, "\n") {
		f := strings.Fields(line)
		if len(f) != 5 || !strings.EqualFold(f[0], "TCP") {
			continue
		}
		// LISTENING may be localized. A TCP listener in netstat -ano has a
		// zero remote port; established/bound sockets are excluded by remote address.
		rh, rp, e := net.SplitHostPort(f[2])
		if e != nil || rp != "0" || (rh != "0.0.0.0" && rh != "::") {
			continue
		}
		// On localized systems avoid relying on the English state name; if the
		// row is BOUND it has no actual API and will fail the read-only probe.
		pid, e := strconv.Atoi(f[4])
		if e != nil || !pids[pid] {
			continue
		}
		h, p, e := net.SplitHostPort(f[1])
		if e != nil || (h != "127.0.0.1" && h != "0.0.0.0" && h != "::" && h != "::1") {
			continue
		}
		port, e := strconv.Atoi(p)
		if e == nil && port > 0 && port <= 65535 {
			found[port] = true
		}
	}
	ports := []int{}
	for p := range found {
		ports = append(ports, p)
	}
	sort.Ints(ports)
	return ports
}
func candidatePorts() ([]int, error) {
	if runtime.GOOS != "windows" {
		return nil, errors.New("Automatic simulator discovery is available on Windows only; use manual port entry")
	}
	root := os.Getenv("SystemRoot")
	if root == "" {
		return nil, errors.New("Windows SystemRoot unavailable; use manual port entry")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	run := func(name string, args ...string) (string, error) {
		b, e := hiddenCommand(ctx, filepath.Join(root, "System32", name), args...).Output()
		return string(b), e
	}
	tasks, e := run("tasklist.exe", "/FI", "IMAGENAME eq nvserver.exe", "/FO", "CSV", "/NH")
	if e != nil {
		return nil, fmt.Errorf("Could not list nvserver processes: %w", e)
	}
	pids := nvserverPIDs(tasks)
	if len(pids) == 0 {
		return nil, errors.New("PixelFlow nvserver is not running. Open PixelFlow and start MVR Research.")
	}
	sockets, e := run("netstat.exe", "-ano")
	if e != nil {
		return nil, fmt.Errorf("Could not list local TCP listeners: %w", e)
	}
	ports := listeningPorts(sockets, pids)
	if len(ports) == 0 {
		return nil, errors.New("No local nvserver listener found. Start the MVR Research simulator.")
	}
	return ports, nil
}

type Discovery struct {
	Port          int     `json:"port"`
	Verified      bool    `json:"verified"`
	Serial        string  `json:"serial"`
	IdentityError string  `json:"identityError"`
	Layers        []Layer `json:"layers"`
	Candidates    []int   `json:"candidates"`
}

func discoverFrom(ports []int, screen int, probe func(int) ([]Layer, error)) (Discovery, error) {
	// Bound the number of probes even if the process reports many sockets.
	if len(ports) > 32 {
		return Discovery{}, errors.New("Too many nvserver listeners; enter the known port manually")
	}
	type answer struct {
		port   int
		layers []Layer
		err    error
	}
	results := make(chan answer, len(ports))
	for _, p := range ports {
		go func(port int) { ls, e := probe(port); results <- answer{port, ls, e} }(p)
	}
	matches := []answer{}
	for range ports {
		a := <-results
		if a.err != nil {
			continue
		}
		if len(selectLayers(a.layers, 4096))+len(selectLayers(a.layers, 4097)) == 0 {
			continue
		}
		matches = append(matches, a)
	}
	if len(matches) == 0 {
		return Discovery{}, errors.New("No nvserver listener returned recognizable MVR layers. Start the simulator and create a window, or use manual port entry (authorization may be required).")
	}
	sort.Slice(matches, func(i, j int) bool { return matches[i].port < matches[j].port })
	if len(matches) > 1 {
		p := []string{}
		for _, a := range matches {
			p = append(p, strconv.Itoa(a.port))
		}
		return Discovery{}, fmt.Errorf("Multiple Q8-compatible local APIs found (%s). Select the original research simulator port manually; no port was chosen.", strings.Join(p, ", "))
	}
	a := matches[0]
	return Discovery{Port: a.port, Layers: selectLayers(a.layers, screen), Candidates: ports}, nil
}
func discoverLocal(screen int) (Discovery, error) {
	ports, e := candidatePorts()
	if e != nil {
		return Discovery{}, e
	}
	return discoverFrom(ports, screen, func(p int) ([]Layer, error) { return captureLocalTimeout(p, "", 2*time.Second) })
}
