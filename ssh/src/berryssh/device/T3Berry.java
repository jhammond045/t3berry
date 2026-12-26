package berryssh.device;

import berryssh.protocol.Utf8;
import java.io.*;
import java.util.*;
import javax.microedition.io.*;
import javax.microedition.lcdui.*;
import javax.microedition.midlet.MIDlet;

/** BlackBerry OS 7. All navigation and rendering stays on the phone. */
public final class T3Berry extends MIDlet implements CommandListener {
  private final Command back = new Command("Back", Command.BACK, 1);
  private final Command quit = new Command("Quit", Command.EXIT, 9);
  private final Command lock = new Command("Lock", Command.SCREEN, 8);
  private final Command unlock = new Command("Unlock", Command.OK, 1);
  private final Command send = new Command("Send", Command.OK, 1);
  private final Command mic = new Command("Dictate", Command.SCREEN, 2);
  private final Command refresh = new Command("Refresh", Command.SCREEN, 3);
  private final Command next = new Command("Older", Command.SCREEN, 4);
  private final Command prev = new Command("Newer", Command.SCREEN, 5);
  private final Command compose = new Command("Compose", Command.SCREEN, 1);
  private Display display;
  private TextBox login, editor;
  private Screen screen;
  private final Vector history = new Vector();
  private Page current;
  private Pairing saved, pending;
  private final Command inspect = new Command("Connect", Command.OK, 1);
  private final Command pair = new Command("Pair", Command.OK, 1);
  private final Command forget = new Command("Forget device", Command.SCREEN, 4);
  private final Command erase = new Command("Forget", Command.OK, 1);
  private Form setup, verify, remove;
  private TextField address, port, path, bridge, target, code, chosen, confirm;
  private String pin = "";
  private volatile SocketConnection socket;
  private volatile InputStream input;
  private volatile OutputStream output;
  private volatile Rpc rpc;
  private volatile int generation;
  private volatile boolean working;
  private long lastTouch, started, lastFetch, recordAt, followUntil;
  private final VoiceRecorder recorder = new VoiceRecorder();
  private final Timer clock = new Timer();
  private String activity = "";
  private boolean sending, voiceEnabled;
  private static final byte[] EMPTY = new byte[0];
  private static final String[] FILTERS = {
    "projects", "Projects", "Browse or start a thread",
    "active", "Active", "All unsettled threads",
    "busy", "Busy", "Running and starting",
    "waiting", "Waiting", "Needs your input",
    "finished", "Finished", "Completed and unsettled",
    "settled", "Settled", "Previously settled",
    "all", "All threads", "Newest first"
  };

  static final class Page {
    String op, host, id, title;
    int offset, index, scroll;
    String[] rows;
    boolean more;

    Page(String op, String host, String id, String title, int offset) {
      this.op = op;
      this.host = host;
      this.id = id;
      this.title = title;
      this.offset = offset;
    }

    boolean reader() {
      return op.equals("read");
    }

    boolean writable() {
      return reader() || (id.length() > 0 && !op.equals("projects"));
    }

    void fill(String[] data) {
      if (data.length >= 3 && data[data.length - 3].equals("page")) {
        more = data[data.length - 1].equals("1");
        rows = new String[data.length - 3];
        System.arraycopy(data, 0, rows, 0, rows.length);
      } else rows = data;
      if (reader()) title = rows[1];
    }
  }

  protected void startApp() {
    if (display != null) return;
    display = Display.getDisplay(this);
    screen = new Screen();
    screen.setCommandListener(this);
    screen.addCommand(back);
    screen.addCommand(lock);
    screen.addCommand(quit);
    login = new TextBox("T3Berry / Unlock", "", 12, TextField.ANY | TextField.PASSWORD);
    login.addCommand(unlock);
    login.addCommand(quit);
    login.setCommandListener(this);
    login.addCommand(forget);
    setup = new Form("T3Berry / Connect");
    setup.append("Run t3berry setup on your computer. Join the same trusted Wi-Fi.");
    address = new TextField("Computer address", "", 96, TextField.ANY | TextField.NON_PREDICTIVE);
    port = new TextField("Port", "8799", 5, TextField.NUMERIC);
    setup.append(address);
    setup.append(port);
    setup.append("Optional WebSocket bridge only");
    path = new TextField("Bridge path", "", 96, TextField.ANY | TextField.NON_PREDICTIVE);
    target = new TextField("Target", "", 64, TextField.ANY | TextField.NON_PREDICTIVE);
    bridge = new TextField("Bridge key", "", 256, TextField.ANY | TextField.PASSWORD);
    setup.append(path);
    setup.append(target);
    setup.append(bridge);
    setup.addCommand(inspect);
    setup.addCommand(quit);
    setup.setCommandListener(this);
    try {
      saved = Pairing.load();
      if (saved != null) login.setTitle("Unlock / " + saved.host);
      display.setCurrent(home());
    } catch (Exception e) {
      error("Unable to read pairing. Choose Forget device to reset.", login);
    }
    clock.schedule(
        new TimerTask() {
          public void run() {
            display.callSerially(
                new Runnable() {
                  public void run() {
                    tick();
                  }
                });
          }
        },
        1000,
        1000);
  }

