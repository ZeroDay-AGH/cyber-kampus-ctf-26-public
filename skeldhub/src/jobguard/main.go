// jobguard: a tiny Docker API policy proxy between act_runner and the host Docker daemon.
//
// The runner never sees the real Docker socket. Every request goes through here:
//   - only the endpoints act needs are allowed,
//   - container create requests are rewritten so job containers ALWAYS run with
//     gVisor, no capabilities, resource limits, the isolated job network and an
//     allowlisted image - no matter what the workflow file asks for,
//   - per-container / per-exec / per-volume calls only work on objects jobguard created.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const ownerLabel = "skeldhub.jobguard"

// act names job containers and their volumes GITEA-ACTIONS-TASK-<id>_...
const jobPrefix = "GITEA-ACTIONS-TASK-"

type config struct {
	listen    string
	upstream  string
	runtime   string
	network   string
	images    []string
	memory    int64
	nanoCPUs  int64
	pids      int64
	tmpfsSize int64
}

var cfg config

func envOr(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func envInt(k string, def int64) int64 {
	v := os.Getenv(k)
	if v == "" {
		return def
	}
	n, err := strconv.ParseInt(v, 10, 64)
	if err != nil {
		log.Fatalf("bad %s=%q: %v", k, v, err)
	}
	return n
}

func envFloat(k string, def float64) float64 {
	v := os.Getenv(k)
	if v == "" {
		return def
	}
	f, err := strconv.ParseFloat(v, 64)
	if err != nil || f <= 0 {
		log.Fatalf("bad %s=%q", k, v)
	}
	return f
}

// ---------- upstream client ----------

var upstream *http.Client

func upstreamJSON(ctx context.Context, path string, out any) (int, error) {
	req, _ := http.NewRequestWithContext(ctx, http.MethodGet, "http://docker"+path, nil)
	resp, err := upstream.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return resp.StatusCode, nil
	}
	return resp.StatusCode, json.NewDecoder(resp.Body).Decode(out)
}

func containerOwned(ctx context.Context, id string) bool {
	var c struct {
		Config struct {
			Labels map[string]string
		}
	}
	code, err := upstreamJSON(ctx, "/containers/"+url.PathEscape(id)+"/json", &c)
	return err == nil && code == http.StatusOK && c.Config.Labels[ownerLabel] == "1"
}

func execOwned(ctx context.Context, id string) bool {
	var e struct{ ContainerID string }
	code, err := upstreamJSON(ctx, "/exec/"+url.PathEscape(id)+"/json", &e)
	return err == nil && code == http.StatusOK && containerOwned(ctx, e.ContainerID)
}

// ---------- routing ----------

var (
	versionPrefix = regexp.MustCompile(`^/v[0-9]+\.[0-9]+`)
	reContainerOp = regexp.MustCompile(`^/containers/([^/]+)/(json|start|stop|kill|wait|attach|resize|archive|exec|logs)$`)
	reContainer   = regexp.MustCompile(`^/containers/([^/]+)$`)
	reExecOp      = regexp.MustCompile(`^/exec/([^/]+)/(start|resize|json)$`)
	reImage       = regexp.MustCompile(`^/images/(.+)/json$`)
	reVolume      = regexp.MustCompile(`^/volumes/([^/]+)$`)
	reNetwork     = regexp.MustCompile(`^/networks/([^/]+)$`)
)

type deny string

func (d deny) Error() string { return string(d) }

