package berryssh.device;

import berryssh.crypto.EntropyPool;
import berryssh.protocol.*;
import java.io.*;
import java.util.Vector;

/** One serialized request stream inside a pinned SSH exec channel. */
public final class Rpc {
  private final Channel ch;

  static Connection handshake(InputStream in, OutputStream out, Pairing p) throws IOException {
    EntropyPool random = new EntropyPool();
    random.seed();
    if (p.path.length() > 0) {
      WebSocket ws = WebSocket.connect(in, out, p.host + ":" + p.port, p.path, random);
      in = ws.inputStream();
      out = ws.outputStream();
      BridgeAuth.authenticate(in, out, p.key);
      BridgeAuth.open(in, out, p.target);
    }
    Connection conn = new Connection(in, out, random);
    conn.handshake();
    return conn;
  }

  Rpc(Connection conn, Pairing p, String pin, String code) throws IOException {
    if (!conn.hostKey().fingerprint().equals(p.fingerprint))
      throw new IOException("Gateway fingerprint changed. Login refused.");
    boolean pairing = code != null;
    UserAuth auth = new UserAuth(conn, pairing ? "pair" : p.device);
    auth.begin();
    auth.queryMethods();
    if (!auth.password((pairing ? code : p.token) + ":" + pin).succeeded())
      throw new IOException(
          pairing
              ? "Code invalid or expired. Run t3berry pair on your computer."
              : "Unlock failed. Check PIN or pair again. Five failures lock access for 5 minutes.");
    ch = Channel.openSession(conn);
    ch.requestExec("t3berry-v1");
    if (pairing) {
      String[] issued = call("pair", "", "", 0, new byte[0]);
      if (issued.length != 2 || issued[0].length() != 16 || issued[1].length() != 64)
        throw new IOException("Invalid device registration.");
      p.device = issued[0];
      p.token = issued[1];
    }
  }

  private byte[] read(int size) throws IOException {
    if (size < 2 || size > 256000) throw new IOException("Invalid reply size");
    byte[] data = new byte[size];
    for (int at = 0; at < size; ) {
      int n = ch.read(data, at, size - at);
      if (n <= 0) throw new IOException("Session closed");
      at += n;
    }
    return data;
  }

  public String[] call(String op, String host, String id, int page, byte[] body)
      throws IOException {
    byte[] header = Utf8.encode(op + "\t" + host + "\t" + id + "\t" + page + "\n");
    int n = header.length + body.length;
    ch.write(new byte[] {(byte) (n >>> 24), (byte) (n >>> 16), (byte) (n >>> 8), (byte) n});
    ch.write(header);
    for (int i = 0; i < body.length; i += 8192) ch.write(body, i, Math.min(8192, body.length - i));
    byte[] len = read(4);
    String raw = Utf8.decode(read(new DataInputStream(new ByteArrayInputStream(len)).readInt()));
    if (raw.startsWith("error\000")) throw new IOException(raw.substring(6));
    if (raw.equals("ok")) return new String[0];
    if (!raw.startsWith("ok\000")) throw new IOException("Bad reply");
    Vector parts = new Vector();
    int start = 3;
    for (int i = start; i <= raw.length(); i++) {
      if (i == raw.length() || raw.charAt(i) == 0) {
        parts.addElement(raw.substring(start, i));
        start = i + 1;
      }
    }
    String[] fields = new String[parts.size()];
    parts.copyInto(fields);
    return fields;
  }
}