  private Displayable home() {
    return saved == null ? (Displayable) setup : login;
  }

  private void probe() {
    try {
      pending =
          new Pairing(
              address.getString().trim(),
              Integer.parseInt(port.getString()),
              path.getString().trim(),
              bridge.getString(),
              target.getString().trim());
    } catch (Exception e) {
      error("Check the gateway settings. " + e.getMessage(), setup);
      return;
    }
    final Pairing candidate = pending;
    final int job = ++generation;
    busy("Checking gateway...");
    new Thread(
            new Runnable() {
              public void run() {
                try {
                  candidate.fingerprint = open(job, candidate).hostKey().fingerprint();
                  if (job != generation) return;
                  disconnect();
                  display.callSerially(
                      new Runnable() {
                        public void run() {
                          if (job != generation) return;
                          working = false;
                          activity = "";
                          verify = new Form("Verify gateway");
                          verify.append(
                              "Compare with your computer. Continue only if every character"
                                  + " matches.");
                          verify.append(candidate.fingerprint);
                          code =
                              new TextField(
                                  "One-use code", "", 9, TextField.ANY | TextField.PASSWORD);
                          chosen =
                              new TextField(
                                  "Choose PIN (6-12 digits)",
                                  "",
                                  12,
                                  TextField.ANY | TextField.PASSWORD);
                          confirm =
                              new TextField(
                                  "Repeat PIN", "", 12, TextField.ANY | TextField.PASSWORD);
                          verify.append(code);
                          verify.append(chosen);
                          verify.append(confirm);
                          verify.addCommand(pair);
                          verify.addCommand(back);
                          verify.setCommandListener(T3Berry.this);
                          display.setCurrent(verify);
                        }
                      });
                } catch (final Exception e) {
                  if (job != generation) return;
                  disconnect();
                  display.callSerially(
                      new Runnable() {
                        public void run() {
                          if (job == generation) failed(e.toString());
                        }
                      });
                }
              }
            })
        .start();
  }

  private void register() {
    final String pass = chosen.getString(), ticket = code.getString().trim();
    if (pass.length() < 6 || !pass.equals(confirm.getString()) || ticket.length() != 9) {
      error("Check the nine digit code and both PIN fields.", verify);
      return;
    }
    String all = pass + ticket;
    for (int i = 0; i < all.length(); i++)
      if (all.charAt(i) < '0' || all.charAt(i) > '9') {
        error("Use digits only.", verify);
        return;
      }
    final int job = ++generation;
    final Pairing candidate = pending;
    code.setString("");
    chosen.setString("");
    confirm.setString("");
    busy("Pairing...");
    new Thread(
            new Runnable() {
              public void run() {
                try {
                  final Rpc connected = new Rpc(open(job, candidate), candidate, pass, ticket);
                  display.callSerially(
                      new Runnable() {
                        public void run() {
                          if (job != generation) return;
                          try {
                            candidate.save();
                          } catch (Exception e) {
                            disconnect();
                            failed("Cannot save device. Revoke it on your computer.");
                            return;
                          }
                          saved = candidate;
                          pending = null;
                          bridge.setString("");
                          pin = pass;
                          rpc = connected;
                          working = false;
                          touch();
                          login.setTitle("Unlock / " + saved.host);
                          load(new Page("machines", "", "", "Machines", 0), false);
                        }
                      });
                } catch (final Exception e) {
                  if (job != generation) return;
                  disconnect();
                  display.callSerially(
                      new Runnable() {
                        public void run() {
                          if (job == generation) failed(e.toString());
                        }
                      });
                }
              }
            })
        .start();
  }

