package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"time"

	tea "charm.land/bubbletea/v2"
	"github.com/vyrx-dev/tarang"
	tbt "github.com/vyrx-dev/tarang/adapters/bubbletea"
	"github.com/vyrx-dev/tarang/effects"
)

// ── ANSI Telegram Dark Mode Palette (Zero Heavy Deps, Crisp 0px Box Borders) ──
const (
	rst      = "\033[0m"
	bold     = "\033[1m"
	dim      = "\033[2m"
	fgMain   = "\033[38;2;245;245;245m"
	fgBlue   = "\033[38;2;106;178;242m"
	fgMuted  = "\033[38;2;127;145;164m"
	fgGreen  = "\033[38;2;126;214;168m"
	fgRed    = "\033[38;2;255;138;138m"
	fgYellow = "\033[38;2;246;188;112m"
	bgSel    = "\033[48;2;43;82;120m"
	bgTab    = "\033[48;2;28;40;54m"
	bgPin    = "\033[48;2;25;36;49m"
)

type Dialog struct {
	ID      int64  `json:"id"`
	Name    string `json:"name"`
	Kind    string `json:"kind"`
	Preview string `json:"preview"`
	Date    string `json:"date"`
}

type TGMessage struct {
	ID        int64  `json:"id"`
	Kind      string `json:"kind"`
	Sender    string `json:"sender"`
	Text      string `json:"text"`
	Title     string `json:"title"`
	Ext       string `json:"ext"`
	Filename  string `json:"filename"`
	Size      int64  `json:"size"`
	Duration  string `json:"duration"`
	Date      string `json:"date"`
	SavedPath string `json:"saved_path"`
}

type SavedMsg struct {
	Key      string `json:"key"`
	ChatID   int64  `json:"chat_id"`
	ChatName string `json:"chat_name"`
	MsgID    int64  `json:"msg_id"`
	Sender   string `json:"sender"`
	Kind     string `json:"kind"`
	Date     string `json:"date"`
	SavedAt  string `json:"saved_at"`
	Text     string `json:"text"`
}

type LocalFile struct {
	Path      string
	Name      string
	Folder    string
	MediaType string
	Size      int64
	ModTime   time.Time
}

type AppConfig struct {
	APIID       string  `json:"api_id"`
	APIHash     string  `json:"api_hash"`
	Phone       string  `json:"phone"`
	DownloadDir string  `json:"download_dir"`
	PinnedChats []int64 `json:"pinned_chats"`
}

type workerEventMsg struct {
	raw map[string]any
}

type workerErrMsg struct {
	err error
}

type splashDoneMsg struct{}

type promptMode int

const (
	promptNone promptMode = iota
	promptSearch
	promptSaveFolder
	promptSaveName
	promptNewFolder
)

type ActiveDownload struct {
	Key      string
	Name     string
	Received int64
	Total    int64
	Speed    int64
}

type model struct {
	width  int
	height int

	// Tarang animated banners (24 FPS, zero idle CPU when done)
	splashAnim tbt.Model
	bannerAnim tbt.Model
	showSplash bool

	// Worker process
	workerCmd   *exec.Cmd
	workerIn    io.WriteCloser
	workerLines chan map[string]any

	// State
	tab        int // 0=Chats, 1=Downloads, 2=Saved
	focusPane  int // 0=Left, 1=Right
	authorized bool
	userName   string
	statusText string

	cfg          AppConfig
	dialogs      []Dialog
	chatCursor   int
	activeChat   *Dialog
	filterMode   string // "all" | "videos" | "photos"
	messages     []TGMessage
	msgCursor    int
	minMsgID     int64
	searchQuery  string

	// Multi-download telemetry (tracks all concurrent downloads independently)
	activeDLs map[string]*ActiveDownload
	dlOrder   []string

	// Offline Downloads tab
	folders      []string
	folderCursor int
	localFiles   []LocalFile
	dlCursor     int

	// Saved messages tab
	savedMsgs   []SavedMsg
	savedCursor int

	// Inline prompt (Search / Save As folder+name / New folder)
	pMode       promptMode
	pInput      string
	pTempFolder string
	pTargetMsg  *TGMessage
}

func homeDir() string {
	h, _ := os.UserHomeDir()
	return h
}

func configPath() string   { return filepath.Join(homeDir(), ".config", "chrysalis-tg-lectures", "config.json") }
func savedPath() string    { return filepath.Join(homeDir(), ".config", "chrysalis-tg-lectures", "saved_messages.json") }
func defaultDlDir() string { return filepath.Join(homeDir(), "Videos", "Lectures") }

func loadConfig() AppConfig {
	cfg := AppConfig{DownloadDir: defaultDlDir()}
	b, err := os.ReadFile(configPath())
	if err == nil {
		_ = json.Unmarshal(b, &cfg)
	}
	if cfg.DownloadDir == "" {
		cfg.DownloadDir = defaultDlDir()
	}
	return cfg
}

func saveConfig(cfg AppConfig) {
	_ = os.MkdirAll(filepath.Dir(configPath()), 0o755)
	b, err := json.MarshalIndent(cfg, "", "  ")
	if err == nil {
		_ = os.WriteFile(configPath(), b, 0o600)
	}
}

