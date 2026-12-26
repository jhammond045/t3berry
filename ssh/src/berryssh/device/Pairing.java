package berryssh.device;

import java.io.*;
import javax.microedition.rms.*;

/** Private MIDlet RecordStore. The unlock PIN and enrollment code are never stored. */
final class Pairing {
  private static final String STORE = "t3berry-gateway";
  String host, path, key, target, fingerprint = "", device = "", token = "";
  int port;

  Pairing(String host, int port, String path, String key, String target) throws IOException {
    this.host = host;
    this.port = port;
    this.path = path;
    this.key = key;
    this.target = target;
    if (host.length() == 0 || port < 1024 || port > 65535)
      throw new IOException("Check the address and port.");
    for (int i = 0; i < host.length(); i++) {
      char c = host.charAt(i);
      if (!(Character.isDigit(c)
          || (c >= 'a' && c <= 'z')
          || (c >= 'A' && c <= 'Z')
          || c == '.'
          || c == '-'))
        throw new IOException("Enter the computer address without http:// or a port.");
    }
    if (path.length() > 0 || key.length() > 0 || target.length() > 0) {
      if (!path.startsWith("/")
          || key.length() < 16
          || target.length() == 0
          || path.indexOf(' ') >= 0
          || path.indexOf('\r') >= 0
          || path.indexOf('\n') >= 0)
        throw new IOException("Set all three bridge fields or leave them blank for Wi-Fi.");
    }
  }

  void save() throws Exception {
    ByteArrayOutputStream bytes = new ByteArrayOutputStream();
    DataOutputStream out = new DataOutputStream(bytes);
    out.writeUTF(host);
    out.writeInt(port);
    out.writeUTF(path);
    out.writeUTF(key);
    out.writeUTF(target);
    out.writeUTF(fingerprint);
    out.writeUTF(device);
    out.writeUTF(token);
    byte[] data = bytes.toByteArray();
    RecordStore store = RecordStore.openRecordStore(STORE, true);
    try {
      if (store.getNumRecords() == 0) store.addRecord(data, 0, data.length);
      else store.setRecord(1, data, 0, data.length);
    } finally {
      store.closeRecordStore();
    }
  }

  static Pairing load() throws Exception {
    RecordStore store = RecordStore.openRecordStore(STORE, true);
    try {
      if (store.getNumRecords() == 0) return null;
      DataInputStream in = new DataInputStream(new ByteArrayInputStream(store.getRecord(1)));
      Pairing p = new Pairing(in.readUTF(), in.readInt(), in.readUTF(), in.readUTF(), in.readUTF());
      p.fingerprint = in.readUTF();
      p.device = in.readUTF();
      p.token = in.readUTF();
      return p;
    } finally {
      store.closeRecordStore();
    }
  }

  static void forget() throws Exception {
    RecordStore.deleteRecordStore(STORE);
  }
}