  protected void pauseApp() {
    if (login != null) signOut();
  }

  protected void destroyApp(boolean unconditional) {
    clock.cancel();
    generation++;
    disconnect();
    recorder.cancel();
  }

  private void disconnect() {
    rpc = null;
    SocketConnection s = socket;
    socket = null;
    InputStream in = input;
    input = null;
    OutputStream out = output;
    output = null;
    if (in != null)
      try {
        in.close();
      } catch (IOException ignored) {
      }
    if (out != null)
      try {
        out.close();
      } catch (IOException ignored) {
      }
    if (s != null)
      try {
        s.close();
      } catch (IOException ignored) {
      }
  }

  private void signOut() {
    generation++;
    working = false;
    sending = false;
    activity = "";
    pin = "";
    history.removeAllElements();
    current = null;
    editor = null;
    screen.lines.removeAllElements();
    recorder.cancel();
    disconnect();
    login.setString("");
    if (code != null) {
      code.setString("");
      chosen.setString("");
      confirm.setString("");
    }
    pending = null;
    display.setCurrent(home());
  }

  private void error(String message, Displayable target) {
    Alert alert = new Alert("T3Berry", message, null, AlertType.ERROR);
    alert.setTimeout(Alert.FOREVER);
    display.setCurrent(alert, target);
  }

  private void touch() {
    lastTouch = System.currentTimeMillis();
  }

  private void tick() {
    long now = System.currentTimeMillis();
    if (working && now - started > 90000) {
      generation++;
      disconnect();
      failed("Timed out.");
    } else if (!working && pin.length() > 0 && now - lastTouch > 600000) {
      signOut();
    } else if (recorder.recording() && !working) {
      activity = "Recording " + ((now - recordAt) / 1000) + "s  /  tap Stop";
      screen.repaint();
      if (now - recordAt >= 55000) voice();
    } else if (!working
        && current != null
        && current.reader()
        && current.offset == 0
        && (current.rows[2].equals("Busy") || now < followUntil)
        && now - lastFetch >= 8000
        && display.getCurrent() == screen
        && screen.atBottom()) {
      reload(0);
    }
  }

  private berryssh.protocol.Connection open(int token, Pairing p) throws IOException {
    String address = "socket://" + p.host + ":" + p.port;
    String[] suffix = {";deviceside=true;interface=wifi", ";deviceside=true", ""};
    SocketConnection s = null;
    for (int i = 0; i < suffix.length && s == null; i++) {
      try {
        s = (SocketConnection) Connector.open(address + suffix[i], Connector.READ_WRITE, true);
      } catch (IOException e) {
        if (i == suffix.length - 1) throw e;
      } catch (IllegalArgumentException e) {
        if (i == suffix.length - 1) throw e;
      }
    }
    if (token != generation) {
      s.close();
      throw new IOException("Locked");
    }
    socket = s;
    input = s.openInputStream();
    output = s.openOutputStream();
    return Rpc.handshake(input, output, p);
  }

  private void connect(int token) throws IOException {
    Rpc r = new Rpc(open(token, saved), saved, pin, null);
    if (token != generation) {
      throw new IOException("Locked");
    }
    rpc = r;
  }

  private void busy(String message) {
    working = true;
    started = System.currentTimeMillis();
    activity = message;
    display.setCurrent(screen);
    screen.repaint();
  }

  private void failed(String detail) {
    working = false;
    activity = "";
    lastFetch = System.currentTimeMillis();
    boolean uncertain = sending;
    sending = false;
    if (current == null) {
      signOut();
      error(detail, home());
      return;
    }
    if (uncertain) detail = "Delivery unconfirmed. Check the thread before resending. " + detail;
    error(detail, editor == null ? (Displayable) screen : editor);
    screen.repaint();
  }