func loadSaved() []SavedMsg {
	var out []SavedMsg
	b, err := os.ReadFile(savedPath())
	if err == nil {
		_ = json.Unmarshal(b, &out)
	}
	return out
}

func saveSaved(items []SavedMsg) {
	_ = os.MkdirAll(filepath.Dir(savedPath()), 0o755)
	b, err := json.MarshalIndent(items, "", "  ")
	if err == nil {
		_ = os.WriteFile(savedPath(), b, 0o644)
	}
}

func formatBytes(b int64) string {
	if b <= 0 {
		return "0 B"
	}
	v := float64(b)
	for _, u := range []string{"B", "KB", "MB", "GB"} {
		if v < 1024 || u == "GB" {
			if u == "B" {
				return fmt.Sprintf("%d B", int64(v))
			}
			return fmt.Sprintf("%.1f %s", v, u)
		}
		v /= 1024
	}
	return fmt.Sprintf("%.1f GB", v)
}

func trunc(s string, max int) string {
	if max <= 1 {
		return ""
	}
	r := []rune(strings.ReplaceAll(strings.ReplaceAll(s, "\n", " "), "\r", ""))
	if len(r) <= max {
		return string(r)
	}
	return string(r[:max-1]) + "…"
}

func copyClipboard(text string) {
	if text == "" {
		return
	}
	if os.Getenv("WAYLAND_DISPLAY") != "" {
		if p, err := exec.LookPath("wl-copy"); err == nil {
			cmd := exec.Command(p)
			cmd.Stdin = strings.NewReader(text)
			_ = cmd.Run()
			return
		}
	}
	if p, err := exec.LookPath("xclip"); err == nil {
		cmd := exec.Command(p, "-selection", "clipboard")
		cmd.Stdin = strings.NewReader(text)
		_ = cmd.Run()
	}
}

func launchDetached(bin string, args ...string) {
	cmd := exec.Command(bin, args...)
	_ = cmd.Start()
}

func newTarangBanner(text string, fx tarang.Effect) tbt.Model {
	return tbt.New(text, fx, tbt.WithFPS(24), tbt.WithAutoEnv())
}

func initialModel() model {
	cfg := loadConfig()
	splashText := strings.Join([]string{
		"╔══════════════════════════════════════════════╗",
		"║   CHRYSALIS // TELEGRAM LECTURES TERMINAL    ║",
		"║     4x Parallel Downloader · Tarang TUI      ║",
		"╚══════════════════════════════════════════════╝",
	}, "\n")

	m := model{
		width:       110,
		height:      34,
		splashAnim:  newTarangBanner(splashText, effects.Beams()),
		bannerAnim:  newTarangBanner("CHRYSALIS TG LECTURES  ·  CONNECTING TO TELEGRAM...", effects.Decrypt()),
		showSplash:  true,
		workerLines: make(chan map[string]any, 64),
		filterMode:  "all",
		cfg:         cfg,
		savedMsgs:   loadSaved(),
		activeDLs:   make(map[string]*ActiveDownload),
		statusText:  "Connecting to saved Telegram session...",
	}
	m.rescanLocalFiles()
	if err := m.launchWorkerProcess(); err != nil {
		m.statusText = "Worker error: " + err.Error()
	}
	return m
}

func (m *model) launchWorkerProcess() error {
	py := filepath.Join(homeDir(), ".local", "share", "chrysalis-tg-lectures", "venv", "bin", "python")
	script := filepath.Join(homeDir(), ".local", "share", "chrysalis-tg-lectures", "tui_worker.py")
	cmd := exec.Command(py, script)
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err := cmd.Start(); err != nil {
		return err
	}
	m.workerCmd = cmd
	m.workerIn = stdin

	go func() {
		sc := bufio.NewScanner(stdout)
		sc.Buffer(make([]byte, 0, 64*1024), 4*1024*1024)
		for sc.Scan() {
			var obj map[string]any
			if err := json.Unmarshal(sc.Bytes(), &obj); err == nil {
				m.workerLines <- obj
			}
		}
		close(m.workerLines)
	}()

	return nil
}

func (m *model) waitWorkerEvent() tea.Cmd {
	ch := m.workerLines
	return func() tea.Msg {
		ev, ok := <-ch
		if !ok {
			return nil
		}
		return workerEventMsg{raw: ev}
	}
}

func (m *model) sendWorker(payload map[string]any) {
	if m.workerIn == nil {
		return
	}
	b, err := json.Marshal(payload)
	if err == nil {
		_, _ = m.workerIn.Write(append(b, '\n'))
	}
}

func (m *model) setAnimatedBanner(text string, fx tarang.Effect) tea.Cmd {
	m.bannerAnim = newTarangBanner(text, fx)
	return m.bannerAnim.Init()
}

func (m *model) upsertDownload(key, name string, received, total, speed int64) {
	if m.activeDLs == nil {
		m.activeDLs = make(map[string]*ActiveDownload)
	}
	dl, ok := m.activeDLs[key]
	if !ok {
		dl = &ActiveDownload{Key: key, Name: name, Total: total}
		m.activeDLs[key] = dl
		m.dlOrder = append(m.dlOrder, key)
	}
	if name != "" {
		dl.Name = name
	}
	if total > 0 {
		dl.Total = total
	}
	dl.Received = received
	dl.Speed = speed
}