// authorize returns nil if the request may be forwarded (possibly after rewriting r.Body).
func authorize(r *http.Request) error {
	p := versionPrefix.ReplaceAllString(r.URL.Path, "")
	m := r.Method
	ctx := r.Context()

	switch {
	case p == "/_ping" && (m == http.MethodGet || m == http.MethodHead),
		p == "/version" && m == http.MethodGet,
		p == "/info" && m == http.MethodGet:
		return nil

	case reImage.MatchString(p) && m == http.MethodGet:
		return nil

	case p == "/containers/create" && m == http.MethodPost:
		return rewriteCreate(r)

	case p == "/containers/json" && m == http.MethodGet:
		// act looks for leftover job containers by name; only ever show ours,
		// never the other challenges' containers on this host.
		return addFilter(r, "label", ownerLabel+"=1")

	case p == "/volumes" && m == http.MethodGet:
		// act lists volumes to clean up the job's own ones; hide everything else.
		return addFilter(r, "name", jobPrefix)

	case reContainerOp.MatchString(p):
		id := reContainerOp.FindStringSubmatch(p)[1]
		if !containerOwned(ctx, id) {
			return deny("container not managed by jobguard: " + id)
		}
		return nil

	case reContainer.MatchString(p) && m == http.MethodDelete:
		id := reContainer.FindStringSubmatch(p)[1]
		if !containerOwned(ctx, id) {
			return deny("container not managed by jobguard: " + id)
		}
		return nil

	case reExecOp.MatchString(p):
		id := reExecOp.FindStringSubmatch(p)[1]
		if !execOwned(ctx, id) {
			return deny("exec not managed by jobguard: " + id)
		}
		return nil

	case reVolume.MatchString(p) && (m == http.MethodGet || m == http.MethodDelete):
		name := reVolume.FindStringSubmatch(p)[1]
		if !strings.HasPrefix(name, jobPrefix) {
			return deny("volume not managed by jobguard: " + name)
		}
		return nil

	case reNetwork.MatchString(p) && m == http.MethodGet:
		if reNetwork.FindStringSubmatch(p)[1] != cfg.network {
			return deny("only the job network may be inspected")
		}
		return nil
	}
	return deny(fmt.Sprintf("endpoint not allowed: %s %s", m, p))
}

// addFilter forces an extra Docker list filter, so list calls only return jobguard's objects.
// Any filter the client already set under the same key is dropped (same-key values are ORed
// by Docker, which would widen the result again).
func addFilter(r *http.Request, key, value string) error {
	q := r.URL.Query()
	filters := map[string]map[string]bool{}
	if f := q.Get("filters"); f != "" {
		if err := json.Unmarshal([]byte(f), &filters); err != nil {
			return deny("bad filters")
		}
	}
	filters[key] = map[string]bool{value: true}
	b, _ := json.Marshal(filters)
	q.Set("filters", string(b))
	r.URL.RawQuery = q.Encode()
	return nil
}

// ---------- container create policy ----------

// HostConfig keys copied through unchanged (when set). Everything else must be
// unset/zero or one of the keys jobguard overwrites below. Note StorageOpt is not
// allowed, so nobody can raise the per-container disk limit set in dind/daemon.json.
var hostConfigPassthrough = map[string]bool{
	"AutoRemove": true, "Init": true, "Tmpfs": true, "ShmSize": true,
	"Dns": true, "DnsOptions": true, "DnsSearch": true, "GroupAdd": true,
	"ReadonlyRootfs": true, "ConsoleSize": true,
}

// HostConfig keys that jobguard always sets itself (requested values are ignored).
var hostConfigEnforced = map[string]bool{
	"Runtime": true, "NetworkMode": true, "CapDrop": true, "SecurityOpt": true,
	"Memory": true, "MemorySwap": true, "NanoCpus": true, "PidsLimit": true,
	"RestartPolicy": true, "Mounts": true, "LogConfig": true, "Privileged": true,
	"CapAdd": true, "Binds": true,
	// act always sends this one when a workflow sets container.options; dropping it
	// just means the daemon default.
	"MemorySwappiness": true,
}

func isZero(v any) bool {
	switch x := v.(type) {
	case nil:
		return true
	case bool:
		return !x
	case string:
		return x == ""
	case float64:
		return x == 0
	case []any:
		return len(x) == 0
	case map[string]any:
		for _, vv := range x {
			if !isZero(vv) {
				return false
			}
		}
		return true
	}
	return false
}

func imageAllowed(img string) bool {
	for _, a := range cfg.images {
		if img == a {
			return true
		}
	}
	return false
}

