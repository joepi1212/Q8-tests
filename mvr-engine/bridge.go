//go:build bridge

package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http/httptest"
	"os"
)

// Private stdin/stdout process interface. No web listener or browser.
func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "Expected state directory")
		os.Exit(2)
	}
	app, e := newApp(os.Args[1])
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		os.Exit(2)
	}
	b, e := io.ReadAll(io.LimitReader(os.Stdin, 20<<20))
	if e != nil {
		os.Exit(2)
	}
	var q Obj
	if json.Unmarshal(b, &q) != nil {
		fmt.Fprintln(os.Stderr, "Invalid request")
		os.Exit(2)
	}
	switch q["action"] {
	case "state", "read", "identity", "capture", "recall", "undo", "delete", "adopt-legacy", "rename":
	default:
		fmt.Fprintln(os.Stderr, "Action not allowed")
		os.Exit(2)
	}
	r := httptest.NewRequest("POST", "http://127.0.0.1:1234/api", bytes.NewReader(b))
	r.Header.Set("X-MVR-Key", app.key)
	resp := httptest.NewRecorder()
	app.handler(resp, r)
	os.Stdout.Write(resp.Body.Bytes())
	if resp.Code != 200 {
		os.Exit(1)
	}
}
