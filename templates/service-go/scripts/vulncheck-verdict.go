//go:build ignore

// Platform-owned (spec 277): the verdict of `devbox run audit` from govulncheck's JSON stream.
//
//	go run scripts/vulncheck-verdict.go <govulncheck.jsonl> <ids-file>
//
// A finding gates when its trace starts at a called symbol (trace[0].function is set), as govulncheck's text mode
// does. It is accepted when a CVE or GHSA alias of its OSV entry is in <ids-file> (one accepted id per line).
// Exit 0: no finding outside the accepted list. Exit 1: a finding is left, or a file cannot be read.
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"sort"
	"strings"
)

type osvEntry struct {
	ID      string   `json:"id"`
	Aliases []string `json:"aliases"`
	Summary string   `json:"summary"`
}

type frame struct {
	Module   string `json:"module"`
	Version  string `json:"version"`
	Function string `json:"function"`
}

type finding struct {
	OSV   string  `json:"osv"`
	Trace []frame `json:"trace"`
}

type message struct {
	OSV     *osvEntry `json:"osv"`
	Finding *finding  `json:"finding"`
}

func fail(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "audit: "+format+"\n", args...)
	os.Exit(1)
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: go run scripts/vulncheck-verdict.go <govulncheck.jsonl> <ids-file>")
		os.Exit(2)
	}
	accepted := map[string]bool{}
	idsFile, err := os.Open(os.Args[2])
	if err != nil {
		fail("cannot read the accepted ids: %v", err)
	}
	scanner := bufio.NewScanner(idsFile)
	for scanner.Scan() {
		if id := strings.TrimSpace(scanner.Text()); id != "" {
			accepted[id] = true
		}
	}
	idsFile.Close()

	report, err := os.Open(os.Args[1])
	if err != nil {
		fail("cannot read the govulncheck report: %v", err)
	}
	defer report.Close()

	osvs := map[string]osvEntry{}
	gating := map[string]frame{}
	var order []string
	dec := json.NewDecoder(report)
	for {
		var m message
		if err := dec.Decode(&m); err == io.EOF {
			break
		} else if err != nil {
			fail("cannot read the govulncheck report: %v", err)
		}
		if m.OSV != nil {
			osvs[m.OSV.ID] = *m.OSV
		}
		if m.Finding != nil && len(m.Finding.Trace) > 0 && m.Finding.Trace[0].Function != "" {
			if _, seen := gating[m.Finding.OSV]; !seen {
				gating[m.Finding.OSV] = m.Finding.Trace[0]
				order = append(order, m.Finding.OSV)
			}
		}
	}
	sort.Strings(order)

	left := 0
	for _, id := range order {
		entry := osvs[id]
		var ids []string
		isAccepted := false
		for _, alias := range entry.Aliases {
			if strings.HasPrefix(alias, "CVE-") || strings.HasPrefix(alias, "GHSA-") {
				ids = append(ids, alias)
				if accepted[alias] {
					isAccepted = true
				}
			}
		}
		if isAccepted {
			continue
		}
		left++
		f := gating[id]
		if len(ids) > 0 {
			fmt.Printf("FINDING: %s %s@%s: %s; accept with: %s\n", id, f.Module, f.Version, entry.Summary, strings.Join(ids, ", "))
		} else {
			fmt.Printf("FINDING: %s %s@%s: %s; cannot be accepted: no CVE or GHSA id\n", id, f.Module, f.Version, entry.Summary)
		}
	}
	if left > 0 {
		fmt.Printf("audit: %d finding(s) not accepted; to accept one after a review, add its id to .trivyignore.yaml (statement, expired_at at most 30 days ahead)\n", left)
		os.Exit(1)
	}
	fmt.Println("audit: no finding outside the accepted list")
}