  private void request(
      final Page target, final boolean push, final String action, final byte[] data) {
    if (working) return;
    final int token = ++generation;
    sending = action.equals("send") || action.equals("start");
    final boolean write = sending;
    busy(
        write
            ? "Sending..."
            : action.equals("voice")
                ? "Transcribing..."
                : rpc == null ? "Connecting..." : "Refreshing...");
    new Thread(
            new Runnable() {
              public void run() {
                try {
                  String[] response = null;
                  for (int attempt = 0; attempt < 2; attempt++) {
                    if (token != generation) return;
                    boolean reused = rpc != null;
                    boolean committing = false;
                    try {
                      if (!reused) connect(token);
                      // Validate a possibly idle connection before sending. Once a write
                      // starts, an interrupted reply is never grounds to submit it again.
                      if (reused && write) rpc.call("machines", "", "", 0, EMPTY);
                      committing = write;
                      response = rpc.call(action, target.host, target.id, target.offset, data);
                      break;
                    } catch (IOException e) {
                      if (token != generation) return;
                      disconnect();
                      if (committing || !reused || attempt > 0) throw e;
                    }
                  }
                  final String[] reply = response;
                  display.callSerially(
                      new Runnable() {
                        public void run() {
                          if (token != generation) return;
                          working = false;
                          activity = "";
                          sending = false;
                          lastFetch = System.currentTimeMillis();
                          if (write) {
                            editor = null;
                            touch();
                            followUntil = lastTouch + 25000;
                            load(
                                new Page("read", target.host, reply[0], target.title, 0),
                                action.equals("start"));
                          } else if (action.equals("voice")) {
                            try {
                              String draft = editor.getString();
                              editor.setString(draft + (draft.length() > 0 ? " " : "") + reply[0]);
                              display.setCurrent(editor);
                            } catch (Exception e) {
                              failed("Transcript exceeds draft length.");
                            }
                          } else {
                            target.fill(reply);
                            show(target, push);
                          }
                        }
                      });
                } catch (final Exception e) {
                  if (token != generation) return;
                  disconnect();
                  display.callSerially(
                      new Runnable() {
                        public void run() {
                          if (token == generation)
                            failed(e.getMessage() == null ? e.toString() : e.getMessage());
                        }
                      });
                }
              }
            })
        .start();
  }

  private void load(Page p, boolean push) {
    request(p, push, p.op, EMPTY);
  }

  private void show(Page p, boolean push) {
    if (push && current != null) history.addElement(current);
    current = p;
    if (p.op.equals("machines"))
      voiceEnabled = p.rows.length >= 3 && p.rows[2].endsWith(" + voice");
    screen.removeCommand(next);
    screen.removeCommand(prev);
    screen.removeCommand(compose);
    screen.removeCommand(mic);
    screen.removeCommand(refresh);
    if (p.more) screen.addCommand(next);
    if (p.offset > 0) screen.addCommand(prev);
    if (p.writable()) {
      screen.addCommand(compose);
      if (voiceEnabled) screen.addCommand(mic);
    }
    if (!p.op.equals("menu")) screen.addCommand(refresh);
    screen.layout();
    display.setCurrent(screen);
    screen.repaint();
  }

  private void menu(String host, String id, String title) {
    Page p = new Page("menu", host, id, title, 0);
    if (id.length() == 0) p.rows = FILTERS;
    else {
      p.rows = new String[FILTERS.length];
      System.arraycopy(FILTERS, 0, p.rows, 0, p.rows.length);
      p.rows[0] = "new";
      p.rows[1] = "New thread";
      p.rows[2] = "Write or dictate a prompt";
    }
    show(p, true);
  }

  private void select() {
    if (current.reader()) {
      edit();
      return;
    }
    if (current.rows.length == 0) return;
    int i = current.index * 3;
    String id = current.rows[i], title = current.rows[i + 1];
    if (current.op.equals("machines")) menu(id, "", title);
    else if (current.op.equals("projects")) menu(current.host, id, title);
    else if (current.op.equals("menu")) {
      if (id.equals("new")) edit();
      else
        load(
            new Page(
                id,
                current.host,
                current.id,
                current.id.length() == 0 ? title : current.title + " / " + title,
                0),
            true);
    } else load(new Page("read", current.host, id, title, 0), true);
  }

  private void reload(int delta) {
    if (current == null
        || current.op.equals("menu")
        || (delta > 0 && !current.more)
        || current.offset + delta < 0) return;
    Page p = new Page(current.op, current.host, current.id, current.title, current.offset + delta);
    if (delta == 0 && !p.reader()) {
      p.index = current.index;
      p.scroll = current.scroll;
    }
    load(p, false);
  }