func (m *model) removeDownload(key string) {
	delete(m.activeDLs, key)
	for i, k := range m.dlOrder {
		if k == key {
			m.dlOrder = append(m.dlOrder[:i], m.dlOrder[i+1:]...)
			break
		}
	}
}

func (m *model) isPinned(id int64) bool {
	for _, p := range m.cfg.PinnedChats {
		if p == id {
			return true
		}
	}
	return false
}

func (m *model) togglePin(id int64) bool {
	for i, p := range m.cfg.PinnedChats {
		if p == id {
			m.cfg.PinnedChats = append(m.cfg.PinnedChats[:i], m.cfg.PinnedChats[i+1:]...)
			saveConfig(m.cfg)
			return false
		}
	}
	m.cfg.PinnedChats = append(m.cfg.PinnedChats, id)
	saveConfig(m.cfg)
	return true
}

func (m *model) orderedDialogs() []Dialog {
	pinRank := map[int64]int{}
	for i, id := range m.cfg.PinnedChats {
		pinRank[id] = i
	}
	var filtered []Dialog
	q := strings.ToLower(strings.TrimSpace(m.searchQuery))
	for _, d := range m.dialogs {
		if m.focusPane == 0 && q != "" && !strings.Contains(strings.ToLower(d.Name), q) {
			continue
		}
		filtered = append(filtered, d)
	}
	sort.SliceStable(filtered, func(i, j int) bool {
		pi, oki := pinRank[filtered[i].ID]
		pj, okj := pinRank[filtered[j].ID]
		if oki && okj {
			return pi < pj
		}
		if oki != okj {
			return oki
		}
		return false
	})
	return filtered
}

func (m *model) filteredMessages() []TGMessage {
	q := strings.ToLower(strings.TrimSpace(m.searchQuery))
	if m.focusPane != 1 || q == "" {
		return m.messages
	}
	var out []TGMessage
	for _, msg := range m.messages {
		hay := strings.ToLower(msg.Title + " " + msg.Text + " " + msg.Filename)
		if strings.Contains(hay, q) {
			out = append(out, msg)
		}
	}
	return out
}

func (m *model) rescanLocalFiles() {
	base := m.cfg.DownloadDir
	_ = os.MkdirAll(base, 0o755)
	folderSet := map[string]bool{}
	var files []LocalFile
	_ = filepath.WalkDir(base, func(path string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if strings.HasPrefix(d.Name(), ".") && path != base {
				return filepath.SkipDir
			}
			rel, _ := filepath.Rel(base, path)
			if rel != "." {
				folderSet[rel] = true
			}
			return nil
		}
		if strings.HasSuffix(d.Name(), ".part") {
			return nil
		}
		ext := strings.ToLower(filepath.Ext(d.Name()))
		mt := ""
		switch ext {
		case ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".ts":
			mt = "VIDEO"
		case ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp":
			mt = "IMAGE"
		default:
			return nil
		}
		info, err := d.Info()
		if err != nil {
			return nil
		}
		relDir, _ := filepath.Rel(base, filepath.Dir(path))
		if relDir == "." {
			relDir = "Unsorted"
		}
		files = append(files, LocalFile{
			Path:      path,
			Name:      strings.TrimSuffix(d.Name(), filepath.Ext(d.Name())),
			Folder:    relDir,
			MediaType: mt,
			Size:      info.Size(),
			ModTime:   info.ModTime(),
		})
		return nil
	})
	sort.Slice(files, func(i, j int) bool { return files[i].ModTime.After(files[j].ModTime) })
	var folders []string
	for f := range folderSet {
		folders = append(folders, f)
	}
	sort.Strings(folders)
	m.folders = append([]string{"All Downloads"}, folders...)
	m.localFiles = files
}

func (m *model) visibleLocalFiles() []LocalFile {
	selFolder := "All Downloads"
	if m.folderCursor >= 0 && m.folderCursor < len(m.folders) {
		selFolder = m.folders[m.folderCursor]
	}
	var out []LocalFile
	for _, f := range m.localFiles {
		if selFolder != "All Downloads" && f.Folder != selFolder {
			continue
		}
		out = append(out, f)
	}
	return out
}

func (m model) Init() tea.Cmd {
	return tea.Batch(
		m.splashAnim.Init(),
		m.bannerAnim.Init(),
		m.waitWorkerEvent(),
		tea.Tick(1500*time.Millisecond, func(time.Time) tea.Msg { return splashDoneMsg{} }),
	)
}

