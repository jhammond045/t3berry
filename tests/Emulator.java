import java.lang.reflect.*;
import java.nio.file.*;
import javax.microedition.lcdui.*;
import org.microemu.MIDletBridge;

public class Emulator {
  static Object app;

  static Object get(Object o, String name) throws Exception {
    Field f = o.getClass().getDeclaredField(name);
    f.setAccessible(true);
    return f.get(o);
  }

  static Object field(String name) throws Exception {
    return get(app, name);
  }

  interface Action {
    void run() throws Exception;
  }

  static void ui(Action action) throws Exception {
    java.util.concurrent.FutureTask<Void> task =
        new java.util.concurrent.FutureTask<>(
            () -> {
              action.run();
              return null;
            });
    ((Display) field("display")).callSerially(task);
    task.get(8, java.util.concurrent.TimeUnit.SECONDS);
  }

  static void call(String name) throws Exception {
    Method m = app.getClass().getDeclaredMethod(name);
    m.setAccessible(true);
    ui(() -> m.invoke(app));
  }

  static void check(String op) throws Exception {
    for (int i = 0; i < 240; i++) {
      Thread.sleep(100);
      Displayable shown = ((Display) field("display")).getCurrent();
      if (shown instanceof Alert) throw new Exception(((Alert) shown).getString());
      Object page = field("current");
      if (page != null && get(page, "op").equals(op) && !((Boolean) field("working"))) {
        System.out.println(op + " rows=" + ((String[]) get(page, "rows")).length / 3);
        return;
      }
    }
    throw new Exception("Timed out waiting for " + op);
  }

  static void key(int code) throws Exception {
    Object screen = field("screen");
    Method m = screen.getClass().getDeclaredMethod("keyPressed", int.class);
    m.setAccessible(true);
    ui(() -> m.invoke(screen, code));
  }

  static void pick(int i) throws Exception {
    Object page = field("current");
    Field f = page.getClass().getDeclaredField("index");
    f.setAccessible(true);
    f.setInt(page, i);
    key(10);
  }

  public static void main(String[] args) throws Exception {
    new Thread(
            () ->
                org.microemu.app.Headless.main(
                    new String[] {
                      "--resizableDevice",
                      "640",
                      "480",
                      "--appclassloader",
                      "system",
                      "berryssh.device.T3Berry"
                    }))
        .start();
    try {
      Thread.sleep(1800);
      app = MIDletBridge.getCurrentMIDlet();
      boolean sandbox = true;
      if (!args[0].equals("127.0.0.1")) throw new Exception("Only loopback test endpoints");
      ((TextField) field("address")).setString(args[0]);
      ((TextField) field("port")).setString(args[1]);
      if (args.length == 5) {
        ((TextField) field("target")).setString("test");
        ((TextField) field("bridge")).setString(args[4]);
        ((TextField) field("path")).setString("/bb");
      }
      ui(
          () ->
              ((CommandListener) app)
                  .commandAction((Command) field("inspect"), (Form) field("setup")));
      for (int i = 0; i < 100 && field("verify") == null; i++) Thread.sleep(100);
      if (field("verify") == null || !get(field("pending"), "fingerprint").equals(args[2]))
        throw new Exception("Fingerprint mismatch");
      ((TextField) field("code")).setString(args[3]);
      ((TextField) field("chosen")).setString("027519");
      ((TextField) field("confirm")).setString("027519");
      ui(
          () ->
              ((CommandListener) app)
                  .commandAction((Command) field("pair"), (Form) field("verify")));
      check("machines");
      call("signOut");
      Method reload = Class.forName("berryssh.device.Pairing").getDeclaredMethod("load");
      reload.setAccessible(true);
      Field stored = app.getClass().getDeclaredField("saved");
      stored.setAccessible(true);
      stored.set(app, reload.invoke(null));
      TextBox login = (TextBox) field("login");
      login.setString("027519");
      ui(() -> ((CommandListener) app).commandAction((Command) field("unlock"), login));
      check("machines");
      pick(0);
      check("menu");
      pick(1);
      check("active");
      pick(0);
      check("read");
      key('r');
      if (field("editor") == null) throw new Exception("No reply editor");
      if (sandbox) {
        ((TextBox) field("editor")).setString("Reply from the emulator");
        ui(
            () ->
                ((CommandListener) app)
                    .commandAction((Command) field("send"), (TextBox) field("editor")));
        check("read");
      } else
        ui(
            () ->
                ((CommandListener) app)
                    .commandAction((Command) field("back"), (TextBox) field("editor")));
      call("goBack");
      check("active");
      call("goBack");
      check("menu");
      pick(0);
      check("projects");
      pick(0);
      check("menu");
      key('n');
      if (field("editor") == null) throw new Exception("No new thread editor");
      if (sandbox) {
        ((TextBox) field("editor")).setString("New project thread");
        ui(
            () ->
                ((CommandListener) app)
                    .commandAction((Command) field("send"), (TextBox) field("editor")));
        check("read");
      }
      call("signOut");
      System.out.println("UI passed");
      System.exit(0);
    } catch (Throwable e) {
      e.printStackTrace();
      System.exit(1);
    }
  }
}