  private void goBack() {
    if (recorder.recording()) {
      recorder.cancel();
      activity = "";
      display.setCurrent(editor);
      return;
    }
    if (history.size() == 0) {
      signOut();
      return;
    }
    Page p = (Page) history.lastElement();
    history.removeElementAt(history.size() - 1);
    boolean update = current.reader() && !p.op.equals("menu");
    show(p, false);
    if (update) reload(0);
  }

  private void edit() {
    if (current == null || !current.writable()) return;
    if (editor == null) {
      editor =
          new TextBox(
              (current.reader() ? "Reply / " : "New / ") + current.host + " / " + current.title,
              "",
              8192,
              TextField.ANY);
      editor.addCommand(send);
      if (voiceEnabled) editor.addCommand(mic);
      editor.addCommand(back);
      editor.setCommandListener(this);
    }
    display.setCurrent(editor);
  }

  private void voice() {
    if (current == null || !current.writable() || working) return;
    if (!voiceEnabled) {
      error("Run t3berry setup --voice on your computer to enable dictation.", screen);
      return;
    }
    try {
      if (recorder.recording()) {
        int rate = VoiceFormats.rate(recorder.locator());
        byte[] audio = recorder.stop(new String[1]);
        if (audio.length > 3199000)
          throw new IOException("Clip too large. Try a shorter recording.");
        request(new Page("voice", current.host, "", "", rate), false, "voice", audio);
      } else {
        if (editor == null) edit();
        recorder.start();
        recordAt = System.currentTimeMillis();
        activity = "Recording...";
        display.setCurrent(screen);
        screen.repaint();
      }
    } catch (Exception e) {
      recorder.cancel();
      failed(e.toString());
    }
  }

  public void commandAction(Command c, Displayable source) {
    touch();
    if (c == quit) {
      destroyApp(true);
      notifyDestroyed();
      return;
    }
    if (c == lock) {
      signOut();
      return;
    }
    if (working) return;
    if (c == inspect) {
      probe();
      return;
    }
    if (c == pair) {
      register();
      return;
    }
    if (c == forget) {
      remove = new Form("Forget this gateway?");
      remove.append(
          "Revoke "
              + (saved == null ? "this device" : saved.device)
              + " on your computer with t3berry revoke. Forget removes only this phone's"
              + " settings.");
      remove.addCommand(erase);
      remove.addCommand(back);
      remove.setCommandListener(this);
      display.setCurrent(remove);
      return;
    }
    if (c == erase) {
      try {
        Pairing.forget();
        saved = null;
        signOut();
      } catch (Exception e) {
        error(e.toString(), login);
      }
      return;
    }
    if (c == back && (source == verify || source == remove)) {
      signOut();
      return;
    }
    if (c == unlock) {
      pin = login.getString();
      login.setString("");
      if (pin.length() < 6) {
        pin = "";
        error("Enter your 6 to 12 digit PIN.", login);
        return;
      }
      load(new Page("machines", "", "", "Machines", 0), false);
    } else if (c == back) {
      if (source == editor) {
        editor = null;
        display.setCurrent(screen);
      } else goBack();
    } else if (c == mic) voice();
    else if (recorder.recording()) return;
    else if (c == send && source == editor) {
      String draft = editor.getString();
      if (draft.trim().length() == 0) {
        error("Enter a message.", editor);
        return;
      }
      request(current, false, current.reader() ? "send" : "start", Utf8.encode(draft));
    } else if (c == compose) edit();
    else if (c == refresh) reload(0);
    else if (c == next) reload(1);
    else if (c == prev) reload(-1);
  }

  private final class Screen extends Canvas {
    private final Font small = Font.getFont(Font.FACE_SYSTEM, Font.STYLE_PLAIN, Font.SIZE_SMALL);
    private final Font body = Font.getFont(Font.FACE_SYSTEM, Font.STYLE_PLAIN, Font.SIZE_MEDIUM);
    private final Font bold = Font.getFont(Font.FACE_SYSTEM, Font.STYLE_BOLD, Font.SIZE_MEDIUM);
    private final int top = small.getHeight() + bold.getHeight() + 16,
        bottom = Math.max(42, body.getHeight() + 14);
    private final int row = small.getHeight() + bold.getHeight() + 14, line = body.getHeight() + 4;
    private final Vector lines = new Vector();
    private int press, origin;
    private boolean dragged;

    private int visible() {
      return Math.max(1, (getHeight() - top - bottom) / (current.reader() ? line : row));
    }