func (m model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	var cmds []tea.Cmd

	switch msg := msg.(type) {
	case tea.WindowSizeMsg:
		m.width = msg.Width
		m.height = msg.Height
		return m, nil

	case splashDoneMsg:
		m.showSplash = false
		return m, nil

	case tbt.TickMsg, tbt.DoneMsg:
		var c1, c2 tea.Cmd
		if m.showSplash {
			m.splashAnim, c1 = m.splashAnim.Update(msg)
			cmds = append(cmds, c1)
		}
		m.bannerAnim, c2 = m.bannerAnim.Update(msg)
		cmds = append(cmds, c2)
		return m, tea.Batch(cmds...)

	case workerErrMsg:
		m.statusText = "Worker error: " + msg.err.Error()
		return m, nil

	case workerEventMsg:
		cmds = append(cmds, m.waitWorkerEvent())
		ev := msg.raw
		switch ev["event"] {
		case "ready":
			auth, _ := ev["authorized"].(bool)
			m.authorized = auth
			if auth {
				m.userName, _ = ev["user"].(string)
				m.statusText = "Connected as " + m.userName + " — loading channels..."
				cmds = append(cmds, m.setAnimatedBanner("CONNECTED AS "+strings.ToUpper(m.userName)+"  ·  LOADING CHANNELS", effects.Sweep()))
				m.sendWorker(map[string]any{"cmd": "dialogs"})
			} else {
				errStr, _ := ev["error"].(string)
				m.statusText = errStr
				cmds = append(cmds, m.setAnimatedBanner("OFFLINE MODE  ·  "+errStr, effects.Typewriter()))
			}

		case "dialogs":
			b, _ := json.Marshal(ev["items"])
			var list []Dialog
			_ = json.Unmarshal(b, &list)
			m.dialogs = list
			m.statusText = fmt.Sprintf("Loaded %d chats · Press Enter to open, p to Pin", len(list))
			cmds = append(cmds, m.setAnimatedBanner(fmt.Sprintf("TELEGRAM CHATS (%d)  ·  READY", len(list)), effects.Highlight()))

		case "messages":
			b, _ := json.Marshal(ev["items"])
			var list []TGMessage
			_ = json.Unmarshal(b, &list)
			appendMode, _ := ev["append"].(bool)
			if minID, ok := ev["min_id"].(float64); ok {
				m.minMsgID = int64(minID)
			}
			if appendMode {
				seen := map[int64]bool{}
				for _, x := range m.messages {
					seen[x.ID] = true
				}
				for _, x := range list {
					if !seen[x.ID] {
						m.messages = append(m.messages, x)
					}
				}
			} else {
				m.messages = list
				m.msgCursor = 0
			}
			chName := ""
			if m.activeChat != nil {
				chName = m.activeChat.Name
			}
			m.statusText = fmt.Sprintf("%s · %d messages (%s)", chName, len(m.messages), m.filterMode)
			cmds = append(cmds, m.setAnimatedBanner("CHANNEL: "+trunc(chName, 44)+"  ·  "+strings.ToUpper(m.filterMode), effects.Slide()))

		case "dl_progress":
			key, _ := ev["key"].(string)
			name, _ := ev["name"].(string)
			var rec, tot, spd int64
			if v, ok := ev["received"].(float64); ok {
				rec = int64(v)
			}
			if v, ok := ev["total"].(float64); ok {
				tot = int64(v)
			}
			if v, ok := ev["speed"].(float64); ok {
				spd = int64(v)
			}
			m.upsertDownload(key, name, rec, tot, spd)

		case "dl_done":
			p, _ := ev["path"].(string)
			name, _ := ev["name"].(string)
			key, _ := ev["key"].(string)
			m.removeDownload(key)
			for i := range m.messages {
				if m.activeChat != nil && fmt.Sprintf("%d:%d", m.activeChat.ID, m.messages[i].ID) == key {
					m.messages[i].SavedPath = p
				}
			}
			m.rescanLocalFiles()
			m.statusText = "Saved offline: " + name
			cmds = append(cmds, m.setAnimatedBanner("DOWNLOAD COMPLETE  ·  "+trunc(name, 48), effects.Expand()))

		case "dl_canceled":
			key, _ := ev["key"].(string)
			m.removeDownload(key)
			m.statusText = "Download canceled."
			cmds = append(cmds, m.setAnimatedBanner("DOWNLOAD CANCELED", effects.Typewriter()))

		case "dl_error":
			key, _ := ev["key"].(string)
			m.removeDownload(key)
			errMsg, _ := ev["error"].(string)
			m.statusText = "Download error: " + errMsg
			cmds = append(cmds, m.setAnimatedBanner("DOWNLOAD ERROR  ·  "+trunc(errMsg, 44), effects.Highlight()))
		}
		return m, tea.Batch(cmds...)

	case tea.KeyPressMsg:
		// Dismiss splash on any key
		if m.showSplash {
			m.showSplash = false
			return m, nil
		}

		// Handle inline text prompt input
		if m.pMode != promptNone {
			return m.handlePromptKey(msg)
		}

		key := msg.String()
		switch key {
		case "ctrl+c", "q":
			m.sendWorker(map[string]any{"cmd": "quit"})
			if m.workerCmd != nil && m.workerCmd.Process != nil {
				_ = m.workerCmd.Process.Kill()
			}
			return m, tea.Quit

		case "1":
			m.tab = 0
			return m, m.setAnimatedBanner("TELEGRAM CHATS  ·  4x PARALLEL DOWNLOADER", effects.Slide())
		case "2":
			m.tab = 1
			m.rescanLocalFiles()
			return m, m.setAnimatedBanner(fmt.Sprintf("OFFLINE DOWNLOADS (%d FILES)", len(m.localFiles)), effects.Sweep())
		case "3":
			m.tab = 2
			m.savedMsgs = loadSaved()
			return m, m.setAnimatedBanner(fmt.Sprintf("SAVED MESSAGES (%d NOTES)", len(m.savedMsgs)), effects.Decrypt())

		case "tab", "left", "right", "h", "l":
			if m.tab == 0 || m.tab == 1 {
				if key == "left" || key == "h" {
					m.focusPane = 0
				} else if key == "right" || key == "l" {
					m.focusPane = 1
				} else {
					m.focusPane = 1 - m.focusPane
				}
			}
			return m, nil

		case "up", "k":
			m.moveCursor(-1)
			return m, nil
		case "down", "j":
			m.moveCursor(1)
			return m, nil

		case "/":
			m.pMode = promptSearch
			m.pInput = m.searchQuery
			return m, nil

		case "esc":
			m.searchQuery = ""
			if len(m.dlOrder) > 0 {
				lastKey := m.dlOrder[len(m.dlOrder)-1]
				m.sendWorker(map[string]any{"cmd": "cancel", "key": lastKey})
			}
			return m, nil

		case "enter":
			if m.tab == 0 && m.focusPane == 0 {
				list := m.orderedDialogs()
				if m.chatCursor >= 0 && m.chatCursor < len(list) {
					d := list[m.chatCursor]
					m.activeChat = &d
					m.focusPane = 1
					m.minMsgID = 0
					m.messages = nil
					m.sendWorker(map[string]any{"cmd": "messages", "chat_id": d.ID, "mode": m.filterMode, "limit": 0})
					return m, m.setAnimatedBanner("LOADING ALL MESSAGES: "+strings.ToUpper(trunc(d.Name, 36))+"...", effects.Decrypt())
				}
			} else if m.tab == 1 && m.focusPane == 0 {
				m.focusPane = 1
				m.dlCursor = 0
			}
			return m, nil

		case "p":
			if m.tab == 0 && m.focusPane == 0 {
				list := m.orderedDialogs()
				if m.chatCursor >= 0 && m.chatCursor < len(list) {
					d := list[m.chatCursor]
					pinned := m.togglePin(d.ID)
					if pinned {
						return m, m.setAnimatedBanner("PINNED CHANNEL: "+trunc(d.Name, 42), effects.Highlight())
					}
					return m, m.setAnimatedBanner("UNPINNED CHANNEL: "+trunc(d.Name, 42), effects.Typewriter())
				}
			}
			return m, nil

		case "f":
			if m.tab == 0 && m.activeChat != nil {
				switch m.filterMode {
				case "all":
					m.filterMode = "videos"
				case "videos":
					m.filterMode = "photos"
				default:
					m.filterMode = "all"
				}
				m.minMsgID = 0
				m.messages = nil
				m.sendWorker(map[string]any{"cmd": "messages", "chat_id": m.activeChat.ID, "mode": m.filterMode, "limit": 0})
				return m, m.setAnimatedBanner("FILTER: "+strings.ToUpper(m.filterMode)+" (ALL)", effects.Sweep())
			}
			return m, nil

		case "o":
			if m.tab == 0 && m.activeChat != nil && m.minMsgID > 0 {
				m.sendWorker(map[string]any{"cmd": "messages", "chat_id": m.activeChat.ID, "mode": m.filterMode, "offset_id": m.minMsgID, "limit": 80})
				return m, m.setAnimatedBanner("LOADING OLDER MESSAGES...", effects.Typewriter())
			}
			return m, nil

		case "d":
			if m.tab == 0 && m.focusPane == 1 && m.activeChat != nil {
				msgs := m.filteredMessages()
				if m.msgCursor >= 0 && m.msgCursor < len(msgs) {
					sel := msgs[m.msgCursor]
					if sel.Kind == "text" {
						return m, nil
					}
					key := fmt.Sprintf("%d:%d", m.activeChat.ID, sel.ID)
					if _, exists := m.activeDLs[key]; exists {
						return m, nil
					}
					m.upsertDownload(key, sel.Title, 0, sel.Size, 0)
					m.sendWorker(map[string]any{"cmd": "download", "chat_id": m.activeChat.ID, "msg_id": sel.ID})
					return m, m.setAnimatedBanner(fmt.Sprintf("DOWNLOADING (%d ACTIVE)  ·  %s", len(m.dlOrder), trunc(sel.Title, 38)), effects.ColorShift())
				}
			}
			return m, nil

		case "S":
			if m.tab == 0 && m.focusPane == 1 && m.activeChat != nil {
				msgs := m.filteredMessages()
				if m.msgCursor >= 0 && m.msgCursor < len(msgs) {
					sel := msgs[m.msgCursor]
					if sel.Kind != "text" {
						m.pTargetMsg = &sel
						m.pMode = promptSaveFolder
						m.pInput = m.activeChat.Name
						return m, nil
					}
				}
			}
			return m, nil

		case "n":
			if m.tab == 1 {
				m.pMode = promptNewFolder
				m.pInput = ""
				return m, nil
			}
			return m, nil

		case "c":
			if m.tab == 0 && m.focusPane == 1 {
				msgs := m.filteredMessages()
				if m.msgCursor >= 0 && m.msgCursor < len(msgs) {
					txt := msgs[m.msgCursor].Text
					if txt == "" {
						txt = msgs[m.msgCursor].Title
					}
					copyClipboard(txt)
					return m, m.setAnimatedBanner("COPIED MESSAGE TO CLIPBOARD", effects.Highlight())
				}
			} else if m.tab == 2 && m.savedCursor >= 0 && m.savedCursor < len(m.savedMsgs) {
				copyClipboard(m.savedMsgs[m.savedCursor].Text)
				return m, m.setAnimatedBanner("COPIED SAVED NOTE TO CLIPBOARD", effects.Highlight())
			}
			return m, nil

		case "b":
			if m.tab == 0 && m.focusPane == 1 && m.activeChat != nil {
				msgs := m.filteredMessages()
				if m.msgCursor >= 0 && m.msgCursor < len(msgs) {
					sel := msgs[m.msgCursor]
					k := fmt.Sprintf("%d:%d", m.activeChat.ID, sel.ID)
					txt := sel.Text
					if txt == "" {
						txt = sel.Title
					}
					found := -1
					for i, s := range m.savedMsgs {
						if s.Key == k {
							found = i
							break
						}
					}
					if found >= 0 {
						m.savedMsgs = append(m.savedMsgs[:found], m.savedMsgs[found+1:]...)
						saveSaved(m.savedMsgs)
						return m, m.setAnimatedBanner("REMOVED FROM SAVED MESSAGES", effects.Typewriter())
					}
					m.savedMsgs = append([]SavedMsg{{
						Key: k, ChatID: m.activeChat.ID, ChatName: m.activeChat.Name,
						MsgID: sel.ID, Sender: sel.Sender, Kind: sel.Kind, Date: sel.Date,
						SavedAt: time.Now().Format("2006-01-02 15:04"), Text: txt,
					}}, m.savedMsgs...)
					saveSaved(m.savedMsgs)
					return m, m.setAnimatedBanner("BOOKMARKED TO SAVED MESSAGES", effects.Expand())
				}
			}
			return m, nil

		case "v", "m":
			player := "vlc"
			if key == "m" {
				player = "mpv"
			}
			if m.tab == 0 && m.focusPane == 1 {
				msgs := m.filteredMessages()
				if m.msgCursor >= 0 && m.msgCursor < len(msgs) && msgs[m.msgCursor].SavedPath != "" {
					if msgs[m.msgCursor].Kind == "photo" {
						launchDetached("xdg-open", msgs[m.msgCursor].SavedPath)
					} else {
						launchDetached(player, msgs[m.msgCursor].SavedPath)
					}
					return m, m.setAnimatedBanner("OPENING IN "+strings.ToUpper(player)+": "+trunc(msgs[m.msgCursor].Title, 40), effects.Slide())
				}
			} else if m.tab == 1 {
				files := m.visibleLocalFiles()
				if m.dlCursor >= 0 && m.dlCursor < len(files) {
					f := files[m.dlCursor]
					if f.MediaType == "IMAGE" {
						launchDetached("xdg-open", f.Path)
					} else {
						launchDetached(player, f.Path)
					}
					return m, m.setAnimatedBanner("PLAYING: "+trunc(f.Name, 44), effects.Slide())
				}
			}
			return m, nil

		case "x":
			if m.tab == 2 && m.savedCursor >= 0 && m.savedCursor < len(m.savedMsgs) {
				m.savedMsgs = append(m.savedMsgs[:m.savedCursor], m.savedMsgs[m.savedCursor+1:]...)
				saveSaved(m.savedMsgs)
				if m.savedCursor >= len(m.savedMsgs) && m.savedCursor > 0 {
					m.savedCursor--
				}
				return m, m.setAnimatedBanner("DELETED SAVED NOTE", effects.Typewriter())
			}
			return m, nil
		}
	}

	return m, tea.Batch(cmds...)
}