func rewriteCreate(r *http.Request) error {
	name := r.URL.Query().Get("name")
	if !strings.HasPrefix(name, jobPrefix) {
		return deny("container name must start with " + jobPrefix)
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, 1<<20))
	if err != nil {
		return err
	}
	r.Body.Close()

	var body map[string]any
	if err := json.Unmarshal(raw, &body); err != nil {
		return deny("bad create body")
	}

	img, _ := body["Image"].(string)
	if !imageAllowed(img) {
		return deny("image not allowed: " + img)
	}

	labels, _ := body["Labels"].(map[string]any)
	if labels == nil {
		labels = map[string]any{}
	}
	labels[ownerLabel] = "1"
	body["Labels"] = labels

	hc, _ := body["HostConfig"].(map[string]any)
	if hc == nil {
		hc = map[string]any{}
	}
	out := map[string]any{}
	for k, v := range hc {
		switch {
		case hostConfigPassthrough[k]:
			out[k] = v
		case hostConfigEnforced[k]:
		case isZero(v):
		default:
			return deny("HostConfig." + k + " is not allowed")
		}
	}

	if priv, _ := hc["Privileged"].(bool); priv {
		return deny("privileged containers are not allowed")
	}
	if !isZero(hc["CapAdd"]) {
		return deny("CapAdd is not allowed")
	}
	if !isZero(hc["Binds"]) {
		return deny("bind mounts are not allowed")
	}

	// Mounts: only this job's own volumes. The shared act toolcache volume would let
	// one player's job leave files for another player's job, so it becomes a tmpfs.
	var mounts []any
	if ms, ok := hc["Mounts"].([]any); ok {
		for _, mi := range ms {
			mnt, _ := mi.(map[string]any)
			typ, _ := mnt["Type"].(string)
			src, _ := mnt["Source"].(string)
			tgt, _ := mnt["Target"].(string)
			switch {
			case typ == "tmpfs":
				mounts = append(mounts, map[string]any{"Type": "tmpfs", "Target": tgt,
					"TmpfsOptions": map[string]any{"SizeBytes": cfg.tmpfsSize}})
			case typ == "volume" && src == "act-toolcache":
				mounts = append(mounts, map[string]any{"Type": "tmpfs", "Target": tgt,
					"TmpfsOptions": map[string]any{"SizeBytes": cfg.tmpfsSize}})
			case typ == "volume" && (src == name || src == name+"-env"):
				if !isZero(mnt["VolumeOptions"]) {
					if vo, _ := mnt["VolumeOptions"].(map[string]any); !isZero(vo["DriverConfig"]) {
						return deny("volume driver options are not allowed")
					}
				}
				mounts = append(mounts, map[string]any{"Type": "volume", "Source": src, "Target": tgt,
					"ReadOnly": mnt["ReadOnly"]})
			default:
				return deny(fmt.Sprintf("mount not allowed: type=%q source=%q", typ, src))
			}
		}
	}

	out["Mounts"] = mounts
	out["Runtime"] = cfg.runtime
	out["NetworkMode"] = cfg.network
	out["Privileged"] = false
	out["CapDrop"] = []string{"ALL"}
	out["SecurityOpt"] = []string{"no-new-privileges:true"}
	out["Memory"] = cfg.memory
	out["MemorySwap"] = cfg.memory
	out["NanoCpus"] = cfg.nanoCPUs
	out["PidsLimit"] = cfg.pids
	out["RestartPolicy"] = map[string]any{"Name": "no"}
	if s, _ := out["ShmSize"].(float64); s > float64(cfg.tmpfsSize) {
		out["ShmSize"] = cfg.tmpfsSize
	}
	body["HostConfig"] = out

	// Only the job network, with whatever endpoint settings act asked for on it.
	var ep any = map[string]any{}
	if nc, ok := body["NetworkingConfig"].(map[string]any); ok {
		if eps, ok := nc["EndpointsConfig"].(map[string]any); ok {
			for k, v := range eps {
				if k != cfg.network && k != "" {
					return deny("network not allowed: " + k)
				}
				if v != nil {
					ep = v
				}
			}
		}
	}
	if m, ok := ep.(map[string]any); ok {
		// no static IPs / MACs / links
		delete(m, "IPAMConfig")
		delete(m, "Links")
		delete(m, "MacAddress")
		delete(m, "DriverOpts")
	}
	body["NetworkingConfig"] = map[string]any{"EndpointsConfig": map[string]any{cfg.network: ep}}

	newRaw, err := json.Marshal(body)
	if err != nil {
		return err
	}
	r.Body = io.NopCloser(bytes.NewReader(newRaw))
	r.ContentLength = int64(len(newRaw))
	r.Header.Set("Content-Length", strconv.Itoa(len(newRaw)))
	log.Printf("create %s image=%s runtime=%s network=%s", name, img, cfg.runtime, cfg.network)
	return nil
}