    private int count() {
      return current.reader() ? lines.size() : current.rows.length / 3;
    }

    private boolean atBottom() {
      return current.scroll + visible() >= count();
    }

    private void layout() {
      lines.removeAllElements();
      if (current.reader()) {
        for (int i = 3; i < current.rows.length; i += 3) {
          lines.addElement(
              "\001"
                  + (current.rows[i].equals("user") ? "YOU" : "T3")
                  + "   "
                  + current.rows[i + 1]);
          wrap(current.rows[i + 2]);
          lines.addElement("");
        }
        if (lines.size() == 0) lines.addElement("Waiting for a reply...");
        current.scroll = Math.max(0, count() - visible());
      } else move(0);
    }

    private void wrap(String text) {
      int width = Math.max(80, getWidth() - 26);
      int start = 0;
      while (start < text.length()) {
        int x = 0, end = start, space = -1;
        while (end < text.length()) {
          char c = text.charAt(end);
          if (c == '\n') break;
          x += body.charWidth(c);
          if (x > width && end > start) break;
          if (c == ' ') space = end;
          end++;
        }
        if (end < text.length() && text.charAt(end) != '\n' && space > start) end = space;
        lines.addElement(text.substring(start, end));
        start = end;
        if (start < text.length() && (text.charAt(start) == '\n' || text.charAt(start) == ' '))
          start++;
      }
    }

    private void move(int n) {
      if (current.reader()) current.scroll += n;
      else {
        current.index = Math.max(0, Math.min(count() - 1, current.index + n));
        if (current.index < current.scroll) current.scroll = current.index;
        if (current.index >= current.scroll + visible())
          current.scroll = current.index - visible() + 1;
      }
      current.scroll = Math.max(0, Math.min(count() - visible(), current.scroll));
      repaint();
    }

    private void label(Graphics g, Font f, int color, String s, int x, int y, int width) {
      if (f.stringWidth(s) > width) {
        int n = 0, w = f.stringWidth("...");
        while (n < s.length() && (w += f.charWidth(s.charAt(n))) < width) n++;
        s = s.substring(0, n) + "...";
      }
      g.setColor(color);
      g.setFont(f);
      g.drawString(s, x, y, Graphics.LEFT | Graphics.TOP);
    }

    private String[] actions() {
      if (recorder.recording()) return new String[] {"Cancel", "Stop"};
      if (current.writable() && !voiceEnabled)
        return new String[] {
          "Back", current.reader() ? "Reply" : "New", current.op.equals("menu") ? "Open" : "Refresh"
        };
      if (current.writable())
        return new String[] {
          "Back",
          current.reader() ? "Reply" : "New",
          "Mic",
          current.op.equals("menu") ? "Open" : "Refresh"
        };
      return new String[] {"Back", "Open", current.op.equals("menu") ? "Lock" : "Refresh"};
    }