func (m model) handlePromptKey(msg tea.KeyPressMsg) (tea.Model, tea.Cmd) {
	k := msg.String()
	switch k {
	case "esc":
		m.pMode = promptNone
		return m, nil
	case "backspace":
		r := []rune(m.pInput)
		if len(r) > 0 {
			m.pInput = string(r[:len(r)-1])
		}
		return m, nil
	case "enter":
		val := strings.TrimSpace(m.pInput)
		switch m.pMode {
		case promptSearch:
			m.searchQuery = val
			m.pMode = promptNone
			return m, nil
		case promptSaveFolder:
			m.pTempFolder = val
			m.pMode = promptSaveName
			if m.pTargetMsg != nil {
				m.pInput = m.pTargetMsg.Title
			}
			return m, nil
		case promptSaveName:
			if m.pTargetMsg != nil && m.activeChat != nil {
				key := fmt.Sprintf("%d:%d", m.activeChat.ID, m.pTargetMsg.ID)
				if _, exists := m.activeDLs[key]; !exists {
					m.upsertDownload(key, val, 0, m.pTargetMsg.Size, 0)
					m.sendWorker(map[string]any{
						"cmd":     "download",
						"chat_id": m.activeChat.ID,
						"msg_id":  m.pTargetMsg.ID,
						"folder":  m.pTempFolder,
						"name":    val,
					})
				}
				m.pMode = promptNone
				return m, m.setAnimatedBanner(fmt.Sprintf("SAVING (%d ACTIVE)  ·  %s", len(m.dlOrder), trunc(m.pTempFolder+"/"+val, 38)), effects.ColorShift())
			}
			m.pMode = promptNone
			return m, nil
		case promptNewFolder:
			if val != "" {
				_ = os.MkdirAll(filepath.Join(m.cfg.DownloadDir, val), 0o755)
				m.rescanLocalFiles()
				m.pMode = promptNone
				return m, m.setAnimatedBanner("CREATED FOLDER: "+val, effects.Expand())
			}
			m.pMode = promptNone
			return m, nil
		}
	default:
		if len([]rune(k)) == 1 {
			m.pInput += k
		} else if k == "space" {
			m.pInput += " "
		}
	}
	return m, nil
}