// ---------- main ----------

func main() {
	log.SetFlags(log.LstdFlags | log.LUTC)
	cfg = config{
		listen:    envOr("JOBGUARD_LISTEN", ":2375"),
		upstream:  envOr("JOBGUARD_UPSTREAM", "/var/run/docker.sock"),
		runtime:   envOr("JOBGUARD_RUNTIME", "runsc"),
		network:   envOr("JOBGUARD_NETWORK", "skeld-jobs"),
		images:    strings.Split(envOr("JOBGUARD_IMAGES", "skeld-job:1"), ","),
		memory:    envInt("JOBGUARD_MEMORY_MB", 256) << 20,
		nanoCPUs:  int64(envFloat("JOBGUARD_CPUS", 0.5) * 1e9),
		pids:      envInt("JOBGUARD_PIDS", 128),
		tmpfsSize: envInt("JOBGUARD_TMPFS_BYTES", 64<<20),
	}

	dial := func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{}).DialContext(ctx, "unix", cfg.upstream)
	}
	transport := &http.Transport{DialContext: dial, MaxIdleConns: 32, IdleConnTimeout: 30 * time.Second}
	upstream = &http.Client{Transport: transport, Timeout: 10 * time.Second}

	// Refuse to start if the sandbox runtime or the job network is missing:
	// silently falling back to runc would defeat the whole point.
	var info struct{ Runtimes map[string]any }
	if _, err := upstreamJSON(context.Background(), "/info", &info); err != nil {
		log.Fatalf("cannot reach docker at %s: %v", cfg.upstream, err)
	}
	if _, ok := info.Runtimes[cfg.runtime]; !ok {
		log.Fatalf("docker runtime %q is not installed (run host-setup/install-gvisor.sh)", cfg.runtime)
	}
	var netInfo struct {
		Internal bool
	}
	code, err := upstreamJSON(context.Background(), "/networks/"+cfg.network, &netInfo)
	if err != nil || code != http.StatusOK {
		log.Fatalf("job network %q not found (code %d, err %v)", cfg.network, code, err)
	}
	if !netInfo.Internal {
		log.Fatalf("job network %q must be internal", cfg.network)
	}
	if cfg.runtime != "runsc" {
		log.Printf("WARNING: job runtime is %q, not gVisor. Never use this in production.", cfg.runtime)
	}

	proxy := &httputil.ReverseProxy{
		Rewrite: func(pr *httputil.ProxyRequest) {
			pr.Out.URL.Scheme = "http"
			pr.Out.URL.Host = "docker"
			pr.Out.Host = "docker"
		},
		Transport:     transport,
		FlushInterval: -1, // stream logs / attach output immediately
	}

	debug := os.Getenv("JOBGUARD_DEBUG") != ""
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if err := authorize(r); err != nil {
			log.Printf("DENY %s %s: %v", r.Method, r.URL.Path, err)
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusForbidden)
			json.NewEncoder(w).Encode(map[string]string{"message": "jobguard: " + err.Error()})
			return
		}
		if debug {
			log.Printf("allow %s %s?%s", r.Method, r.URL.Path, r.URL.RawQuery)
		}
		proxy.ServeHTTP(w, r)
	})

	log.Printf("jobguard listening on %s -> %s (runtime=%s network=%s images=%v mem=%d cpus=%d pids=%d)",
		cfg.listen, cfg.upstream, cfg.runtime, cfg.network, cfg.images, cfg.memory, cfg.nanoCPUs, cfg.pids)
	srv := &http.Server{Addr: cfg.listen, Handler: handler, ReadHeaderTimeout: 10 * time.Second}
	log.Fatal(srv.ListenAndServe())
}