    protected void paint(Graphics g) {
      int w = getWidth(), h = getHeight();
      g.setColor(0x101522);
      g.fillRect(0, 0, w, h);
      g.setColor(0x222b40);
      g.fillRect(0, 0, w, top);
      String trail = "T3BERRY";
      if (current != null && current.host.length() > 0) trail += "   /   " + current.host;
      if (current != null && current.reader()) trail += "   /   " + current.rows[2];
      if (current != null && (current.more || current.offset > 0))
        trail +=
            "   /   "
                + (current.offset > 0 ? "[P] " : "")
                + "Page "
                + (current.offset + 1)
                + (current.more ? " [O]" : "");
      label(g, small, 0x6ee3d0, trail, 12, 5, w - 24);
      label(
          g,
          bold,
          0xffffff,
          current == null ? "Machines" : current.title,
          12,
          small.getHeight() + 8,
          w - 24);
      if (current != null) {
        if (count() == 0) label(g, body, 0xaab6ca, "No threads in this view", 12, top + 18, w - 24);
        for (int i = current.scroll; i < count() && i < current.scroll + visible(); i++) {
          int y = top + (i - current.scroll) * (current.reader() ? line : row);
          if (current.reader()) {
            String s = (String) lines.elementAt(i);
            boolean head = s.startsWith("\001");
            label(
                g,
                head ? small : body,
                head ? 0x6ee3d0 : 0xe7ebf4,
                head ? s.substring(1) : s,
                12,
                y + 2,
                w - 22);
          } else {
            boolean selected = i == current.index;
            g.setColor(selected ? 0x304567 : (i % 2 == 0 ? 0x151e2e : 0x101522));
            g.fillRect(0, y, w, row);
            if (selected) {
              g.setColor(0x6ee3d0);
              g.fillRect(0, y, 5, row);
            }
            label(g, bold, 0xf3f6ff, current.rows[i * 3 + 1], 14, y + 5, w - 26);
            String sub = current.rows[i * 3 + 2];
            label(
                g,
                small,
                sub.startsWith("Busy") ? 0xffcd77 : 0xb5c9df,
                sub,
                14,
                y + 7 + bold.getHeight(),
                w - 26);
          }
        }
        if (count() > visible()) {
          int room = h - top - bottom;
          g.setColor(0x81a9c9);
          g.fillRect(
              w - 4,
              top + room * current.scroll / count(),
              4,
              Math.max(4, room * visible() / count()));
        }
      }
      g.setColor(0x222b40);
      g.fillRect(0, h - bottom, w, bottom);
      if (working || current == null) {
        label(g, body, 0x6ee3d0, activity, 12, h - bottom + 5, w - 24);
        return;
      }
      String[] a = actions();
      if (recorder.recording())
        a[1] = "Stop  " + (System.currentTimeMillis() - recordAt) / 1000 + "s";
      for (int i = 0; i < a.length; i++) {
        g.setFont(bold);
        g.setColor(recorder.recording() ? 0xff987d : i == 1 ? 0x6ee3d0 : 0xe1e8fc);
        g.drawString(
            a[i],
            (2 * i + 1) * w / (2 * a.length),
            h - bottom + (bottom - bold.getHeight()) / 2,
            Graphics.HCENTER | Graphics.TOP);
      }
    }

    protected void keyPressed(int k) {
      touch();
      if (working || current == null) return;
      int action = 0;
      try {
        action = getGameAction(k);
      } catch (IllegalArgumentException ignored) {
      }
      char c = Character.toLowerCase((char) k);
      if (c == 'v') {
        voice();
        return;
      }
      if (k == 27 || k == 8) {
        goBack();
        return;
      }
      if (recorder.recording()) {
        if (action == FIRE || k == 10 || k == 13) voice();
        return;
      }
      if (c == 'n' || c == 'r') edit();
      else if (c == 'u') reload(0);
      else if (c == 'o') reload(1);
      else if (c == 'p') reload(-1);
      else if (c == 't') move(-count());
      else if (c == 'b') move(count());
      else if (k == 32) move(visible());
      else if (k == 10 || k == 13 || action == FIRE) select();
      else if (action == UP) move(-1);
      else if (action == DOWN) move(1);
      else if (action == LEFT) goBack();
      else if (action == RIGHT) select();
    }

    protected void keyRepeated(int k) {
      if (!working && current != null && !recorder.recording()) {
        try {
          int a = getGameAction(k);
          if (a == UP || a == DOWN) move(a == UP ? -1 : 1);
        } catch (IllegalArgumentException ignored) {
        }
      }
    }

    protected void pointerPressed(int x, int y) {
      touch();
      origin = press = y;
      dragged = false;
    }

    protected void pointerDragged(int x, int y) {
      if (working || current == null || recorder.recording() || origin >= getHeight() - bottom)
        return;
      int step = current.reader() ? line : row;
      int n = (press - y) / step;
      if (n != 0) {
        dragged = true;
        press -= n * step;
        move(n);
      }
    }

    protected void pointerReleased(int x, int y) {
      if (working || current == null || dragged) return;
      if (y >= getHeight() - bottom && origin >= getHeight() - bottom) {
        String[] a = actions();
        String s = a[Math.min(a.length - 1, x * a.length / getWidth())];
        if (s.equals("Back") || s.equals("Cancel")) goBack();
        else if (s.equals("Mic") || s.equals("Stop")) voice();
        else if (s.equals("Refresh")) reload(0);
        else if (s.equals("Open")) select();
        else if (s.equals("Lock")) signOut();
        else edit();
      } else if (!current.reader()
          && !recorder.recording()
          && y >= top
          && y < getHeight() - bottom) {
        int i = current.scroll + (y - top) / row;
        if (i < count()) {
          current.index = i;
          select();
        }
      }
    }
  }
}