func (m *model) moveCursor(delta int) {
	switch m.tab {
	case 0:
		if m.focusPane == 0 {
			n := len(m.orderedDialogs())
			if n > 0 {
				m.chatCursor = max(0, min(n-1, m.chatCursor+delta))
			}
		} else {
			n := len(m.filteredMessages())
			if n > 0 {
				m.msgCursor = max(0, min(n-1, m.msgCursor+delta))
			}
		}
	case 1:
		if m.focusPane == 0 {
			n := len(m.folders)
			if n > 0 {
				m.folderCursor = max(0, min(n-1, m.folderCursor+delta))
				m.dlCursor = 0
			}
		} else {
			n := len(m.visibleLocalFiles())
			if n > 0 {
				m.dlCursor = max(0, min(n-1, m.dlCursor+delta))
			}
		}
	case 2:
		n := len(m.savedMsgs)
		if n > 0 {
			m.savedCursor = max(0, min(n-1, m.savedCursor+delta))
		}
	}
}

func (m model) View() tea.View {
	var b strings.Builder

	if m.showSplash {
		padTop := max(2, (m.height-8)/2)
		b.WriteString(strings.Repeat("\n", padTop))
		for _, ln := range strings.Split(m.splashAnim.View(), "\n") {
			b.WriteString("    " + ln + "\n")
		}
		b.WriteString("\n    " + fgMuted + "Press any key or wait a moment..." + rst + "\n")
		v := tea.NewView(b.String())
		v.AltScreen = true
		return v
	}

	w := max(80, m.width)
	h := max(20, m.height)

	// 1. Top Navigation + Tarang Animated Banner
	tabLabel := func(idx int, text string) string {
		if m.tab == idx {
			return bgTab + fgBlue + bold + " " + text + " " + rst
		}
		return fgMuted + " " + text + " " + rst
	}
	b.WriteString(
		tabLabel(0, "[1] CHATS") + " " +
			tabLabel(1, fmt.Sprintf("[2] DOWNLOADS (%d)", len(m.localFiles))) + " " +
			tabLabel(2, fmt.Sprintf("[3] SAVED (%d)", len(m.savedMsgs))) +
			"   " + m.bannerAnim.View() + "\n",
	)
	b.WriteString(fgMuted + strings.Repeat("─", w) + rst + "\n")

	// 2. Multi-Download Progress Panel (shows every concurrent download!)
	bodyH := h - 5
	if len(m.dlOrder) > 0 {
		maxShow := min(len(m.dlOrder), max(1, bodyH/2))
		bodyH -= maxShow
		for i := 0; i < maxShow; i++ {
			dl := m.activeDLs[m.dlOrder[i]]
			if dl == nil {
				continue
			}
			pct := 0.0
			if dl.Total > 0 {
				pct = float64(dl.Received) / float64(dl.Total)
			}
			barW := 20
			filled := min(barW, max(0, int(pct*float64(barW))))
			bar := fgBlue + strings.Repeat("█", filled) + fgMuted + strings.Repeat("░", barW-filled) + rst
			b.WriteString(fmt.Sprintf(
				" %sDL #%d%s [%s] %3.0f%%  %s / %s  %s/s  %s%s%s\n",
				fgGreen+bold, i+1, rst, bar, pct*100,
				formatBytes(dl.Received), formatBytes(dl.Total), formatBytes(dl.Speed),
				fgMain, trunc(dl.Name, max(12, w-64)), rst,
			))
		}
	}

	// 3. Inline Prompt Strip (if active)
	if m.pMode != promptNone {
		bodyH--
		label := "Search: "
		switch m.pMode {
		case promptSaveFolder:
			label = "Save Folder (under Lectures/): "
		case promptSaveName:
			label = "Custom Video Name: "
		case promptNewFolder:
			label = "New Folder Name: "
		}
		b.WriteString(" " + fgYellow + bold + label + rst + fgMain + m.pInput + "▌" + rst + fgMuted + "  (Enter: OK · Esc: Cancel)" + rst + "\n")
	}

	// 4. Main Body
	leftW := 34
	rightW := max(40, w-leftW-3)

	if m.tab == 0 {
		dialogs := m.orderedDialogs()
		msgs := m.filteredMessages()
		leftStart := max(0, m.chatCursor-bodyH/2)
		rightStart := max(0, m.msgCursor-bodyH/2)

		for row := 0; row < bodyH; row++ {
			// Left column (Chats)
			lCell := strings.Repeat(" ", leftW)
			li := leftStart + row
			if li < len(dialogs) {
				d := dialogs[li]
				pinTag := ""
				if m.isPinned(d.ID) {
					pinTag = "[PIN] "
				}
				txt := trunc(fmt.Sprintf("%s%s", pinTag, d.Name), leftW-2)
				pad := strings.Repeat(" ", max(0, leftW-len([]rune(txt))-1))
				if li == m.chatCursor {
					if m.focusPane == 0 {
						lCell = bgSel + fgMain + bold + " " + txt + pad + rst
					} else {
						lCell = bgTab + fgBlue + " " + txt + pad + rst
					}
				} else if pinTag != "" {
					lCell = bgPin + fgBlue + " " + txt + pad + rst
				} else {
					lCell = fgMain + " " + txt + pad + rst
				}
			}

			// Right column (Messages / Videos / Images)
			rCell := ""
			ri := rightStart + row
			if ri < len(msgs) {
				it := msgs[ri]
				tag := "[TXT]"
				tagCol := fgMuted
				switch it.Kind {
				case "video":
					tag = "[VID]"
					tagCol = fgBlue
				case "photo":
					tag = "[IMG]"
					tagCol = fgGreen
				case "doc":
					tag = "[DOC]"
					tagCol = fgYellow
				}
				savedTag := ""
				if m.activeChat != nil {
					dlKey := fmt.Sprintf("%d:%d", m.activeChat.ID, it.ID)
					if dl, ok := m.activeDLs[dlKey]; ok {
						pct := 0.0
						if dl.Total > 0 {
							pct = float64(dl.Received) / float64(dl.Total) * 100
						}
						savedTag = fmt.Sprintf(" [DL %.0f%%]", pct)
					} else if it.SavedPath != "" {
						savedTag = " [OFFLINE]"
					}
				} else if it.SavedPath != "" {
					savedTag = " [OFFLINE]"
				}
				meta := ""
				if it.Size > 0 {
					meta = " (" + formatBytes(it.Size) + ")"
				}
				label := it.Title
				if label == "" {
					label = it.Text
				}
				line := trunc(fmt.Sprintf("%s %s%s%s", tag, label, meta, savedTag), rightW-1)
				if ri == m.msgCursor && m.focusPane == 1 {
					rCell = bgSel + fgMain + bold + " " + line + rst
				} else {
					rCell = tagCol + " " + line + rst
				}
			} else if row == 0 && len(msgs) == 0 {
				rCell = fgMuted + " Select a channel on the left and press Enter." + rst
			}

			b.WriteString(lCell + fgMuted + " │ " + rst + rCell + "\n")
		}
	} else if m.tab == 1 {
		files := m.visibleLocalFiles()
		leftStart := max(0, m.folderCursor-bodyH/2)
		rightStart := max(0, m.dlCursor-bodyH/2)

		for row := 0; row < bodyH; row++ {
			lCell := strings.Repeat(" ", leftW)
			li := leftStart + row
			if li < len(m.folders) {
				txt := trunc("📁 "+m.folders[li], leftW-2)
				pad := strings.Repeat(" ", max(0, leftW-len([]rune(txt))-1))
				if li == m.folderCursor {
					lCell = bgSel + fgMain + bold + " " + txt + pad + rst
				} else {
					lCell = fgMain + " " + txt + pad + rst
				}
			}
			rCell := ""
			ri := rightStart + row
			if ri < len(files) {
				f := files[ri]
				line := trunc(fmt.Sprintf("[%s] %s (%s) · %s", f.MediaType, f.Name, formatBytes(f.Size), f.Folder), rightW-1)
				if ri == m.dlCursor && m.focusPane == 1 {
					rCell = bgSel + fgMain + bold + " " + line + rst
				} else {
					rCell = fgMain + " " + line + rst
				}
			}
			b.WriteString(lCell + fgMuted + " │ " + rst + rCell + "\n")
		}
	} else {
		start := max(0, m.savedCursor-bodyH/2)
		for row := 0; row < bodyH; row++ {
			i := start + row
			if i < len(m.savedMsgs) {
				sm := m.savedMsgs[i]
				line := trunc(fmt.Sprintf("[%s] %s  ·  %s", sm.ChatName, sm.Text, sm.Date), w-2)
				if i == m.savedCursor {
					b.WriteString(bgSel + fgMain + bold + " " + line + rst + "\n")
				} else {
					b.WriteString(fgMain + " " + line + rst + "\n")
				}
			} else {
				b.WriteString("\n")
			}
		}
	}

	// 5. Footer Keybinds
	b.WriteString(fgMuted + strings.Repeat("─", w) + rst + "\n")
	footer := " 1/2/3: Tabs  Tab: Pane  Enter: Open  p: Pin  f: Filter  d: Download  S: Save As  v: VLC  m: mpv  c: Copy  b: Save  o: Older  /: Search  q: Quit"
	if m.tab == 1 {
		footer = " 1/2/3: Tabs  Tab: Pane  v: VLC  m: mpv  n: New Folder  q: Quit"
	} else if m.tab == 2 {
		footer = " 1/2/3: Tabs  c: Copy Note  x: Remove  q: Quit"
	}
	b.WriteString(fgBlue + trunc(footer, w) + rst)

	v := tea.NewView(b.String())
	v.AltScreen = true
	return v
}

func main() {
	p := tea.NewProgram(initialModel())
	if _, err := p.Run(); err != nil {
		fmt.Fprintf(os.Stderr, "tg-tui error: %v\n", err)
		os.Exit(1)
	}
}
